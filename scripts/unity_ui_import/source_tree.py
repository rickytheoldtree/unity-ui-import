from __future__ import annotations

import contextlib
import hashlib
import io
import math
from collections import Counter
from dataclasses import dataclass, field

from PIL import Image
from psd_tools import PSDImage
from psd_tools.constants import BlendMode, Tag
from psd_tools.psd.descriptor import Bool, Descriptor, List

from .package_io import ExportError


@dataclass
class SourceContext:
    document: PSDImage
    transform: tuple[float, float, float, float] = (1, 1, 0, 0)
    chain: tuple[int, ...] = ()
    prefix: str = ""
    names: tuple[str, ...] = ()
    depth: int = 0
    clip: tuple[float, float, float, float] = (0, 0, 0, 0)
    data: bytes | None = None  # the file itself, for a document embedded in a smart object

    def map_box(self, box):
        sx, sy, tx, ty = self.transform
        return (box[0] * sx + tx, box[1] * sy + ty, box[2] * sx + tx, box[3] * sy + ty)


@dataclass
class SourceNode:
    layer: object
    context: SourceContext
    id: str
    names: list[str]
    children: list["SourceNode"] = field(default_factory=list)
    expanded: bool = False
    smart_reason: str = ""

    @property
    def source_layer_path(self):
        return [*self.context.chain, int(self.layer.layer_id)]

    @property
    def box(self):
        """Canvas-space bounds, also for hidden groups."""
        return self.context.map_box(content_box(self.layer))


def _local_id(layer, chain, counts):
    raw_id = int(layer.layer_id)
    if raw_id >= 0 and counts[raw_id] == 1:
        return f"l_{raw_id}"
    return "f_" + hashlib.sha256("/".join(map(str, chain)).encode()).hexdigest()[:16]


def open_psd(source) -> PSDImage:
    """Open a PSD so that every effect in it counts.

    psd-tools leaves out effects without a "present" mark, but some files never write it and Photoshop shows them."""
    document = PSDImage.open(source)
    for layer in document.descendants():
        for tag in (Tag.OBJECT_BASED_EFFECTS_LAYER_INFO, Tag.OBJECT_BASED_EFFECTS_LAYER_INFO_V0, Tag.OBJECT_BASED_EFFECTS_LAYER_INFO_V1):
            settings = layer.tagged_blocks.get_data(tag)
            for value in settings.values() if isinstance(settings, Descriptor) else ():
                for effect in value if isinstance(value, List) else [value]:
                    if isinstance(effect, Descriptor) and b"enab" in effect and b"present" not in effect:
                        effect[b"present"] = Bool(True)
    return document


def effectful(layer) -> bool:
    return bool(layer.effects and layer.effects.enabled and len(layer.effects))


def set_visible(layer, visible):
    """Toggle the eye icon without marking the document as edited: psd-tools would then redraw stored vector pixels."""
    document = layer._psd
    updated = document._updated
    layer.visible = visible
    document._updated = updated


@contextlib.contextmanager
def revealed(layer):
    """Make one layer and the groups around it visible while it is rendered."""
    hidden, item = [], layer
    while item is not None and item is not layer._psd:
        if not item.visible:
            hidden.append(item)
        item = item.parent
    for item in hidden:
        set_visible(item, True)
    try:
        yield
    finally:
        for item in hidden:
            set_visible(item, False)


@contextlib.contextmanager
def hidden_while(layers):
    shown = [layer for layer in layers if layer.visible]
    for layer in shown:
        set_visible(layer, False)
    try:
        yield
    finally:
        for layer in shown:
            set_visible(layer, True)


def apply_visibility(document, show, hide):
    """Switch the document to another state before exporting it. Showing a layer also shows the groups around it."""
    counts = Counter(int(layer.layer_id) for layer in document.descendants())
    layers = {}

    def walk(container, ancestry):
        for ordinal, layer in enumerate(container):
            chain = (*ancestry, ordinal)
            layers[_local_id(layer, chain, counts)] = layer
            if layer.is_group():
                walk(layer, chain)
    walk(document, ())
    if any("__" in node_id for node_id in (*show, *hide)):
        raise ExportError("show/hide only work on layers of the main document; export layers inside a smart object with --layers.")
    unknown = set(show) | set(hide)
    unknown -= layers.keys()
    if unknown or set(show) & set(hide):
        raise ExportError(f"show/hide refer to a layer that does not exist, or both show and hide the same one: {sorted(unknown or set(show) & set(hide))}")
    changed = {}

    def switch(layer, visible):
        if layer.visible != visible:
            set_visible(layer, visible)
            changed[int(layer.layer_id)] = visible
    for node_id in show:
        item = layers[node_id]
        while item is not document:
            switch(item, True)
            item = item.parent
    for node_id in hide:
        switch(layers[node_id], False)
    return changed


def content_box(layer):
    """Bounds including a hidden group's children, which psd-tools reports as empty."""
    if not layer.is_group():
        return tuple(layer.bbox)
    boxes = [box for box in (content_box(child) for child in layer if child.visible) if box[2] > box[0] and box[3] > box[1]]
    if not boxes:
        return (0, 0, 0, 0)
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def smart_transform(box, size, parent):
    if box is None or len(box) != 8 or not all(math.isfinite(float(v)) for v in box):
        return None
    x0, y0, x1, y1, x2, y2, x3, y3 = map(float, box)
    if (max(abs(y1 - y0), abs(y2 - y3), abs(x3 - x0), abs(x2 - x1)) > 0.001
            or x1 <= x0 or y3 <= y0):
        return None
    psx, psy, ptx, pty = parent
    return ((x1 - x0) / size[0] * psx, (y3 - y0) / size[1] * psy,
            x0 * psx + ptx, y0 * psy + pty)


def _has_warp(smart):
    warp = smart.warp
    if warp is None:
        return False
    style = warp.get(b"warpStyle")
    style_name = getattr(style, "enum", b"warpNone")
    if style_name == b"warpCustom":
        # Photoshop also stores a regular, undeformed grid as warpCustom.
        envelope = warp.get(b"customEnvelopeWarp")
        points = envelope.get(b"meshPoints") if envelope else None
        xs = getattr(points.get(b"Hrzn"), "values", []) if points else []
        ys = getattr(points.get(b"Vrtc"), "values", []) if points else []
        columns = int(getattr(warp.get(b"uOrder"), "value", 4))
        rows = int(getattr(warp.get(b"vOrder"), "value", 4))
        regular = len(xs) == len(ys) == columns * rows and columns > 1 and rows > 1
        if regular:
            regular = all(abs(xs[row * columns + column] - (xs[0] + (xs[columns - 1] - xs[0]) * column / (columns - 1))) < 0.001
                          and abs(ys[row * columns + column] - (ys[0] + (ys[-1] - ys[0]) * row / (rows - 1))) < 0.001
                          for row in range(rows) for column in range(columns))
        if not regular:
            return True
    elif style_name != b"warpNone":
        return True
    return any(abs(float(getattr(warp.get(key), "value", 0))) > 0.0001
               for key in (b"warpValue", b"warpPerspective", b"warpPerspectiveOther"))


class SourceTree:
    def __init__(self, document, smart_depth, overrides, issue, progress):
        self.document = document
        self.smart_depth = smart_depth
        self.overrides = overrides
        self.issue = issue
        self.progress = progress
        self.raw = []
        self.parsed = {}
        self.layer_counts = {}
        self.total_embedded_bytes = 0
        self.max_nodes = 20000
        self.root_context = SourceContext(document, clip=(0, 0, document.width, document.height))
        self.children = self._walk(document, self.root_context, (), (), True)

    def _walk(self, container, context, ancestry, names, inherited_visible):
        if id(context.document) not in self.layer_counts:
            self.layer_counts[id(context.document)] = Counter(int(layer.layer_id) for layer in context.document.descendants())
        counts = self.layer_counts[id(context.document)]
        result = []
        for ordinal, layer in enumerate(container):
            chain = (*ancestry, ordinal)
            local_id = _local_id(layer, chain, counts)
            node_id = context.prefix + local_id
            if len(node_id) > 80:
                node_id = "n_" + hashlib.sha256(node_id.encode()).hexdigest()
            node = SourceNode(layer, context, node_id, [*context.names, *names, layer.name])
            if local_id.startswith("f_"):
                self.issue("UNSTABLE_SOURCE_ID", "The layer has no unique PSD ID; reordering layers may change its identity.", node_id)
            self.raw.append(node)
            if len(self.raw) > self.max_nodes:
                raise RuntimeError("More than 20000 layers after expanding; lower smartDepth or merge some of them.")
            visible = inherited_visible and bool(layer.visible)
            if layer.is_group():
                node.children = self._walk(layer, context, chain, (*names, layer.name), visible)
            elif layer.kind == "smartobject":
                settings = self.overrides.get(node_id, {})
                if not isinstance(settings, dict):
                    raise ValueError(f"The node config must be an object: {node_id}")
                # Smart objects export whole by default (artists merge into one to mean "one image");
                # smartDepth or a per-node expand=true opens them, up to the same 4-level limit.
                wanted = settings.get("expand")
                if not settings.get("merge") and (visible and context.depth < self.smart_depth if wanted is None else wanted and context.depth < 4):
                    self._expand(node, visible)
            result.append(node)
        return result

    def hidden(self):
        """Outermost hidden nodes: what a normal export leaves out."""
        result, stack = [], list(self.children)
        while stack:
            node = stack.pop(0)
            if not node.layer.visible:
                result.append(node)
            else:
                stack = node.children + stack
        return result

    def _expand(self, node, visible):
        layer, context = node.layer, node.context
        if (layer.opacity != 255 or layer.has_mask() or layer.has_vector_mask() or layer.clipping
                or layer.has_clip_layers() or layer.blend_mode != BlendMode.NORMAL
                or effectful(layer)):
            node.smart_reason = "It has an outer mask, clipping, opacity or effects and stays one image."
        else:
            try:
                smart = layer.smart_object
                if smart.kind != "data":
                    node.smart_reason = "It is a linked smart object; external paths are not read, so it stays one image."
                elif smart.detected_filetype not in ("psd", "psb", "8bpb", "8bps"):
                    node.smart_reason = "The embedded content is not a PSD/PSB, so it stays one image."
                elif _has_warp(smart):
                    node.smart_reason = "It is warped and stays one image, so nothing inside is misplaced."
                else:
                    data = smart.data
                    identity = hashlib.sha256(data).hexdigest()
                    if identity not in self.parsed:
                        if data[:4] != b"8BPS":
                            node.smart_reason = "The embedded file is not a valid Photoshop document."
                        else:
                            width, height = int.from_bytes(data[18:22], "big"), int.from_bytes(data[14:18], "big")
                            if not width or not height or width * height > 32_000_000:
                                node.smart_reason = "The embedded canvas is too large, so it stays one image."
                            elif self.total_embedded_bytes + len(data) > 2 * 1024**3:
                                node.smart_reason = "The expanded documents add up to more than 2 GB, so it stays one image."
                            else:
                                self.parsed[identity] = open_psd(io.BytesIO(data))
                                self.total_embedded_bytes += len(data)
                    embedded = self.parsed.get(identity)
                    if embedded is not None:
                        transform = smart_transform(smart.transform_box, embedded.size, context.transform)
                        if transform is None:
                            node.smart_reason = "It is rotated, flipped or in perspective and stays one image."
                        elif embedded.depth != 8 or embedded.color_mode.name != "RGB":
                            node.smart_reason = "The embedded document is not RGB 8 bit, so it stays one image."
                        else:
                            child_context = SourceContext(embedded, transform, tuple(node.source_layer_path), node.id + "__",
                                                          tuple(node.names), context.depth + 1, context.clip, data)
                            mapped = child_context.map_box((0, 0, embedded.width, embedded.height))
                            child_context.clip = (max(context.clip[0], mapped[0]), max(context.clip[1], mapped[1]),
                                                  min(context.clip[2], mapped[2]), min(context.clip[3], mapped[3]))
                            self.progress(f"Expanding smart object: {layer.name}")
                            node.children = self._walk(embedded, child_context, (), (), visible)
                            node.expanded = bool(node.children)
            except (ValueError, KeyError, TypeError, AttributeError, OSError, NotImplementedError) as exc:
                node.smart_reason = "The embedded content could not be expanded, so it stays one image: " + str(exc)
        if node.smart_reason:
            self.issue("SMART_OBJECT_KEPT", node.smart_reason, node.id, "info")


def map_render(image, context, local_box=None):
    """Bake a local image into its final pixel grid, retaining global trim offsets."""
    if local_box is None:
        local_box = (0, 0, image.width, image.height)
    mapped = context.map_box(local_box)
    clip = context.clip
    left, top = math.floor(max(mapped[0], clip[0]) + 1e-6), math.floor(max(mapped[1], clip[1]) + 1e-6)
    right, bottom = math.ceil(min(mapped[2], clip[2]) - 1e-6), math.ceil(min(mapped[3], clip[3]) - 1e-6)
    if right <= left or bottom <= top:
        return None, None
    sx, sy, tx, ty = context.transform
    matrix = (1 / sx, 0, (left - tx) / sx - local_box[0], 0, 1 / sy, (top - ty) / sy - local_box[1])
    if sx == sy == 1 and all(float(value).is_integer() for value in (tx, ty, *local_box)):
        transformed = image.crop((int(left - tx - local_box[0]), int(top - ty - local_box[1]),
                                  int(right - tx - local_box[0]), int(bottom - ty - local_box[1])))
    else:
        transformed = image.convert("RGBa").transform((right - left, bottom - top), Image.Transform.AFFINE,
                                                      matrix, resample=Image.Resampling.BICUBIC).convert("RGBA")
    alpha_box = transformed.getchannel("A").getbbox()
    if not alpha_box:
        return None, None
    transformed = transformed.crop(alpha_box)
    return transformed, (left + alpha_box[0], top + alpha_box[1], left + alpha_box[2], top + alpha_box[3])
