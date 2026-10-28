from __future__ import annotations

import hashlib
import html
import json
import os
import tempfile
import uuid
from pathlib import Path, PurePosixPath
from typing import Callable

import numpy as np
from PIL import Image
from psd_tools import PSDImage
from psd_tools.api.layers import AdjustmentLayer
from psd_tools.composite.utils import has_fill
from psd_tools.constants import BlendMode

from . import __version__
from .resources import ResourceStore
from .source_tree import SourceTree, SourceNode, SourceContext, map_render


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
        paragraphs = list(layer.typesetting)
        for paragraph in paragraphs:
            for run in paragraph:
                style = run.style
                argb = style.fill_color or (1.0, 1.0, 1.0, 1.0)
                entry = {"content": run.text, "font": style.font_name,
                         "fontSize": float(style.font_size or 24),
                         "color": {"a": float(argb[0]), "r": float(argb[1]),
                                   "g": float(argb[2]), "b": float(argb[3])}}
                result["runs"].append(entry)
        if result["runs"]:
            result.update({k: v for k, v in result["runs"][0].items() if k != "content"})
        if paragraphs:
            justification = str(paragraphs[0].style.justification.name).lower()
            result["alignment"] = "center" if "center" in justification else "right" if "right" in justification else "left"
        result["transform"] = [float(v) for v in layer.transform]
    except (AttributeError, KeyError, TypeError, ValueError, IndexError) as exc:
        result["metadataWarning"] = str(exc)
    return result


def _effectful(layer) -> bool:
    return bool(layer.effects and layer.effects.enabled and len(layer.effects))


def _needs_backdrop(layer) -> bool:
    return (not layer.clipping and (layer.blend_mode not in (BlendMode.NORMAL, BlendMode.PASS_THROUGH)
                                   or isinstance(layer, AdjustmentLayer)))


def _native_reasons(layer, document) -> list[str]:
    """Why psd-tools may differ from Photoshop for one rendered sprite.

    Stored layer pixels already come from Photoshop; only effects, adjustments, blending and
    fills redrawn from vector data are computed by psd-tools. Empty means no Photoshop pass is needed.
    """
    reasons = set()
    stack = list(layer) if layer is document else [layer, *([] if layer.is_group() else layer.clip_layers)]
    while stack:
        item = stack.pop()
        if item is not layer and not item.visible:
            continue
        if isinstance(item, AdjustmentLayer):
            reasons.add("adjustment")
        if _effectful(item):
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


def export_psd(source: str | Path, output: str | Path, config: dict | None = None,
               progress: Callable[[str], None] | None = None) -> dict:
    """Export an engine-neutral package. All geometry is canvas-space, top-left, pixels.

    Render into a temporary directory before publishing; the manifest is written last.
    Existing sprite paths are retained, including any adjacent Unity .meta files.
    """
    notify = progress or (lambda message: None)
    source, output = Path(source).resolve(), Path(output).resolve()
    if not source.is_file() or source.suffix.lower() not in (".psd", ".psb"):
        raise ExportError("请选择存在的分层 PSD 或 PSB 文件。")
    if source.is_relative_to(output):
        raise ExportError("源文件不能放在导出目录里面。")
    if source.stat().st_size > 4 * 1024 * 1024 * 1024:
        raise ExportError("源文件超过 4 GB，请按页面拆分。")
    config = config or {}
    unknown = set(config) - {"schemaVersion", "nodes", "smartDepth"}
    if unknown or config.get("schemaVersion", 1) != 1 or not isinstance(config.get("nodes", {}), dict):
        raise ExportError(f"配置格式不正确或包含未知字段：{sorted(unknown)}")
    smart_depth = config.get("smartDepth", 0)
    if type(smart_depth) is not int or not 0 <= smart_depth <= 4:
        raise ExportError("smartDepth 必须是 0–4 的整数；0 表示保留智能对象整图。")
    state_path = output / ".auto-ui-state.json"
    if output.exists() and any(output.iterdir()) and not state_path.is_file():
        raise ExportError("目标目录已有其他文件。请选择空目录，或已有 Auto UI 导出包目录。")
    state = read_json(state_path) if state_path.exists() else {}
    if state and os.path.normcase(state.get("sourcePath", "")) != os.path.normcase(str(source)):
        raise ExportError("该导出目录属于另一份源文件，请为每个 PSD 使用独立目录。")
    source_stat = source.stat()
    notify("读取 PSD 图层…")
    with source.open("rb") as handle:
        header = handle.read(26)
    if len(header) != 26 or header[:4] != b"8BPS":
        raise ExportError("不是有效的 Photoshop 文档。")
    width, height = int.from_bytes(header[18:22], "big"), int.from_bytes(header[14:18], "big")
    if not width or not height or width * height > 32_000_000:
        raise ExportError("画布超过首版 3200 万像素限制，请按页面拆分。")
    psd = PSDImage.open(source)
    if psd.depth != 8 or psd.color_mode.name != "RGB":
        raise ExportError("首版要求 RGB、8 bit 文档；请在 Photoshop 转换后另存副本。")
    document_id = state.get("documentId") or uuid.uuid4().hex
    viewport = (0, 0, psd.width, psd.height)
    issues: list[dict] = []
    nodes: list[dict] = []
    raw_layers: list[dict] = []

    def issue(code, message, node_id="", severity="warning"):
        issues.append({"code": code, "nodeId": node_id, "severity": severity, "message": message})

    overrides = config.get("nodes", {})
    tree = SourceTree(psd, smart_depth, overrides, issue, notify)
    known_ids = {item.id for item in tree.raw} | {"document"}
    for item in tree.raw:
        layer = item.layer
        if layer.clipping and item.id in overrides:
            raise ExportError(f"剪贴层 {item.id} 随基底素材导出，不能独立配置；请修改基底或导出分组。")
        raw_layers.append({"id": item.id, "sourceLayerId": int(layer.layer_id), "sourceName": layer.name,
                           "sourcePath": item.names, "sourceLayerPath": item.source_layer_path,
                           "kind": layer.kind, "visible": bool(layer.visible), "opacity": int(layer.opacity) / 255,
                           "blendMode": layer.blend_mode.name, "clipping": bool(layer.clipping),
                           "bounds": _geometry(item.context.map_box(layer.bbox)), "text": _text(layer),
                           "smartExpanded": item.expanded, "smartFallbackReason": item.smart_reason})
        if isinstance(layer, AdjustmentLayer):
            issue("ADJUSTMENT_LAYER", "第三方合成不完整支持调整图层；需要检查效果或使用 Photoshop 原生导出。", item.id)
        if _effectful(layer):
            issue("LAYER_EFFECTS", "含图层效果，需要检查参考图与重组图。", item.id)
        if layer.kind == "artboard":
            issue("ARTBOARD", "含画板，当前按整个文档画布导出。", item.id)
    if set(overrides) - known_ids:
        raise ExportError(f"配置引用不存在的图层：{sorted(set(overrides) - known_ids)}")
    for node_id, value in overrides.items():
        if not isinstance(value, dict) or set(value) - {"kind", "merge", "ignore", "name", "text", "border", "anchor", "expand", "effectsOn"}:
            raise ExportError(f"节点配置包含未知字段：{node_id}")
        if value.get("kind", "image") not in ("image", "group", "button", "text"):
            raise ExportError(f"不支持的控件类型：{node_id}")
        if "effectsOn" in value and (value.get("merge") is not False or not isinstance(value["effectsOn"], list)
                                     or any(not isinstance(item, str) or item not in known_ids for item in value["effectsOn"])):
            raise ExportError(f"{node_id}.effectsOn 只能与 merge=false 一起使用，并列出该分组内的节点 ID。")
        for flag in ("merge", "ignore", "expand"):
            if flag in value and not isinstance(value[flag], bool):
                raise ExportError(f"{node_id}.{flag} 必须是布尔值。")
        if "border" in value and (not isinstance(value["border"], list) or len(value["border"]) != 4 or any(not isinstance(v, (int, float)) or v < 0 for v in value["border"])):
            raise ExportError(f"{node_id}.border 必须是四个非负数（左、上、右、下）。")
        if value.get("anchor", "topLeft") not in ("topLeft", "topRight", "bottomLeft", "bottomRight", "center", "stretch"):
            raise ExportError(f"不支持的锚点：{node_id}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".auto-ui-", dir=output.parent) as temp:
        staging = Path(temp)
        (staging / "sprites").mkdir()
        assembled = Image.new("RGBA", psd.size, (0, 0, 0, 0))
        resources = ResourceStore(staging)
        render_cache = {}
        applied_settings = set()

        # styles: (group layer ID, keeps style) for each split ancestor group whose own style Photoshop applies.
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
                needed = not item.expanded and any(_needs_backdrop(child.layer) for child in item.children if child.layer.visible)
                carries = False
                if not is_document and not item.expanded:
                    carries = (layer.opacity != 255 or layer.has_mask() or layer.has_vector_mask() or _effectful(layer)
                               or layer.has_clip_layers())
                if settings.get("merge") is False and (needed or carries):
                    # Explicitly split: Photoshop applies the group's own style to each isolated child, computed from
                    # that child alone. effectsOn limits it to the children that carry the group's outline.
                    issue("MERGE_DISABLED", "已按配置拆开分组；分组自身的效果、透明度和蒙版只在 Photoshop 渲染中作用到子层，剪贴层和跨层混合不会保留。", node_id)
                    if carries:
                        styles = styles + ((int(layer.layer_id), None if "effectsOn" not in settings else frozenset(settings["effectsOn"])),)
                else:
                    merge = needed or carries
                if merge:
                    issue("AUTO_MERGED", "为保留蒙版、透明度或混合依赖，整个分组合并为一张图；原始子层信息另存。可在切图配置中设 merge=false 拆开。", node_id, "info")
            if group and not merge:
                if not is_document:
                    if settings.get("kind", "group") not in ("group", "button"):
                        raise ExportError(f"分组 {node_id} 需要 kind=group/button，或指定 merge=true。")
                    node = base_node(item, parent_id, settings, "group")
                    nodes.append(node)
                    parent_id = node_id
                for child in item.children:
                    # A child listed in effectsOn keeps the style for its whole subtree.
                    inherited = tuple((group, None if keep is None or child.id in keep else keep) for group, keep in styles)
                    emit(child, parent_id, visible, styles=inherited)
                return
            notify(f"渲染 {len(nodes) + 1}: {'文档合并' if is_document else layer.name}")
            cache_key = (id(item.context.document), id(layer))
            if cache_key not in render_cache:
                document = item.context.document
                rendered = layer.composite(viewport=(0, 0, document.width, document.height), apply_icc=True)
                if rendered is not None:
                    rendered = rendered.convert("RGBA")
                    box = rendered.getchannel("A").getbbox()
                    render_cache[cache_key] = (rendered.crop(box), box) if box else (None, None)
                else:
                    render_cache[cache_key] = (None, None)
            rendered, local_box = render_cache[cache_key]
            if rendered is None:
                issue("EMPTY_RENDER", "此图层没有可导出的像素。", node_id)
                return
            cropped, box = map_render(rendered, item.context, local_box)
            if cropped is None:
                return
            resource = resources.add(cropped, node_id)
            node = base_node(item, parent_id, settings, "image")
            node["asset"] = resource["file"]
            node["assetId"] = resource["id"]
            node["rect"] = _rect(box)
            node["trimOffset"] = {"x": box[0] - node["layoutRect"]["x"], "y": box[1] - node["layoutRect"]["y"]}
            node["merged"] = bool(group)
            hidden = [group for group, keep in styles if keep is not None]
            node["nativeReasons"] = sorted(set(_native_reasons(layer, psd)) | ({"groupEffects"} if len(hidden) < len(styles) else set()))
            if hidden:
                node["hideEffectsOf"] = hidden
            nodes.append(node)
            assembled.alpha_composite(cropped, (box[0], box[1]))
            if node["kind"] == "text":
                if not node.get("text"):
                    raise ExportError(f"文字节点 {node_id} 没有文字信息，请在配置 text 中指定。")
                issue("EDITABLE_TEXT", "已指定动态文字；引擎字体映射、换行和基线需要人工验收。", node_id)
            border = node["border"]
            if border[0] + border[2] > cropped.width or border[1] + border[3] > cropped.height:
                raise ExportError(f"{node_id} 的九宫格边距超过切图尺寸。")

        def base_node(item, parent_id, settings, default_kind):
            layer, node_id = item.layer, item.id
            document = layer is psd
            box = viewport if document else item.context.map_box(layer.bbox)
            text = None if document else _text(layer)
            if text:
                text["fontSize"] *= item.context.transform[1]
            if "text" in settings:
                if not isinstance(settings["text"], dict):
                    raise ExportError(f"{node_id}.text 必须是对象。")
                text = {**(text or {"content": "", "font": "", "fontSize": 24, "alignment": "left",
                                   "color": {"r": 1, "g": 1, "b": 1, "a": 1}}), **settings["text"]}
            return {"id": node_id, "parentId": parent_id, "name": str(settings.get("name", node_id)),
                    "sourceName": source.stem if document else layer.name,
                    "sourcePath": [] if document else item.names,
                    "sourceLayerPath": [] if document else item.source_layer_path,
                    "sourceClipLayerIds": [] if document else [int(clip.layer_id) for clip in layer.clip_layers if clip.visible],
                    "sourceTransform": list(item.context.transform),
                    "sourceClip": list(item.context.clip),
                    "sourceCanvas": [item.context.document.width, item.context.document.height],
                    "sourceLayerId": -1 if document else int(layer.layer_id),
                    "kind": settings.get("kind", default_kind), "visible": True,
                    "rect": _geometry(box), "layoutRect": _geometry(box), "asset": "", "assetId": "", "opacity": 1.0,
                    "anchor": settings.get("anchor", "topLeft"), "border": settings.get("border", [0, 0, 0, 0]),
                    "text": text, "merged": False, "smartExpanded": item.expanded}

        emit(SourceNode(psd, tree.root_context, "document", [], tree.children), "")
        unapplied = set(overrides) - applied_settings
        if unapplied:
            raise ExportError(f"以下配置节点位于已合并或隐藏的分组中，不能独立控制；请调整导出边界：{sorted(unapplied)}")
        if not any(node["asset"] for node in nodes):
            raise ExportError("没有可见的有效切图，请检查图层可见性和配置。")
        assembled.save(staging / "reconstructed.png")
        comparison = None
        notify("比较 PSD 缓存参考图与切图重组结果…")
        reference = psd.topil(apply_icc=True)
        if reference is None:
            issue("NO_REFERENCE", "PSD 没有缓存合成图；请启用最大兼容性另存后再检查。")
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
                    issue("VISUAL_DIFFERENCE", f"重组图与 PSD 缓存有 {fraction:.2%} 像素超过容差，请检查报告。")
            else:
                issue("REFERENCE_SIZE", "缓存参考图尺寸与画布不一致。")
        layout = {"schemaVersion": 1, "generator": f"auto-ui/{__version__}", "documentId": document_id,
                  "name": source.stem, "width": psd.width, "height": psd.height, "renderBackend": "psd-tools",
                  "origin": "topLeft", "units": "px", "colorSpace": "sRGB", "drawOrder": "backToFront",
                  "sourceSha256": file_sha256(source), "nodes": nodes, "assets": resources.records(),
                  "reviewRequired": any(item["severity"] == "warning" for item in issues), "issues": issues}
        if (source.stat().st_size, source.stat().st_mtime_ns) != (source_stat.st_size, source_stat.st_mtime_ns):
            raise ExportError("导出期间 PSD 已被修改，请保存后重新导出。")
        report = {"reviewRequired": layout["reviewRequired"], "nodeCount": len(nodes),
                  "spriteCount": len(resources.assets), "imageNodeCount": sum(bool(n["asset"]) for n in nodes),
                  "reusedImageCount": sum(bool(n["asset"]) for n in nodes) - len(resources.assets),
                  "expandedSmartObjectCount": sum(bool(node.get("smartExpanded")) for node in nodes),
                  "comparison": comparison, "issues": issues}
        write_json(staging / "layout.json", layout)
        write_json(staging / "source-layers.json", {"layers": raw_layers})
        write_json(staging / "report.json", report)
        write_json(staging / ".auto-ui-state.json", {"documentId": document_id, "sourcePath": str(source)})
        (staging / "report.html").write_text(_report_html(layout, report, reference is not None), encoding="utf-8")
        files = [path for path in staging.rglob("*") if path.is_file()]
        files.sort(key=lambda path: path.name == "layout.json")
        output.mkdir(parents=True, exist_ok=True)
        for path in files:
            destination = safe_file(output, path.relative_to(staging).as_posix())
            destination.parent.mkdir(parents=True, exist_ok=True)
            os.replace(path, destination)
        notify(f"完成：{report['spriteCount']} 张切图；{'需要检查效果报告' if layout['reviewRequired'] else '自动检查通过'}")
        return {"output": str(output), **report}


def write_json(path: Path, data: dict):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def file_sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _report_html(layout, report, has_reference):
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
