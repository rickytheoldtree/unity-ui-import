"""Reading and writing export packages, shared by every command; needs no PSD library."""
from __future__ import annotations

import contextlib
import hashlib
import html
import json
import math
import os
import re
import tempfile
from pathlib import Path, PurePosixPath


class ExportError(ValueError):
    pass


def read_json(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ExportError(f"JSON 必须是对象：{path}")
    return data


def safe_file(root: Path, relative: str) -> Path:
    if not relative or "\\" in relative or ":" in relative:
        raise ExportError(f"非法资源路径：{relative}")
    part = PurePosixPath(relative)
    if part.is_absolute() or any(x in (".", "..") for x in part.parts):
        raise ExportError(f"非法资源路径：{relative}")
    target = (root / relative).resolve()
    if not target.is_relative_to(root.resolve()):
        raise ExportError(f"资源路径超出导出目录：{relative}")
    return target


def write_json(path: Path, data: dict):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def file_sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def output_state(output: Path, source: Path) -> dict:
    """An output folder belongs to one source file, so a later export can update it in place."""
    if source.is_relative_to(output):
        raise ExportError("源文件不能放在导出目录里面。")
    state_path = output / ".ui-import-state.json"
    if output.exists() and any(output.iterdir()) and not state_path.is_file():
        raise ExportError("目标目录已有其他文件。请选择空目录，或以前的导出目录。")
    state = read_json(state_path) if state_path.exists() else {}
    if state and os.path.normcase(state.get("sourcePath", "")) != os.path.normcase(str(source)):
        raise ExportError("该导出目录属于另一份源文件，请为每个文件使用独立目录。")
    return state


@contextlib.contextmanager
def staging_folder(output: Path):
    """Build a package aside, then move it into place with the manifest last. Unchanged file names are kept."""
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".ui-import-", dir=output.parent) as temp:
        staging = Path(temp)
        (staging / "sprites").mkdir()
        yield staging
        files = [path for path in staging.rglob("*") if path.is_file()]
        files.sort(key=lambda path: path.name == "layout.json")
        names = {path.relative_to(staging).as_posix() for path in files}
        output.mkdir(parents=True, exist_ok=True)
        for path in files:
            destination = safe_file(output, path.relative_to(staging).as_posix())
            destination.parent.mkdir(parents=True, exist_ok=True)
            os.replace(path, destination)
        # Pictures of an earlier export would be taken for this one's.
        stale = [output / name for name in ("reference.png", "difference.png", "source-layers.json", "motion.json")]
        stale += [path for folder in ("frames", "sequence") for path in (output / folder).rglob("*.png")]
        for path in stale:
            if path.relative_to(output).as_posix() not in names:
                path.unlink(missing_ok=True)


def open_package(path: str | Path) -> dict:
    """Read and check an export package (a folder with layout.json, or that file)."""
    path = Path(path).resolve()
    manifest = path / "layout.json" if path.is_dir() else path
    if manifest.name != "layout.json" or not manifest.is_file():
        raise ExportError("请选择包含 layout.json 的导出目录，或 layout.json 文件。")
    layout = read_json(manifest)
    if layout.get("schemaVersion") != 1 or not isinstance(layout.get("nodes"), list) or not layout["nodes"]:
        raise ExportError("不是受支持的导出包。")
    seen = set()
    for node in layout["nodes"]:
        identifier, parent = node.get("id"), node.get("parentId")
        if not isinstance(identifier, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", identifier) or identifier in seen or (parent and parent not in seen):
            raise ExportError("布局节点重复，或父节点顺序不正确。")
        seen.add(identifier)
        rect = node.get("rect", {})
        if any(not isinstance(rect.get(key), (int, float)) or not math.isfinite(rect[key]) for key in ("x", "y", "width", "height")):
            raise ExportError("布局节点矩形无效：" + identifier)
        if node.get("asset") and not safe_file(manifest.parent, node["asset"]).is_file():
            raise ExportError("缺少切图：" + node["asset"])
    def optional(name):
        return read_json(manifest.parent / name) if (manifest.parent / name).is_file() else {}
    return {"directory": manifest.parent, "manifest": manifest, "layout": layout,
            "report": optional("report.json"), "state": optional(".ui-import-state.json")}


def report_html(layout, report, has_reference):
    rows = "".join(f"<tr><td>{html.escape(i['code'])}</td><td>{html.escape(i['nodeId'])}</td><td>{html.escape(i['message'])}</td></tr>" for i in report["issues"])
    names = "".join(f"<tr><td>{html.escape(n['id'])}</td><td>{html.escape(n.get('name', n['id']))}</td><td>{html.escape(n['sourceName'])}</td><td>{html.escape(n['asset'])}</td></tr>" for n in layout["nodes"])
    gallery = "".join(f'<article><a href="{html.escape(asset["file"], quote=True)}"><img class="thumb" src="{html.escape(asset["file"], quote=True)}"></a><p>{asset["width"]}×{asset["height"]} · {asset["usageCount"]} 个节点引用</p><small>{html.escape(", ".join(asset["nodeIds"]))}</small></article>' for asset in layout.get("assets", []))
    images = ('<figure><figcaption>PSD 缓存参考图</figcaption><img src="reference.png"></figure>' if has_reference else "")
    images += '<figure><figcaption>切图重组结果</figcaption><img src="reconstructed.png"></figure>'
    if report["comparison"]:
        images += '<figure><figcaption>差异放大 4 倍</figcaption><img src="difference.png"></figure>'
    return f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>导出报告 · {html.escape(layout['name'])}</title>
<style>body{{font:15px/1.6 system-ui;margin:32px;background:#161c26;color:#edf2f8}}h1{{font-size:26px}}.images{{display:flex;gap:20px;flex-wrap:wrap}}figure{{margin:0;max-width:32%;min-width:230px}}img{{width:100%;background:repeating-conic-gradient(#394352 0% 25%,#242d3a 0% 50%) 0/20px 20px}}table{{border-collapse:collapse;width:100%;margin:24px 0}}td,th{{text-align:left;border-bottom:1px solid #445;padding:8px;overflow-wrap:anywhere}}code{{color:#9ad9ed}}.gallery{{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:16px}}article{{padding:12px;background:#222c3a;border-radius:8px;overflow-wrap:anywhere}}.thumb{{height:130px;object-fit:contain}}small{{color:#b8c9dc}}</style>
<h1>{html.escape(layout['name'])} · {'需要人工检查' if report['reviewRequired'] else '自动检查通过'}</h1>
<p>{layout['width']} × {layout['height']} px · {report.get('imageNodeCount', report['spriteCount'])} 个图片节点 · {report['spriteCount']} 张独立切图 · 复用 {report.get('reusedImageCount', 0)} 次 · 展开 {report.get('expandedSmartObjectCount', 0)} 个智能对象</p>
<div class="images">{images}</div><h2>检查结果</h2><table><tr><th>项目</th><th>节点</th><th>说明</th></tr>{rows or '<tr><td colspan="3">未发现超过阈值的差异。引擎导入后仍需检查字体与适配。</td></tr>'}</table>
<h2>独立素材与复用</h2><div class="gallery">{gallery}</div><h2>原图层与组件名</h2><table><tr><th>稳定 ID</th><th>组件名</th><th>美术原名</th><th>切图路径</th></tr>{names}</table></html>'''
