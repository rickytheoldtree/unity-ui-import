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

from .exporter import ExportError, _report_html, file_sha256, read_json, safe_file, write_json
from .resources import ResourceStore
from .source_tree import SourceContext, map_render


def native_nodes(layout: dict, all_nodes: bool = False) -> list[dict]:
    """Image nodes Photoshop must render; packages without nativeReasons predate the check and render all."""
    return [node for node in layout["nodes"] if node["asset"]
            and (all_nodes or "nativeReasons" not in node or node["nativeReasons"])]


def prepare_job(output: str | Path, *, automatic: bool = False, all_nodes: bool = False) -> Path:
    output = Path(output).resolve()
    layout = read_json(output / "layout.json")
    state = read_json(output / ".auto-ui-state.json")
    if state["documentId"] != layout["documentId"]:
        raise ExportError("布局与源文件身份不一致。")
    source = Path(state["sourcePath"])
    if file_sha256(source) != layout["sourceSha256"]:
        raise ExportError("PSD 在上次导出后已改变，请先重新导出布局。")
    image_nodes = native_nodes(layout, all_nodes)
    if not image_nodes:
        raise ExportError("当前切图没有图层效果、调整层、混合模式、蒙版羽化或矢量填充，psd-tools 结果已与 Photoshop 一致，无需 PS 渲染。如仍要全部重渲染，请使用 --all-nodes。")
    if any(n["id"].startswith("f_") or "__f_" in n["id"] for n in image_nodes):
        raise ExportError("Photoshop 原生入口需要所有导出图层具有唯一 PSD ID。")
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
                raise ExportError("原生任务引用的内嵌智能对象不存在。")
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
                      "hideEffectsOf": node.get("hideEffectsOf", [])})
    nodes.sort(key=lambda node: node["sourceDocument"])
    plan = {"source": str(source), "destination": str(native), "documentId": layout["documentId"],
            "jobId": uuid.uuid4().hex, "quiet": automatic,
            "sourceSha256": layout["sourceSha256"], "sourceBytes": source.stat().st_size,
            "width": layout["width"], "height": layout["height"], "nodes": nodes}
    template = Path(__file__).with_name("photoshop_export.jsx").read_text(encoding="utf-8")
    script = output / "photoshop-export.jsx"
    script.write_text(template.replace("/*AUTO_UI_PLAN*/", "var plan = " + json.dumps(plan, ensure_ascii=True) + ";"), encoding="utf-8")
    write_json(native / "job.json", {"jobId": plan["jobId"], "sourceSha256": plan["sourceSha256"],
                                     "nodeIds": [node["id"] for node in nodes]})
    return script


def finalize_job(output: str | Path) -> dict:
    import numpy as np

    output = Path(output).resolve()
    layout = read_json(output / "layout.json")
    state = read_json(output / ".auto-ui-state.json")
    native = output / "native-render"
    result = read_json(native / "result.json")
    image_ids = {node["id"] for node in layout["nodes"] if node["asset"]}
    expected = image_ids
    if (native / "job.json").is_file():
        job = read_json(native / "job.json")
        if result.get("jobId") != job.get("jobId"):
            raise ExportError("原生结果属于上一次任务，本次 Photoshop 导出尚未完成。")
        expected = set(job.get("nodeIds", image_ids))
        if not expected <= image_ids:
            raise ExportError("原生任务引用的节点已不在当前布局中，请重新生成任务。")
    if (result.get("documentId") != layout["documentId"] or result.get("sourceSha256") != layout["sourceSha256"]
            or file_sha256(Path(state["sourcePath"])) != layout["sourceSha256"]):
        raise ExportError("原生结果与当前源文件不匹配，请重新导出。")
    entries = {entry["id"]: entry for entry in result["nodes"]}
    if set(entries) != expected or len(result["nodes"]) != len(expected):
        raise ExportError("Photoshop 导出的节点不完整。")
    with tempfile.TemporaryDirectory(prefix=".auto-ui-native-", dir=output.parent) as temp:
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
                assembled.alpha_composite(image, (node["rect"]["x"], node["rect"]["y"]))
                continue
            entry = entries[node["id"]]
            rect = entry["rect"]
            canvas = node.get("sourceCanvas", [layout["width"], layout["height"]])
            if any(not isinstance(rect.get(k), int) for k in ("x", "y", "width", "height")) or rect["x"] < 0 or rect["y"] < 0 or rect["width"] <= 0 or rect["height"] <= 0 or rect["x"] + rect["width"] > canvas[0] or rect["y"] + rect["height"] > canvas[1]:
                raise ExportError("原生结果矩形无效。")
            with Image.open(safe_file(native, "img_" + node["id"] + ".png")) as image:
                image = image.convert("RGBA")
                if image.size != (rect["width"], rect["height"]):
                    raise ExportError("原生切图尺寸与结果不一致。")
                context = SourceContext(None, tuple(node.get("sourceTransform", [1, 1, 0, 0])),
                                        clip=tuple(node.get("sourceClip", [0, 0, layout["width"], layout["height"]])))
                image, box = map_render(image, context, (rect["x"], rect["y"], rect["x"] + rect["width"], rect["y"] + rect["height"]))
                if image is None:
                    raise ExportError("原生结果映射后没有可见像素。")
                asset = resources.add(image, node["id"])
                node["assetId"], node["asset"] = asset["id"], asset["file"]
                assembled.alpha_composite(image, box[:2])
            node["rect"] = {"x": box[0], "y": box[1], "width": box[2] - box[0], "height": box[3] - box[1]}
            node["trimOffset"] = {"x": box[0] - node["layoutRect"]["x"], "y": box[1] - node["layoutRect"]["y"]}
        assembled.save(staging / "reconstructed.png")
        issues = [issue for issue in layout["issues"] if issue["code"] not in ("LAYER_EFFECTS", "ADJUSTMENT_LAYER", "VISUAL_DIFFERENCE")]
        reference_path = output / "reference.png"
        comparison = None
        if reference_path.exists():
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
                    issues.append({"code": "VISUAL_DIFFERENCE", "severity": "warning", "nodeId": "", "message": f"Photoshop 重组图仍有 {fraction:.2%} 像素超过容差；请检查分组和依赖。"})
        layout["issues"] = issues
        layout["renderBackend"] = "photoshop" if expected == image_ids else "hybrid"
        layout["assets"] = resources.records()
        layout["reviewRequired"] = any(i["severity"] == "warning" for i in issues)
        report = {"reviewRequired": layout["reviewRequired"], "nodeCount": len(layout["nodes"]),
                  "spriteCount": len(resources.assets), "imageNodeCount": len(image_ids),
                  "nativeNodeCount": len(expected), "reusedImageCount": len(image_ids) - len(resources.assets),
                  "expandedSmartObjectCount": sum(bool(node.get("smartExpanded")) for node in layout["nodes"]),
                  "comparison": comparison, "issues": issues}
        write_json(staging / "layout.json", layout)
        write_json(staging / "report.json", report)
        (staging / "report.html").write_text(_report_html(layout, report, reference_path.exists()), encoding="utf-8")
        files = [p for p in staging.rglob("*") if p.is_file()]
        files.sort(key=lambda p: p.name == "layout.json")
        for path in files:
            destination = safe_file(output, path.relative_to(staging).as_posix())
            os.replace(path, destination)
    return {"output": str(output), **report}
