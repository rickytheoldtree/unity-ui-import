"""Optional Photoshop-native rendering jobs; the neutral layout contract is unchanged."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from PIL import Image

from .exporter import ExportError, _report_html, file_sha256, read_json, safe_file, write_json


def prepare_job(output: str | Path) -> Path:
    output = Path(output).resolve()
    layout = read_json(output / "layout.json")
    state = read_json(output / ".auto-ui-state.json")
    if state["documentId"] != layout["documentId"]:
        raise ExportError("布局与源文件身份不一致。")
    source = Path(state["sourcePath"])
    if file_sha256(source) != layout["sourceSha256"]:
        raise ExportError("PSD 在上次导出后已改变，请先重新导出布局。")
    nodes = [{"id": n["id"], "sourceLayerId": n["sourceLayerId"]} for n in layout["nodes"] if n["asset"]]
    if any(n["id"].startswith("f_") for n in nodes):
        raise ExportError("Photoshop 原生入口需要所有导出图层具有唯一 PSD ID。")
    native = output / "native-render"
    native.mkdir(exist_ok=True)
    plan = {"source": str(source), "destination": str(native), "documentId": layout["documentId"],
            "sourceSha256": layout["sourceSha256"], "sourceBytes": source.stat().st_size,
            "width": layout["width"], "height": layout["height"], "nodes": nodes}
    template = Path(__file__).with_name("photoshop_export.jsx").read_text(encoding="utf-8")
    script = output / "photoshop-export.jsx"
    script.write_text(template.replace("/*AUTO_UI_PLAN*/", "var plan = " + json.dumps(plan, ensure_ascii=True) + ";"), encoding="utf-8")
    return script


def finalize_job(output: str | Path) -> dict:
    import numpy as np

    output = Path(output).resolve()
    layout = read_json(output / "layout.json")
    state = read_json(output / ".auto-ui-state.json")
    native = output / "native-render"
    result = read_json(native / "result.json")
    if (result.get("documentId") != layout["documentId"] or result.get("sourceSha256") != layout["sourceSha256"]
            or file_sha256(Path(state["sourcePath"])) != layout["sourceSha256"]):
        raise ExportError("原生结果与当前源文件不匹配，请重新导出。")
    expected = {node["id"] for node in layout["nodes"] if node["asset"]}
    entries = {entry["id"]: entry for entry in result["nodes"]}
    if set(entries) != expected or len(result["nodes"]) != len(expected):
        raise ExportError("Photoshop 导出的节点不完整。")
    with tempfile.TemporaryDirectory(prefix=".auto-ui-native-", dir=output.parent) as temp:
        staging = Path(temp)
        (staging / "sprites").mkdir()
        assembled = Image.new("RGBA", (layout["width"], layout["height"]))
        for node in layout["nodes"]:
            if not node["asset"]:
                continue
            entry = entries[node["id"]]
            rect = entry["rect"]
            if any(not isinstance(rect.get(k), int) for k in ("x", "y", "width", "height")) or rect["x"] < 0 or rect["y"] < 0 or rect["width"] <= 0 or rect["height"] <= 0 or rect["x"] + rect["width"] > layout["width"] or rect["y"] + rect["height"] > layout["height"]:
                raise ExportError("原生结果矩形无效。")
            with Image.open(safe_file(native, "img_" + node["id"] + ".png")) as image:
                image = image.convert("RGBA")
                if image.size != (rect["width"], rect["height"]):
                    raise ExportError("原生切图尺寸与结果不一致。")
                image.save(safe_file(staging, node["asset"]))
                assembled.alpha_composite(image, (rect["x"], rect["y"]))
            node["rect"] = rect
            node["trimOffset"] = {"x": rect["x"] - node["layoutRect"]["x"], "y": rect["y"] - node["layoutRect"]["y"]}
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
        layout["renderBackend"] = "photoshop"
        layout["reviewRequired"] = any(i["severity"] == "warning" for i in issues)
        report = {"reviewRequired": layout["reviewRequired"], "nodeCount": len(layout["nodes"]),
                  "spriteCount": len(expected), "comparison": comparison, "issues": issues}
        write_json(staging / "layout.json", layout)
        write_json(staging / "report.json", report)
        (staging / "report.html").write_text(_report_html(layout, report, reference_path.exists()), encoding="utf-8")
        files = [p for p in staging.rglob("*") if p.is_file()]
        files.sort(key=lambda p: p.name == "layout.json")
        for path in files:
            destination = safe_file(output, path.relative_to(staging).as_posix())
            os.replace(path, destination)
    return {"output": str(output), **report}
