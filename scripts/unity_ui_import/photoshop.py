"""Optional Photoshop-native rendering jobs; the neutral layout contract is unchanged."""
from __future__ import annotations

import json
import hashlib
import io
import os
import tempfile
import uuid
from pathlib import Path

from PIL import Image
from psd_tools import PSDImage

from .package_io import ExportError, file_sha256, read_json, report_html, safe_file, write_json
from .resources import ResourceStore
from .source_tree import SourceContext, map_render


def native_nodes(layout: dict, all_nodes: bool = False) -> list[dict]:
    """Image nodes Photoshop must render; packages without nativeReasons predate the check and render all.

    The job renders one layer or group at its size on the canvas, so combined layers and smart objects taken at
    their own size stay as they are."""
    return [node for node in layout["nodes"] if node["asset"] and "combined" not in node and "nativeSize" not in node
            and (all_nodes or "nativeReasons" not in node or node["nativeReasons"])]


def prepare_job(output: str | Path, *, automatic: bool = False, all_nodes: bool = False) -> Path:
    output = Path(output).resolve()
    layout = read_json(output / "layout.json")
    state = read_json(output / ".ui-import-state.json")
    if state["documentId"] != layout["documentId"]:
        raise ExportError("The layout belongs to a different source file.")
    source = Path(state["sourcePath"])
    if file_sha256(source) != layout["sourceSha256"]:
        raise ExportError("The PSD changed after the last export; export it again first.")
    image_nodes = native_nodes(layout, all_nodes)
    if not image_nodes:
        raise ExportError("No image needs Photoshop: they already match it, or do not come from a single PSD layer. Add --all-nodes to render all of them anyway.")
    if any(n["id"].startswith("f_") or "__f_" in n["id"] for n in image_nodes):
        raise ExportError("Photoshop rendering needs a unique PSD ID on every exported layer.")
    native = output / "native-render"
    native.mkdir(exist_ok=True)
    documents = {(): (None, source)}
    nodes = []
    for node in image_nodes:
        chain = node.get("sourceLayerPath", [node["sourceLayerId"]])
        document_chain = tuple(chain[:-1])
        for depth in range(1, len(document_chain) + 1):
            key = document_chain[:depth]
            if key in documents:
                continue
            parent, parent_path = documents[key[:-1]]
            if parent is None:
                parent = PSDImage.open(parent_path)
                documents[key[:-1]] = (parent, parent_path)
            layer = next((layer for layer in parent.descendants() if int(layer.layer_id) == key[-1]), None)
            if layer is None or layer.kind != "smartobject" or layer.smart_object.kind != "data":
                raise ExportError("The embedded smart object used by the Photoshop job does not exist.")
            data = layer.smart_object.data
            digest = hashlib.sha256(data).hexdigest()
            inputs = native / "inputs"
            inputs.mkdir(exist_ok=True)
            input_path = inputs / ("embedded_" + digest + ".psb")
            if not input_path.exists() or file_sha256(input_path) != digest:
                input_path.write_bytes(data)
            documents[key] = (PSDImage.open(io.BytesIO(data)), input_path)
        nodes.append({"id": node["id"], "sourceLayerId": chain[-1] if chain else -1,
                      "sourceDocument": str(documents[document_chain][1]),
                      "sourceCanvas": node.get("sourceCanvas", [layout["width"], layout["height"]]),
                      "sourceClipLayerIds": node.get("sourceClipLayerIds", []),
                      "hideEffectsOf": node.get("hideEffectsOf", []), "hideLayerIds": node.get("hideLayerIds", [])})
    nodes.sort(key=lambda node: node["sourceDocument"])
    plan = {"source": str(source), "destination": str(native), "documentId": layout["documentId"],
            "jobId": uuid.uuid4().hex, "quiet": automatic,
            "sourceSha256": layout["sourceSha256"], "sourceBytes": source.stat().st_size,
            "width": layout["width"], "height": layout["height"], "visibility": layout.get("visibility", {}), "nodes": nodes}
    template = Path(__file__).with_name("photoshop_export.jsx").read_text(encoding="utf-8")
    script = output / "photoshop-export.jsx"
    script.write_text(template.replace("/*PLAN*/", "var plan = " + json.dumps(plan, ensure_ascii=True) + ";"), encoding="utf-8")
    write_json(native / "job.json", {"jobId": plan["jobId"], "sourceSha256": plan["sourceSha256"],
                                     "nodeIds": [node["id"] for node in nodes]})
    return script


def finalize_job(output: str | Path) -> dict:
    import numpy as np

    output = Path(output).resolve()
    layout = read_json(output / "layout.json")
    state = read_json(output / ".ui-import-state.json")
    previous = read_json(output / "report.json") if (output / "report.json").is_file() else {}
    native = output / "native-render"
    result = read_json(native / "result.json")
    image_ids = {node["id"] for node in layout["nodes"] if node["asset"]}
    expected = image_ids
    if (native / "job.json").is_file():
        job = read_json(native / "job.json")
        if result.get("jobId") != job.get("jobId"):
            raise ExportError("The Photoshop result belongs to an earlier job; this one has not finished.")
        expected = set(job.get("nodeIds", image_ids))
        if not expected <= image_ids:
            raise ExportError("The Photoshop job refers to nodes that are no longer in the layout; create the job again.")
    if (result.get("documentId") != layout["documentId"] or result.get("sourceSha256") != layout["sourceSha256"]
            or file_sha256(Path(state["sourcePath"])) != layout["sourceSha256"]):
        raise ExportError("The Photoshop result does not match the current source file; export again.")
    entries = {entry["id"]: entry for entry in result["nodes"]}
    if set(entries) != expected or len(result["nodes"]) != len(expected):
        raise ExportError("Photoshop did not export every node.")
    with tempfile.TemporaryDirectory(prefix=".ui-import-native-", dir=output.parent) as temp:
        staging = Path(temp)
        (staging / "sprites").mkdir()
        resources = ResourceStore(staging)
        assembled = Image.new("RGBA", (layout["width"], layout["height"]))
        for node in layout["nodes"]:
            if not node["asset"]:
                continue
            if node["id"] not in expected:
                # psd-tools already matches Photoshop here; keep the existing sprite.
                with Image.open(safe_file(output, node["asset"])) as image:
                    image = image.convert("RGBA")
                asset = resources.add(image, node["id"])
                node["assetId"], node["asset"] = asset["id"], asset["file"]
                if "nativeSize" not in node:
                    assembled.alpha_composite(image, (node["rect"]["x"], node["rect"]["y"]))
                continue
            entry = entries[node["id"]]
            rect = entry["rect"]
            canvas = node.get("sourceCanvas", [layout["width"], layout["height"]])
            if any(not isinstance(rect.get(k), int) for k in ("x", "y", "width", "height")) or rect["x"] < 0 or rect["y"] < 0 or rect["width"] <= 0 or rect["height"] <= 0 or rect["x"] + rect["width"] > canvas[0] or rect["y"] + rect["height"] > canvas[1]:
                raise ExportError("Invalid rectangle in the Photoshop result.")
            with Image.open(safe_file(native, "img_" + node["id"] + ".png")) as image:
                image = image.convert("RGBA")
                if image.size != (rect["width"], rect["height"]):
                    raise ExportError("The size of a slice from Photoshop does not match its result.")
                context = SourceContext(None, tuple(node.get("sourceTransform", [1, 1, 0, 0])),
                                        clip=tuple(node.get("sourceClip", [0, 0, layout["width"], layout["height"]])))
                image, box = map_render(image, context, (rect["x"], rect["y"], rect["x"] + rect["width"], rect["y"] + rect["height"]))
                if image is None:
                    raise ExportError("The Photoshop result has no visible pixels after mapping.")
                asset = resources.add(image, node["id"])
                node["assetId"], node["asset"] = asset["id"], asset["file"]
                assembled.alpha_composite(image, box[:2])
            node["rect"] = {"x": box[0], "y": box[1], "width": box[2] - box[0], "height": box[3] - box[1]}
            node["trimOffset"] = {"x": box[0] - node["layoutRect"]["x"], "y": box[1] - node["layoutRect"]["y"]}
        assembled.save(staging / "reconstructed.png")
        issues = [issue for issue in layout["issues"] if issue["code"] not in ("LAYER_EFFECTS", "ADJUSTMENT_LAYER", "VISUAL_DIFFERENCE")]
        reference_path = output / "reference.png"
        comparison = None
        # Chosen layers or a switched state never add up to the page Photoshop stored.
        if reference_path.exists() and not layout.get("selection") and not layout.get("visibility"):
            with Image.open(reference_path) as reference:
                def rgba(image):
                    pixels = np.asarray(image.convert("RGBA"), dtype=np.float32) / 255
                    pixels[..., :3] *= pixels[..., 3:4]
                    return pixels
                delta = np.abs(rgba(reference) - rgba(assembled))
                fraction = float(np.mean(np.max(delta, axis=2) > 3 / 255))
                comparison = {"differentPixelFraction": fraction, "maxChannelDelta": float(delta.max()), "tolerance": 3 / 255, "reviewThreshold": 0.002}
                Image.fromarray(np.minimum(255, delta[..., :3] * 255 * 4).astype(np.uint8)).save(staging / "difference.png")
                if fraction > 0.002:
                    issues.append({"code": "VISUAL_DIFFERENCE", "severity": "warning", "nodeId": "", "message": f"{fraction:.2%} of the pixels still exceed the tolerance after rendering with Photoshop; check groups and blending."})
        layout["issues"] = issues
        layout["renderBackend"] = "photoshop" if expected == image_ids else "hybrid"
        layout["assets"] = resources.records()
        layout["reviewRequired"] = any(i["severity"] == "warning" for i in issues)
        report = {"reviewRequired": layout["reviewRequired"], "nodeCount": len(layout["nodes"]),
                  "spriteCount": len(resources.assets), "imageNodeCount": len(image_ids),
                  "nativeNodeCount": len(expected), "reusedImageCount": len(image_ids) - len(resources.assets),
                  "expandedSmartObjectCount": sum(bool(node.get("smartExpanded")) for node in layout["nodes"]),
                  "comparison": comparison, **({"hidden": previous["hidden"]} if "hidden" in previous else {}), "issues": issues}
        write_json(staging / "layout.json", layout)
        write_json(staging / "report.json", report)
        (staging / "report.html").write_text(report_html(layout, report, reference_path.exists()), encoding="utf-8")
        files = [p for p in staging.rglob("*") if p.is_file()]
        files.sort(key=lambda p: p.name == "layout.json")
        for path in files:
            destination = safe_file(output, path.relative_to(staging).as_posix())
            os.replace(path, destination)
    return {"output": str(output), **report}
