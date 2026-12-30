"""Cut a PSD/PSB into sprites plus a layout: the whole page, or only chosen layers."""
from __future__ import annotations

import hashlib
import io
import math
import uuid
from pathlib import Path
from typing import Callable

import numpy as np
from PIL import Image
from psd_tools import PSDImage
from psd_tools.api.layers import AdjustmentLayer
from psd_tools.composite.utils import has_fill
from psd_tools.constants import BlendMode

from . import __version__
from .package_io import ExportError, file_sha256, output_state, report_html, staging_folder, write_json
from .photocraft import PhotoCraft
from .resources import ResourceStore
from .source_tree import SourceContext, SourceNode, SourceTree, apply_visibility, content_box, effectful, hidden_while, map_render, open_psd, revealed

NODE_OPTIONS = {"merge", "ignore", "name", "border", "expand", "effectsOn"}


def _rect(box) -> dict:
    x, y, right, bottom = [int(v) for v in box]
    return {"x": x, "y": y, "width": max(0, right - x), "height": max(0, bottom - y)}


def _geometry(box) -> dict:
    x, y, right, bottom = [round(float(v), 6) for v in box]
    return {"x": x, "y": y, "width": max(0, round(right - x, 6)), "height": max(0, round(bottom - y, 6))}


def _text(layer) -> dict | None:
    if layer.kind != "type":
        return None
    result = {"content": layer.text.replace("\r", "\n"), "font": "", "fontSize": 24.0,
              "color": {"r": 1.0, "g": 1.0, "b": 1.0, "a": 1.0}, "alignment": "left", "runs": []}
    try:
        result["transform"] = [float(v) for v in layer.transform]
        # Free transform scales a text without touching its stored size.
        scale = math.hypot(*result["transform"][2:4])
        paragraphs = list(layer.typesetting)
        for paragraph in paragraphs:
            for run in paragraph:
                style = run.style
                argb = style.fill_color or (1.0, 1.0, 1.0, 1.0)
                entry = {"content": run.text, "font": style.font_name,
                         "fontSize": float(style.font_size or 24) * scale,
                         "color": {"a": float(argb[0]), "r": float(argb[1]),
                                   "g": float(argb[2]), "b": float(argb[3])}}
                result["runs"].append(entry)
        if result["runs"]:
            result.update({k: v for k, v in result["runs"][0].items() if k != "content"})
        if paragraphs:
            justification = str(paragraphs[0].style.justification.name).lower()
            result["alignment"] = "center" if "center" in justification else "right" if "right" in justification else "left"
    except (AttributeError, KeyError, TypeError, ValueError, IndexError) as exc:
        result["metadataWarning"] = str(exc)
    return result


def _needs_backdrop(layer) -> bool:
    return (not layer.clipping and (layer.blend_mode not in (BlendMode.NORMAL, BlendMode.PASS_THROUGH)
                                   or isinstance(layer, AdjustmentLayer)))


def _split_backdrop(children: list[SourceNode]) -> int:
    """How many of the lowest layers belong together: a blend mode or adjustment changes everything beneath it.

    Layers above the last such layer do not depend on it and stay separate images."""
    count = 0
    for number, child in enumerate(children):
        if child.layer.visible and _needs_backdrop(child.layer) and any(lower.layer.visible for lower in children[:number]):
            count = number + 1
    while 0 < count < len(children) and children[count].layer.clipping:
        count += 1
    return count


def _inexact_reasons(layer, document) -> list[str]:
    """Why psd-tools may differ from Photoshop for one rendered sprite.

    Stored layer pixels already come from Photoshop; only effects, adjustments, blending and
    fills redrawn from vector data are computed by psd-tools. Empty means psd-tools draws it exactly.
    """
    reasons = set()
    stack = list(layer) if layer is document else [layer, *([] if layer.is_group() else layer.clip_layers)]
    while stack:
        item = stack.pop()
        if item is not layer and not item.visible:
            continue
        if isinstance(item, AdjustmentLayer):
            reasons.add("adjustment")
        if effectful(item):
            reasons.add("effects")
        if item.blend_mode not in (BlendMode.NORMAL, BlendMode.PASS_THROUGH):
            reasons.add("blendMode")
        # psd-tools ignores mask feather and density from the Properties panel.
        parameters = item.mask._data.parameters if item.mask else None
        if parameters and (parameters.user_mask_feather or parameters.vector_mask_feather
                           or parameters.user_mask_density not in (None, 255)
                           or parameters.vector_mask_density not in (None, 255)):
            reasons.add("maskFeather")
        if item.is_group():
            stack.extend(item)
        elif not item.has_pixels() and has_fill(item):
            reasons.add("vectorFill")
    return sorted(reasons)


def open_document(source: str | Path) -> tuple[Path, PSDImage]:
    source = Path(source).resolve()
    if not source.is_file() or source.suffix.lower() not in (".psd", ".psb"):
        raise ExportError("Choose an existing layered PSD or PSB file.")
    if source.stat().st_size > 4 * 1024 * 1024 * 1024:
        raise ExportError("The file is larger than 4 GB; split it by page.")
    with source.open("rb") as handle:
        header = handle.read(26)
    if len(header) != 26 or header[:4] != b"8BPS":
        raise ExportError("Not a valid Photoshop document.")
    width, height = int.from_bytes(header[18:22], "big"), int.from_bytes(header[14:18], "big")
    if not width or not height or width * height > 32_000_000:
        raise ExportError("The canvas is larger than 32 million pixels; split it by page.")
    psd = open_psd(source)
    if psd.depth != 8 or psd.color_mode.name != "RGB":
        raise ExportError("Only RGB, 8 bit documents are supported; convert it in Photoshop and save a copy.")
    return source, psd


def _hidden_entry(item: SourceNode) -> dict:
    layers = 1 + (sum(1 for _ in item.layer.descendants()) if item.layer.is_group() else 0)
    return {"id": item.id, "name": " / ".join(item.names), "kind": item.layer.kind, "layers": layers, "rect": _rect(item.box)}


def _viewport(layer, document) -> tuple[int, int, int, int]:
    """Part of the canvas a layer can draw on: rendering only that is many times faster than the whole canvas."""
    whole = (0, 0, document.width, document.height)
    if layer is document:
        return whole
    layers = [layer, *(layer.descendants() if layer.is_group() else [])]
    # Fills and other layers without bounds may cover everything.
    if any(not item.is_group() and not isinstance(item, AdjustmentLayer) and item.width * item.height == 0 for item in layers):
        return whole
    box, margin = content_box(layer), 400 if any(effectful(item) for item in layers) else 2
    left, top = max(0, box[0] - margin), max(0, box[1] - margin)
    right, bottom = min(document.width, box[2] + margin), min(document.height, box[3] + margin)
    return (left, top, right, bottom) if right > left and bottom > top else whole


def _render(layer, document, ignore_preview=False) -> tuple[Image.Image, tuple] | tuple[None, None]:
    """Pixels of one layer or group on its own document's canvas, trimmed.

    A whole document is Photoshop's stored composite, unless its visible layers differ from the saved state."""
    options = {"ignore_preview": ignore_preview} if layer is document else {}
    view = _viewport(layer, document)
    rendered = layer.composite(viewport=view, apply_icc=True, **options)
    box = rendered.convert("RGBA").getchannel("A").getbbox() if rendered is not None else None
    if not box:
        return None, None
    return rendered.convert("RGBA").crop(box), (box[0] + view[0], box[1] + view[1], box[2] + view[0], box[3] + view[1])


def _draw(painter: PhotoCraft, layer, context: SourceContext, reasons: list[str], styled=(), ignore_preview=False):
    """What _render returns, and the reasons why the picture is only approximate. PhotoCraft draws what psd-tools can't."""
    drawn = painter.draw(layer, context, styled) if reasons else None
    if drawn and drawn[0]:
        return (*drawn, [])
    # PhotoCraft may also overlook a layer; an approximate picture is better than losing it.
    return (*_render(layer, context.document, ignore_preview), reasons)


def _node(item: SourceNode, parent_id: str, settings: dict, kind: str, psd, name: str) -> dict:
    layer, context = item.layer, item.context
    document = layer is psd
    box = (0, 0, psd.width, psd.height) if document else item.box
    text = None if document else _text(layer)
    if text:
        text["fontSize"] *= context.transform[1]
    return {"id": item.id, "parentId": parent_id, "name": str(settings.get("name", item.id)),
            "sourceName": name if document else layer.name,
            "sourcePath": [] if document else item.names,
            "sourceLayerPath": [] if document else item.source_layer_path,
            "sourceLayerId": -1 if document else int(layer.layer_id),
            "kind": kind, "visible": True, "rect": _geometry(box), "layoutRect": _geometry(box), "asset": "", "assetId": "",
            "opacity": 1.0, "border": settings.get("border", [0, 0, 0, 0]),
            "text": text, "merged": False, "smartExpanded": item.expanded}


def _place(node: dict, resource: dict, box):
    node["asset"], node["assetId"], node["rect"] = resource["file"], resource["id"], _rect(box)
    node["trimOffset"] = {"x": box[0] - node["layoutRect"]["x"], "y": box[1] - node["layoutRect"]["y"]}


def _covered(nodes: list[dict], shown: list[str], folder: Path):
    """Layers switched on that nobody can see, because other images lie on top: usually the state they replace."""
    parents = {node["id"]: node["parentId"] for node in nodes}

    def switched(node_id):
        while node_id and node_id not in shown:
            node_id = parents[node_id]
        return bool(node_id)

    def alpha(node):
        with Image.open(folder / node["asset"]) as image:
            return np.asarray(image.convert("RGBA").getchannel("A"))
    images = [node for node in nodes if node["asset"]]
    for number, node in enumerate(images):
        if not switched(node["id"]):
            continue
        visible, above, x, y = alpha(node) > 16, [], node["rect"]["x"], node["rect"]["y"]
        height, width = visible.shape
        total = int(visible.sum())
        for other in images[number + 1:]:
            left, top = other["rect"]["x"] - x, other["rect"]["y"] - y
            box = max(0, left), max(0, top), min(width, left + other["rect"]["width"]), min(height, top + other["rect"]["height"])
            if switched(other["id"]) or box[0] >= box[2] or box[1] >= box[3]:
                continue
            solid = alpha(other)[box[1] - top:box[3] - top, box[0] - left:box[2] - left] > 240
            part = visible[box[1]:box[3], box[0]:box[2]]
            if int((part & solid).sum()) > total * 0.05:
                above.append(other)
            part[solid] = False
        if above and visible.sum() < total * 0.2:
            yield node, above


def _drawn_by(painter: PhotoCraft, nodes: list[dict], issues: list[dict]) -> dict:
    """Report fields about the renderer. Without approximate images the notes on effects say nothing new."""
    approximated = [node["id"] for node in nodes if node.get("approximated")]
    if not approximated:
        issues[:] = [issue for issue in issues if issue["code"] not in ("LAYER_EFFECTS", "ADJUSTMENT_LAYER")]
    because = painter.problem or "PhotoCraft drew nothing for them; compare them with reference.png."
    return {"approximated": approximated, "approximatedBecause": because if approximated else ""}


def export_psd(source: str | Path, output: str | Path, config: dict | None = None,
               progress: Callable[[str], None] | None = None, photocraft: str | None = None) -> dict:
    """Export the page an artist sees as an engine-neutral package. Geometry is canvas-space, top-left, pixels.

    config.show and config.hide switch layers first, to export another state kept in the same file.
    photocraft is the program that draws effects exactly; without it they are approximate."""
    notify = progress or (lambda message: None)
    config = config or {}
    unknown = set(config) - {"schemaVersion", "nodes", "smartDepth", "show", "hide"}
    if unknown or config.get("schemaVersion", 1) != 1 or not isinstance(config.get("nodes", {}), dict):
        raise ExportError(f"The config is malformed or has unknown fields: {sorted(unknown)}")
    smart_depth = config.get("smartDepth", 0)
    if type(smart_depth) is not int or not 0 <= smart_depth <= 4:
        raise ExportError("smartDepth must be an integer from 0 to 4; 0 keeps smart objects whole.")
    output = Path(output).resolve()
    notify("Reading PSD layers…")
    source, psd = open_document(source)
    source_stat = source.stat()
    state = output_state(output, source)
    visibility = apply_visibility(psd, config.get("show", []), config.get("hide", []))
    document_id = state.get("documentId") or uuid.uuid4().hex
    issues: list[dict] = []
    nodes: list[dict] = []
    raw_layers: list[dict] = []

    def issue(code, message, node_id="", severity="warning"):
        issues.append({"code": code, "nodeId": node_id, "severity": severity, "message": message})

    overrides = config.get("nodes", {})
    tree = SourceTree(psd, smart_depth, overrides, issue, notify)
    known_ids = {item.id for item in tree.raw} | {"document"}
    known_ids |= {node_id + "_base" for node_id in known_ids}
    for item in tree.raw:
        layer = item.layer
        if layer.clipping and item.id in overrides:
            raise ExportError(f"Clipped layer {item.id} is exported with its base and cannot be configured on its own; change the base or the group.")
        raw_layers.append({"id": item.id, "sourceLayerId": int(layer.layer_id), "sourceName": layer.name,
                           "sourcePath": item.names, "sourceLayerPath": item.source_layer_path,
                           "kind": layer.kind, "visible": bool(layer.visible), "opacity": int(layer.opacity) / 255,
                           "blendMode": layer.blend_mode.name, "clipping": bool(layer.clipping),
                           "bounds": _geometry(item.box), "text": _text(layer),
                           "smartExpanded": item.expanded, "smartFallbackReason": item.smart_reason})
        if isinstance(layer, AdjustmentLayer):
            issue("ADJUSTMENT_LAYER", "Adjustment layers are only partly supported without PhotoCraft; check the result.", item.id)
        if effectful(layer):
            issue("LAYER_EFFECTS", "Has layer effects; compare the reference picture with the reconstructed one.", item.id)
        if layer.kind == "artboard":
            issue("ARTBOARD", "Has an artboard; the whole document canvas is exported.", item.id)
    if set(overrides) - known_ids:
        raise ExportError(f"The config refers to layers that do not exist: {sorted(set(overrides) - known_ids)}")
    for node_id, value in overrides.items():
        if not isinstance(value, dict) or set(value) - NODE_OPTIONS:
            raise ExportError(f"The node config has unknown fields: {node_id}")
        if "effectsOn" in value and (value.get("merge") is not False or not isinstance(value["effectsOn"], list)
                                     or any(not isinstance(item, str) or item not in known_ids for item in value["effectsOn"])):
            raise ExportError(f"{node_id}.effectsOn only works with merge=false and must list node IDs inside that group.")
        for flag in ("merge", "ignore", "expand"):
            if flag in value and not isinstance(value[flag], bool):
                raise ExportError(f"{node_id}.{flag} must be true or false.")
        if "border" in value and (not isinstance(value["border"], list) or len(value["border"]) != 4 or any(not isinstance(v, (int, float)) or v < 0 for v in value["border"])):
            raise ExportError(f"{node_id}.border must be four non-negative numbers (left, top, right, bottom).")
    hidden = [_hidden_entry(item) for item in tree.hidden()]
    asked = set(overrides) & {entry["id"] for entry in hidden}
    if asked:
        raise ExportError(f"These nodes are hidden in the PSD: {sorted(asked)}. Add --show to export the page with them visible, or use --layers to get only these images.")
    with staging_folder(output) as staging, PhotoCraft(photocraft, source, notify) as painter:
        assembled = Image.new("RGBA", psd.size, (0, 0, 0, 0))
        resources = ResourceStore(staging)
        render_cache = {}
        applied_settings = set()

        # styles: (group layer, children that keep its style or None for all) for each split group around the layer.
        def emit(item, parent_id, inherited_visible=True, force_merge=False, styles=()):
            layer = item.layer
            is_document = layer is psd
            node_id = item.id
            settings = overrides.get(node_id, {})
            applied_settings.add(node_id)
            if settings.get("ignore"):
                return
            visible = inherited_visible and (is_document or bool(layer.visible))
            if not visible:
                return
            if not is_document and layer.clipping:
                return
            group = is_document or layer.is_group() or item.expanded
            merge = force_merge or bool(settings.get("merge"))
            if group and not merge:
                backdrop = 0 if item.expanded else _split_backdrop(item.children)
                needed = backdrop > 0
                carries = False
                if not is_document and not item.expanded:
                    carries = (layer.opacity != 255 or layer.has_mask() or layer.has_vector_mask() or effectful(layer)
                               or layer.has_clip_layers())
                if settings.get("merge") is False and (needed or carries):
                    # Explicitly split: PhotoCraft applies the group's own style to each isolated child, computed from
                    # that child alone. effectsOn limits it to the children that carry the group's outline.
                    issue("MERGE_DISABLED", "The group was split as configured. Its own effects, opacity and mask only reach the children when PhotoCraft draws them; clipping and blending across layers are not kept.", node_id)
                    if carries:
                        styles = styles + ((layer, None if "effectsOn" not in settings else frozenset(settings["effectsOn"])),)
                    backdrop = 0
                else:
                    merge = carries or backdrop == len(item.children) or needed and not any(
                        child.layer.visible for child in item.children[backdrop:])
                if merge:
                    issue("AUTO_MERGED", "The whole group became one image to keep its mask, opacity or blending; the original children are listed in source-layers.json. Set merge=false in the config to split it.", node_id, "info")
            if group and not merge:
                if not is_document:
                    nodes.append(_node(item, parent_id, settings, "group", psd, source.stem))
                    parent_id = node_id
                if backdrop:
                    emit_backdrop(item, parent_id, backdrop)
                for child in item.children[backdrop:]:
                    # A child listed in effectsOn keeps the style for its whole subtree.
                    inherited = tuple((group, None if keep is None or child.id in keep else keep) for group, keep in styles)
                    emit(child, parent_id, visible, styles=inherited)
                return
            notify(f"Rendering {len(nodes) + 1}: {'whole document' if is_document else layer.name}")
            styled = [group for group, keep in styles if keep is None]
            cache_key = (id(item.context.document), id(layer), *map(id, styled))
            if cache_key not in render_cache:
                reasons = sorted({*_inexact_reasons(layer, psd), *(["groupEffects"] if styled else [])})
                render_cache[cache_key] = _draw(painter, layer, item.context, reasons, styled, bool(visibility))
            rendered, local_box, approximated = render_cache[cache_key]
            if rendered is None:
                issue("EMPTY_RENDER", "This layer has no pixels to export.", node_id)
                return
            cropped, box = map_render(rendered, item.context, local_box)
            if cropped is None:
                return
            resource = resources.add(cropped, node_id)
            node = _node(item, parent_id, settings, "image", psd, source.stem)
            _place(node, resource, box)
            node["merged"] = bool(group)
            node["approximated"] = approximated
            nodes.append(node)
            assembled.alpha_composite(cropped, (box[0], box[1]))
            border = node["border"]
            if border[0] + border[2] > cropped.width or border[1] + border[3] > cropped.height:
                raise ExportError(f"The 9-slice border of {node_id} is larger than the slice.")

        def emit_backdrop(item, parent_id, count):
            """One image of the lowest children, which blend with each other."""
            layer, lower, upper = item.layer, item.children[:count], item.children[count:]
            node_id = ("document" if layer is psd else item.id) + "_base"
            applied_settings.add(node_id)
            names = [child.layer.name for child in lower if child.layer.visible]
            notify(f"Rendering {len(nodes) + 1}: {' + '.join(names)}")
            with hidden_while([child.layer for child in upper]):
                rendered, box, approximated = _draw(painter, layer, item.context, _inexact_reasons(layer, psd), ignore_preview=True)
            cropped, box = map_render(rendered, item.context, box) if rendered is not None else (None, None)
            if cropped is None:
                return
            issue("BACKDROP_MERGED", f"{', '.join(names)} are linked by a blend mode or an adjustment layer and became one image; the layers above stay separate.", node_id, "info")
            node = _node(item, parent_id, overrides.get(node_id, {}), "image", psd, source.stem)
            node.update(id=node_id, sourceName=" + ".join(names), merged=True, approximated=approximated)
            if "name" not in overrides.get(node_id, {}):
                node["name"] = node_id
            _place(node, resources.add(cropped, node_id), box)
            nodes.append(node)
            assembled.alpha_composite(cropped, box[:2])

        emit(SourceNode(psd, tree.root_context, "document", [], tree.children), "")
        unapplied = set(overrides) - applied_settings
        if unapplied:
            raise ExportError(f"These configured nodes are inside a group that is merged or hidden and cannot be controlled on their own; change what is merged, or export them with --layers: {sorted(unapplied)}")
        if not any(node["asset"] for node in nodes):
            raise ExportError("There is no visible slice; check layer visibility and the config.")
        assembled.save(staging / "reconstructed.png")
        comparison = None
        notify("Comparing the picture stored in the PSD with the reconstructed one…")
        # Photoshop's stored composite shows the saved state only.
        reference = None if visibility else psd.topil(apply_icc=True)
        if visibility:
            covered = [f"{node['id']} {node['sourceName']} (covered by {', '.join(other['id'] + ' ' + other['sourceName'] for other in above)})"
                       for node, above in _covered(nodes, config.get("show", []), staging)]
            if covered:
                issue("SHOWN_BUT_COVERED", "These shown layers can hardly be seen: " + "; ".join(covered) + ". If the layers above belong to another state, --hide them too.")
            issue("STATE_CHANGED", "Layer visibility was switched as asked. The PSD holds no picture of this state to compare with; look at reconstructed.png.", severity="info")
        elif reference is None:
            issue("NO_REFERENCE", "The PSD holds no composite picture; save it again with maximum compatibility to check the result.")
        else:
            reference = reference.convert("RGBA")
            reference.save(staging / "reference.png")
            if reference.size == assembled.size:
                def premultiplied(image):
                    pixels = np.asarray(image, dtype=np.float32) / 255
                    pixels[..., :3] *= pixels[..., 3:4]
                    return pixels
                delta = np.abs(premultiplied(reference) - premultiplied(assembled))
                fraction = float(np.mean(np.max(delta, axis=2) > 3 / 255))
                comparison = {"differentPixelFraction": fraction, "maxChannelDelta": float(delta.max()),
                              "tolerance": 3 / 255, "reviewThreshold": 0.002}
                diff = np.minimum(255, delta[..., :3] * 255 * 4).astype(np.uint8)
                Image.fromarray(diff).save(staging / "difference.png")
                if fraction > 0.002:
                    issue("VISUAL_DIFFERENCE", f"{fraction:.2%} of the pixels differ from the picture stored in the PSD by more than the tolerance; check the report.")
            else:
                issue("REFERENCE_SIZE", "The stored picture and the canvas have different sizes.")
        drawn_by = _drawn_by(painter, nodes, issues)
        layout = {"schemaVersion": 1, "generator": f"unity-ui-import/{__version__}", "documentId": document_id,
                  "name": source.stem, "width": psd.width, "height": psd.height,
                  "origin": "topLeft", "units": "px", "colorSpace": "sRGB", "drawOrder": "backToFront",
                  "sourceSha256": file_sha256(source), "nodes": nodes, "assets": resources.records(),
                  "visibility": {str(key): value for key, value in visibility.items()},
                  "reviewRequired": any(item["severity"] == "warning" for item in issues), "issues": issues}
        if (source.stat().st_size, source.stat().st_mtime_ns) != (source_stat.st_size, source_stat.st_mtime_ns):
            raise ExportError("The PSD changed during the export; save it and export again.")
        report = {"reviewRequired": layout["reviewRequired"], "nodeCount": len(nodes),
                  "spriteCount": len(resources.assets), "imageNodeCount": sum(bool(n["asset"]) for n in nodes),
                  "reusedImageCount": sum(bool(n["asset"]) for n in nodes) - len(resources.assets),
                  "expandedSmartObjectCount": sum(bool(node.get("smartExpanded")) for node in nodes),
                  "comparison": comparison, "hidden": hidden, **drawn_by, "issues": issues}
        write_json(staging / "layout.json", layout)
        write_json(staging / "source-layers.json", {"layers": raw_layers})
        write_json(staging / "report.json", report)
        write_json(staging / ".ui-import-state.json", {"documentId": document_id, "sourcePath": str(source)})
        (staging / "report.html").write_text(report_html(layout, report, reference is not None), encoding="utf-8")
    notify(f"Done: {report['spriteCount']} slices; {'the report needs a look' if layout['reviewRequired'] else 'automatic checks passed'}"
           + (f"; {len(hidden)} hidden items not exported" if hidden else ""))
    return {"output": str(output), **report}


def _embedded_image(layer, painter: PhotoCraft) -> tuple[Image.Image, list[str]]:
    """A smart object's own content at the size the artist drew it, and why it is only approximate."""
    try:
        smart = layer.smart_object
        if smart.kind != "data":
            raise ExportError(f"'{layer.name}' is a linked smart object; the PSD does not hold its original.")
        data = smart.data
    except ValueError as exc:
        raise ExportError(f"'{layer.name}' holds no readable embedded content: {exc}") from exc
    if data[:4] != b"8BPS":
        try:
            return Image.open(io.BytesIO(data)).convert("RGBA"), []
        except OSError as exc:
            raise ExportError(f"The embedded content of '{layer.name}' is not an image, so it has no original size.") from exc
    document = open_psd(io.BytesIO(data))
    stored = document.topil(apply_icc=True)
    # Photoshop's stored composite is exact, but a file saved without transparency has a filled background there.
    if stored is not None and "A" in stored.getbands() and stored.getchannel("A").getextrema()[0] < 255:
        return stored.convert("RGBA"), []
    rendered, box, reasons = _draw(painter, document, SourceContext(document, data=data), _inexact_reasons(document, document), ignore_preview=True)
    if rendered is None:
        raise ExportError(f"The embedded document of '{layer.name}' has nothing visible.")
    image = Image.new("RGBA", document.size, (0, 0, 0, 0))
    image.paste(rendered, box[:2])
    return image, reasons


def export_layers(source: str | Path, output: str | Path, picks: list[str] | None = None, *, hidden: bool = False,
                  native: bool = False, progress: Callable[[str], None] | None = None, photocraft: str | None = None) -> dict:
    """Export chosen layers or groups, each as one image and whether or not it is visible in the PSD.

    A pick is a node ID, or several joined by "+" to be combined into one image. hidden adds everything a normal
    export leaves out. native takes smart objects at the size of their embedded content."""
    notify = progress or (lambda message: None)
    output = Path(output).resolve()
    notify("Reading PSD layers…")
    source, psd = open_document(source)
    state = output_state(output, source)
    groups = [[part.strip() for part in pick.split("+")] for pick in picks or []]
    overrides = {}
    for node_id in (part for group in groups for part in group):
        parts = node_id.split("__")
        for depth in range(1, len(parts)):
            overrides["__".join(parts[:depth])] = {"expand": True}
    issues: list[dict] = []

    def issue(code, message, node_id="", severity="warning"):
        issues.append({"code": code, "nodeId": node_id, "severity": severity, "message": message})
    tree = SourceTree(psd, 0, overrides, issue, notify)
    known = {item.id: item for item in tree.raw}
    if hidden:
        groups += [[item.id] for item in tree.hidden() if [item.id] not in groups]
    unknown = {part for group in groups for part in group} - known.keys()
    if unknown:
        reasons = [f"{item.id}: {item.smart_reason}" for item in tree.raw if item.smart_reason]
        raise ExportError(f"The PSD has no such layers: {sorted(unknown)}. " + ("Smart objects that could not be expanded: " + "; ".join(reasons) if reasons else "Use inspect to see the layer IDs."))
    if not groups:
        raise ExportError("No layers to export." + (" This PSD has no hidden content." if hidden else ""))
    order = {item.id: number for number, item in enumerate(tree.raw)}
    nodes = []
    with staging_folder(output) as staging, PhotoCraft(photocraft, source, notify) as painter:
        resources = ResourceStore(staging)
        assembled = Image.new("RGBA", psd.size, (0, 0, 0, 0))
        for group in groups:
            items = sorted((known[node_id] for node_id in dict.fromkeys(group)), key=lambda item: order[item.id])
            first = items[0]
            notify(f"Rendering {len(nodes) + 1}: {' + '.join(item.layer.name for item in items)}")
            reasons, size = set(), None
            if native and len(items) == 1 and first.layer.kind == "smartobject":
                (image, reasons), box = _embedded_image(first.layer, painter), first.box
                size = [image.width, image.height]
                trim = image.getchannel("A").getbbox()
                image = image.crop(trim) if trim else None
            else:
                sheet, image = Image.new("RGBA", psd.size, (0, 0, 0, 0)), None
                for item in items:
                    with revealed(item.layer):
                        part, box, inexact = _draw(painter, item.layer, item.context, _inexact_reasons(item.layer, psd))
                        reasons.update(inexact)
                    part, box = map_render(part, item.context, box) if part is not None else (None, None)
                    if part is not None:
                        sheet.alpha_composite(part, box[:2])
                    outside = item.box
                    if outside[0] < 0 or outside[1] < 0 or outside[2] > psd.width or outside[3] > psd.height:
                        issue("OUTSIDE_CANVAS", "Part of the layer is outside the canvas; the image is cut at the canvas edge.", item.id, "info")
                    parent = item.layer.parent
                    while parent is not None and parent is not item.context.document:
                        if parent.opacity != 255 or parent.has_mask() or parent.has_vector_mask() or effectful(parent):
                            issue("PARENT_STYLE", f"The group around it, '{parent.name}', has opacity, a mask or effects that are not in this image.", item.id)
                        parent = parent.parent
                box = sheet.getchannel("A").getbbox()
                image = sheet.crop(box) if box else None
            node_id = "-".join(item.id for item in items)
            if len(node_id) > 80:
                node_id = "c_" + hashlib.sha256(node_id.encode()).hexdigest()
            if image is None:
                issue("EMPTY_RENDER", "This layer has no pixels to export.", node_id)
                continue
            node = _node(first, "", {}, "image", psd, source.stem)
            node.update(id=node_id, name=node_id, sourceName=" + ".join(item.layer.name for item in items),
                        merged=len(items) > 1 or first.layer.is_group(), approximated=sorted(reasons),
                        sourceVisible=all(item.layer.is_visible() for item in items))
            if len(items) > 1:
                node["combined"] = [item.id for item in items]
            _place(node, resources.add(image, node_id), [round(value) for value in box])
            if size:
                node["nativeSize"] = size
            else:
                assembled.alpha_composite(image, box[:2])
            nodes.append(node)
        if not nodes:
            raise ExportError("None of the chosen layers has visible pixels.")
        assembled.save(staging / "reconstructed.png")
        reference = psd.topil(apply_icc=True)
        if reference is not None:
            reference.convert("RGBA").save(staging / "reference.png")
        drawn_by = _drawn_by(painter, nodes, issues)
        layout = {"schemaVersion": 1, "generator": f"unity-ui-import/{__version__}", "documentId": state.get("documentId") or uuid.uuid4().hex,
                  "name": source.stem, "width": psd.width, "height": psd.height, "selection": True,
                  "origin": "topLeft", "units": "px", "colorSpace": "sRGB", "drawOrder": "backToFront",
                  "sourceSha256": file_sha256(source), "nodes": nodes, "assets": resources.records(),
                  "reviewRequired": any(item["severity"] == "warning" for item in issues), "issues": issues}
        report = {"reviewRequired": layout["reviewRequired"], "nodeCount": len(nodes), "spriteCount": len(resources.assets),
                  "imageNodeCount": len(nodes), "reusedImageCount": len(nodes) - len(resources.assets), "comparison": None, **drawn_by, "issues": issues}
        write_json(staging / "layout.json", layout)
        write_json(staging / "report.json", report)
        write_json(staging / ".ui-import-state.json", {"documentId": layout["documentId"], "sourcePath": str(source)})
        (staging / "report.html").write_text(report_html(layout, report, reference is not None), encoding="utf-8")
    notify(f"Done: {len(nodes)} images")
    return {"output": str(output), **report}
