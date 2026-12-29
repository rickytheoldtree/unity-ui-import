"""Read a PSD without rendering it: what layers it holds, and what changed between two versions."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from PIL import Image, ImageDraw
from psd_tools.api.layers import AdjustmentLayer, FillLayer

from .exporter import _effectful, _render, _text, open_document
from .matching import body_box, compare
from .psd_style import hex_color, layer_style, style_changes
from .sheet import label_font
from .source_tree import SourceTree, revealed


def _tree(psd, depth: int) -> SourceTree:
    return SourceTree(psd, depth, {}, lambda *_, **__: None, lambda _: None)


def _embedded_size(layer) -> str:
    """Size of a smart object's own content, read from its file header."""
    try:
        smart = layer.smart_object
        if smart.kind != "data":
            return "linked file"
        data = smart.data
    except (ValueError, AttributeError):
        return ""
    if data[:4] == b"8BPS":
        return f"{int.from_bytes(data[18:22], 'big')}×{int.from_bytes(data[14:18], 'big')}"
    if data[:4] == b"\x89PNG":
        return f"{int.from_bytes(data[16:20], 'big')}×{int.from_bytes(data[20:24], 'big')}"
    return smart.detected_filetype or ""


def describe_psd(source: str | Path, smart_depth: int = 0) -> str:
    """The layer tree as text, one line per layer, hidden ones included."""
    source, psd = open_document(source)
    tree = _tree(psd, smart_depth)
    lines, hidden = [], tree.hidden()

    def walk(nodes, level):
        # Photoshop lists the front layer first.
        for node in reversed(nodes):
            layer = node.layer
            left, top, right, bottom = (round(value) for value in node.box)
            notes = [] if layer.visible else ["hidden"]
            if layer.kind == "smartobject":
                size = _embedded_size(layer)
                notes.append("smart object" + (f", original {size}" if size else ""))
            elif layer.kind not in ("pixel", "group"):
                notes.append({"type": "text"}.get(layer.kind, layer.kind))
            if layer.kind == "type":
                text = _text(layer)
                notes.append(json.dumps(text["content"], ensure_ascii=False) + f" {text['font']} {text['fontSize']:.1f} "
                             + hex_color(text["color"][key] for key in "rgb"))
            if layer.opacity != 255:
                notes.append(f"opacity {layer.opacity / 255:.0%}")
            if layer.blend_mode.name not in ("NORMAL", "PASS_THROUGH"):
                notes.append("blend " + layer.blend_mode.name)
            if layer.clipping:
                notes.append("clipped")
            if layer.has_mask() or layer.has_vector_mask():
                notes.append("mask")
            if _effectful(layer):
                notes.append("effects " + "/".join(type(effect).__name__ for effect in layer.effects if effect.enabled))
            lines.append(f"{'  ' * level}{node.id}  {layer.name}{'/' if layer.is_group() else ''}  "
                         f"{left},{top} {right - left}×{bottom - top}" + (f"  [{'; '.join(notes)}]" if notes else ""))
            walk(node.children, level + 1)
    walk(tree.children, 0)
    head = [f"{source.name}: {psd.width}×{psd.height}, {len(tree.raw)} layers. Each line: ID  name  x,y width×height (canvas pixels, origin at the top left); front layers come first."]
    if hidden:
        head.append(f"A plain export leaves out {len(hidden)} hidden items: " + ", ".join(f"{node.id} {node.layer.name}" for node in hidden)
                    + ". Take single images with export --layers or --hidden, and another state with export --show/--hide.")
    return "\n".join(head + lines)


def _digest(layer) -> str:
    """Identity of what a layer draws, from the stored data; no rendering."""
    digest = hashlib.sha256()
    if layer.kind == "smartobject":
        try:
            smart = layer.smart_object
            digest.update(smart.data if smart.kind == "data" else smart.filename.encode())
            digest.update(repr(smart.transform_box).encode())
        except (ValueError, AttributeError):
            pass
    for channel in getattr(layer, "_channels", None) or []:
        digest.update(channel.data)
    # Adjustment and fill layers keep their picture in settings instead of channels.
    if isinstance(layer, (AdjustmentLayer, FillLayer)) and layer._data is not None:
        digest.update(layer._data.tobytes() if hasattr(layer._data, "tobytes") else repr(layer._data).encode())
    return digest.hexdigest()


def _facts(node) -> dict:
    layer = node.layer
    return {"name": layer.name, "path": " / ".join(node.names), "rect": [round(value) for value in node.box],
            "visible": bool(layer.visible), "opacity": layer.opacity, "blend": layer.blend_mode.name,
            "fillOpacity": layer.fill_opacity, "style": layer_style(layer),
            "effects": [effect.descriptor.tobytes() for effect in layer.effects if effect.enabled] if _effectful(layer) else [],
            "text": layer.text if layer.kind == "type" else None, "pixels": None if layer.is_group() else _digest(layer)}


def diff_psd(old: str | Path, new: str | Path, output: str | Path | None = None) -> dict:
    """Layers added, removed or changed in a new version of a PSD.

    Layers are paired by Photoshop's layer ID, which survives "save as"; what is left is paired by its name and group."""
    documents = [open_document(path)[1] for path in (old, new)]
    before, after = ({node.id: node for node in _tree(psd, 0).raw} for psd in documents)
    # A rebuilt file numbers its layers anew, so equal IDs only count when the name or the content agrees.
    pairs = {}
    facts = [{key: _facts(node) for key, node in side.items()} for side in (before, after)]
    for key in before.keys() & after.keys():
        first, second = facts[0][key], facts[1][key]
        if first["name"] == second["name"] or (first["pixels"] and first["pixels"] == second["pixels"]):
            pairs[key] = key
    for match in ("path", "pixels"):
        free = {}
        for key in after.keys() - set(pairs.values()):
            free.setdefault(facts[1][key][match], []).append(key)
        for key in sorted(before.keys() - pairs.keys()):
            value = facts[0][key][match]
            if value and len(free.get(value, [])) == 1:
                pairs[key] = free.pop(value)[0]
    # Renamed and redrawn at once: an equal ID still tells when the text or the place stayed.
    for key in (before.keys() - pairs.keys()) & (after.keys() - set(pairs.values())):
        first, second = facts[0][key], facts[1][key]
        if before[key].layer.kind == after[key].layer.kind and (first["text"] or first["rect"]) == (second["text"] or second["rect"]):
            pairs[key] = key
    compared = ("name", "rect", "visible", "opacity", "fillOpacity", "blend", "effects", "text", "pixels")
    changed = []
    for key, other in pairs.items():
        first, second = facts[0][key], facts[1][other]
        # A group's box only follows its children.
        fields = [field for field in compared if first[field] != second[field] and not (field == "rect" and before[key].layer.is_group())]
        style = style_changes(first["style"], second["style"])
        if style:
            # The style already says what changed in the effects.
            fields = [field for field in fields if field != "effects"] + ["style"]
        if fields:
            changed.append({"old": key, "new": other, "name": second["path"], "changes": fields,
                            **({"oldName": first["name"]} if "name" in fields else {}),
                            **{field: [first[field], second[field]] for field in fields if field not in ("name", "pixels", "effects", "style")},
                            **({"style": style} if style else {})})
    order = {key: number for number, key in enumerate(after)}
    changed.sort(key=lambda entry: order[entry["new"]])
    result = {"old": str(old), "new": str(new), "canvas": [list(psd.size) for psd in documents],
              "added": [{"new": key, "name": facts[1][key]["path"], "rect": facts[1][key]["rect"], "visible": facts[1][key]["visible"]}
                        for key in after if key not in pairs.values()],
              "removed": [{"old": key, "name": facts[0][key]["path"], "rect": facts[0][key]["rect"], "visible": facts[0][key]["visible"]}
                          for key in before if key not in pairs],
              "changed": []}
    # Saving a file again rewrites text and smart object pixels, so only a visible difference counts; a changed setting always does.
    rows, real = [], []
    for entry in changed:
        drawn = not after[entry["new"]].layer.is_group() and not isinstance(after[entry["new"]].layer, AdjustmentLayer)
        if drawn and {"pixels", "effects", "style", "text"} & set(entry["changes"]):
            images = [_picture(before[entry["old"]]), _picture(after[entry["new"]])]
            error = compare(*images)[0] if all(images) and all(body_box(image) for image in images) else float(images[0] != images[1])
            if error <= 0.01:
                entry["changes"] = [change for change in entry["changes"] if change not in ("pixels", "effects")]
            else:
                entry["visualDifference"] = round(error, 4)
            if error > 0.01 or "style" in entry["changes"]:
                rows.append((f"{entry['old']} → {entry['new']}  {entry['name']}", images))
        if entry["changes"]:
            real.append(entry)
    result["changed"] = real
    for entry in result["added"] if output else []:
        if not after[entry["new"]].layer.is_group():
            rows.append((f"added {entry['new']}  {entry['name']}", [None, _picture(after[entry["new"]])]))
    if output and rows:
        _sheet(rows, Path(output))
        result["sheet"] = str(output)
    return result


def _picture(node) -> Image.Image | None:
    with revealed(node.layer):
        return _render(node.layer, node.context.document)[0]


def _sheet(rows, output: Path):
    """Old and new picture of each changed layer, side by side."""
    tile, label, gap, columns = 200, 22, 8, 3
    width, height = 2 * tile + 3 * gap, tile + label + gap
    sheet = Image.new("RGB", (columns * width, -(-len(rows) // columns) * height), (118, 118, 140))
    draw, font = ImageDraw.Draw(sheet), label_font(13)
    for number, (title, images) in enumerate(rows):
        left, top = number % columns * width + gap, number // columns * height
        draw.text((left, top + 3), title[:42], fill=(255, 255, 255), font=font)
        for column, image in enumerate(images):
            if image is not None:
                image.thumbnail((tile, tile))
                sheet.paste(image, (left + column * (tile + gap), top + label), image)
    output.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output)
