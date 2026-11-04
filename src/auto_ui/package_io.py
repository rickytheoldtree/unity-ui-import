"""Reading and writing export packages, shared by every command; needs no PSD library."""
from __future__ import annotations

import hashlib
import html
import json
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


def report_html(layout, report, has_reference):
    rows = "".join(f"<tr><td>{html.escape(i['code'])}</td><td>{html.escape(i['nodeId'])}</td><td>{html.escape(i['message'])}</td></tr>" for i in report["issues"])
    names = "".join(f"<tr><td>{html.escape(n['id'])}</td><td>{html.escape(n.get('name', n['id']))}</td><td>{html.escape(n['sourceName'])}</td><td>{html.escape(n['asset'])}</td></tr>" for n in layout["nodes"])
    composition_note = ""
    if report.get("composition"):
        composition_note = f"<p>组装包：已排除 {report['composition']['removedNodeCount']} 个参考节点，生成 {report.get('buttonCount', 0)} 个按钮。右侧预览仅包含保留的界面，参考原图仍含原始背景；不将主动移除的内容计为新的像素错误。</p>"
        if report.get("sourceComparison"):
            fraction = report["sourceComparison"]["differentPixelFraction"]
            composition_note += f"<p>源切图包与 PSD 缓存的整体像素差异为 {fraction:.2%}，此源图效果仍需验收。</p>"
    gallery = "".join(f'<article><a href="{html.escape(asset["file"], quote=True)}"><img class="thumb" src="{html.escape(asset["file"], quote=True)}"></a><p>{asset["width"]}×{asset["height"]} · {asset["usageCount"]} 个节点引用</p><small>{html.escape(", ".join(asset["nodeIds"]))}</small></article>' for asset in layout.get("assets", []))
    images = ('<figure><figcaption>PSD 缓存参考图</figcaption><img src="reference.png"></figure>' if has_reference else "")
    images += '<figure><figcaption>切图重组结果</figcaption><img src="reconstructed.png"></figure>'
    if report["comparison"]:
        images += '<figure><figcaption>差异放大 4 倍</figcaption><img src="difference.png"></figure>'
    return f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>Auto UI · {html.escape(layout['name'])}</title>
<style>body{{font:15px/1.6 system-ui;margin:32px;background:#161c26;color:#edf2f8}}h1{{font-size:26px}}.images{{display:flex;gap:20px;flex-wrap:wrap}}figure{{margin:0;max-width:32%;min-width:230px}}img{{width:100%;background:repeating-conic-gradient(#394352 0% 25%,#242d3a 0% 50%) 0/20px 20px}}table{{border-collapse:collapse;width:100%;margin:24px 0}}td,th{{text-align:left;border-bottom:1px solid #445;padding:8px;overflow-wrap:anywhere}}code{{color:#9ad9ed}}.gallery{{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:16px}}article{{padding:12px;background:#222c3a;border-radius:8px;overflow-wrap:anywhere}}.thumb{{height:130px;object-fit:contain}}small{{color:#b8c9dc}}</style>
<h1>{html.escape(layout['name'])} · {'需要人工检查' if report['reviewRequired'] else '自动检查通过'}</h1>
{composition_note}
<p>{layout['width']} × {layout['height']} px · {report.get('imageNodeCount', report['spriteCount'])} 个图片节点 · {report['spriteCount']} 张独立切图 · 复用 {report.get('reusedImageCount', 0)} 次 · 展开 {report.get('expandedSmartObjectCount', 0)} 个智能对象</p>
<div class="images">{images}</div><h2>检查结果</h2><table><tr><th>项目</th><th>节点</th><th>说明</th></tr>{rows or '<tr><td colspan="3">未发现超过阈值的差异。引擎导入后仍需检查字体与适配。</td></tr>'}</table>
<h2>独立素材与复用</h2><div class="gallery">{gallery}</div><h2>原图层与组件名</h2><table><tr><th>稳定 ID</th><th>组件名</th><th>美术原名</th><th>切图路径</th></tr>{names}</table></html>'''
