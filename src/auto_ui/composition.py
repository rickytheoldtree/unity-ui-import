"""Prepare an engine import package without opening or re-rendering the PSD."""
from __future__ import annotations

import copy
import json
import math
import os
import re
import shutil
import tempfile
import uuid
from pathlib import Path

from PIL import Image

from . import __version__
from .package_io import ExportError, file_sha256, read_json, report_html, safe_file, write_json
from .resources import ResourceStore


def open_package(path: str | Path) -> dict:
    path = Path(path).resolve()
    manifest = path / "layout.json" if path.is_dir() else path
    if manifest.name != "layout.json" or not manifest.is_file():
        raise ExportError("请选择包含 layout.json 的导出目录，或 layout.json 文件。")
    layout = read_json(manifest)
    if (layout.get("schemaVersion") != 1 or not isinstance(layout.get("nodes"), list)
            or not layout.get("documentId") or not layout["nodes"]):
        raise ExportError("不是受支持的 Auto UI 导出包。")
    width, height = layout.get("width"), layout.get("height")
    if (type(width) is not int or type(height) is not int or width <= 0 or height <= 0
            or width * height > 32_000_000):
        raise ExportError("布局画布尺寸无效。")
    seen = set()
    for node in layout["nodes"]:
        identifier, parent = node.get("id"), node.get("parentId")
        if not isinstance(identifier, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", identifier) or identifier in seen or (parent and parent not in seen):
            raise ExportError("布局节点重复，或父节点顺序不正确。")
        seen.add(identifier)
        rect = node.get("rect", {})
        if any(not isinstance(rect.get(key), (int, float)) or not math.isfinite(rect[key]) for key in ("x", "y", "width", "height")) or rect["width"] < 0 or rect["height"] < 0:
            raise ExportError("布局节点矩形无效：" + identifier)
        if node.get("asset"):
            asset = safe_file(manifest.parent, node["asset"])
            if not asset.is_file():
                raise ExportError("缺少切图：" + node["asset"])
    report_path = manifest.parent / "report.json"
    report = read_json(report_path) if report_path.is_file() else {}
    state_path = manifest.parent / ".auto-ui-state.json"
    state = read_json(state_path) if state_path.is_file() else {}
    return {"manifest": manifest, "directory": manifest.parent, "layout": layout, "report": report, "state": state}


def recipe_template(package: str | Path) -> dict:
    data = open_package(package)["layout"]
    return {"schemaVersion": 1, "id": "ui", "name": data["name"], "sourceDocumentId": data["documentId"],
            "excludeSubtrees": [], "retainSubtrees": [], "nodes": {}}


def compose_package(package: str | Path, output: str | Path, recipe: dict | None = None, progress=None) -> dict:
    notify = progress or (lambda message: None)
    original = open_package(package)
    source_root = original["directory"]
    layout = copy.deepcopy(original["layout"])
    output = Path(output).resolve()
    if output == source_root or output.is_relative_to(source_root) or source_root.is_relative_to(output):
        raise ExportError("组装包需要独立目录，不能覆盖原始导出包或使用它的父子目录。")
    recipe = recipe if recipe is not None else recipe_template(package)
    allowed = {"schemaVersion", "id", "name", "sourceDocumentId", "excludeSubtrees", "retainSubtrees", "nodes"}
    if not isinstance(recipe, dict) or set(recipe) - allowed or recipe.get("schemaVersion", 1) != 1:
        raise ExportError("组装配置包含未知字段或不支持的版本。")
    recipe_id = recipe.get("id", "ui")
    if not isinstance(recipe_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", recipe_id):
        raise ExportError("组装配置 id 需为 1–64 位英文、数字、下划线或短横线。")
    if recipe.get("sourceDocumentId", layout["documentId"]) != layout["documentId"]:
        raise ExportError("组装配置属于另一份源文档，请使用该导出包的配置模板。")
    overrides = recipe.get("nodes", {})
    if not isinstance(overrides, dict):
        raise ExportError("组装配置 nodes 必须是对象。")
    for key in ("excludeSubtrees", "retainSubtrees"):
        if not isinstance(recipe.get(key, []), list) or any(not isinstance(value, str) for value in recipe.get(key, [])):
            raise ExportError(key + " 必须是节点 ID 数组。")
    excluded, retained = set(recipe.get("excludeSubtrees", [])), set(recipe.get("retainSubtrees", []))
    nodes_by_id = {node["id"]: node for node in layout["nodes"]}
    unknown = (excluded | retained | set(overrides)) - nodes_by_id.keys()
    if unknown:
        raise ExportError("配置引用不存在的节点：" + ", ".join(sorted(unknown)))
    if excluded & retained:
        raise ExportError("同一个节点不能同时排除和保留。")
    ancestry = {}
    for node in layout["nodes"]:
        ancestry[node["id"]] = {node["id"]} | ancestry.get(node.get("parentId"), set())
    keep = {node["id"] for node in layout["nodes"] if not (ancestry[node["id"]] & excluded) or ancestry[node["id"]] & retained}
    if not keep:
        raise ExportError("配置排除了所有节点。")
    if set(overrides) - keep:
        raise ExportError("配置要修改的节点已被排除：" + ", ".join(sorted(set(overrides) - keep)))
    nodes = [node for node in layout["nodes"] if node["id"] in keep]
    for node in nodes:
        parent = node.get("parentId", "")
        while parent and parent not in keep:
            parent = nodes_by_id[parent].get("parentId", "")
        node["parentId"] = parent
        settings = overrides.get(node["id"], {})
        if not isinstance(settings, dict) or set(settings) - {"name", "kind", "fit", "visible", "role", "raycastTarget", "reuse", "replace", "border"}:
            raise ExportError("节点组装配置包含未知字段：" + node["id"])
        for flag in ("fit", "visible", "raycastTarget"):
            if flag in settings and type(settings[flag]) is not bool:
                raise ExportError(node["id"] + "." + flag + " 必须是布尔值。")
        for key in ("reuse", "replace"):
            path = settings.get(key)
            if key not in settings or (key == "reuse" and path is False and node.get("asset")):
                continue
            if (not isinstance(path, str) or not path.startswith("Assets/") or not path.endswith(".png")
                    or not node.get("asset") or ".." in path.split("/")):
                raise ExportError(f"{node['id']}.{key} 必须是项目内的 PNG 路径（Assets/…png）{'或 false' if key == 'reuse' else ''}，且只用于图片节点。")
        if isinstance(settings.get("reuse"), str) and "replace" in settings:
            raise ExportError(node["id"] + " 不能同时设置 reuse 和 replace：前者改用已有素材，后者用新图覆盖已有素材。")
        if "border" in settings:
            border = settings["border"]
            if (not node.get("asset") or not isinstance(border, list) or len(border) != 4
                    or any(type(value) not in (int, float) or not math.isfinite(value) or value < 0 for value in border)
                    or border[0] + border[2] > node["rect"]["width"] or border[1] + border[3] > node["rect"]["height"]):
                raise ExportError(node["id"] + ".border 必须是四个非负数（左、上、右、下），不超过切图尺寸，且只用于图片节点。")
        if settings.get("kind", node["kind"]) not in ("image", "group", "button", "text"):
            raise ExportError("未知节点类型：" + node["id"])
        for key in ("name", "kind", "visible", "role", "raycastTarget", "reuse", "replace", "border"):
            if key in settings:
                node[key] = settings[key]
        name = node.get("name", node["id"])
        if not isinstance(name, str) or not name.strip() or any(char in name for char in ("/", "\\", "\n", "\r", "\x00")):
            raise ExportError("节点名称无效：" + node["id"])
    names = [node.get("name", node["id"]) for node in nodes]
    if len(names) != len(set(names)):
        raise ExportError("组装节点名称不能重复，请为组件使用唯一名称。")
    visible = {}
    for node in nodes:
        visible[node["id"]] = node.get("visible", True) and visible.get(node.get("parentId"), True)
    for identifier, settings in overrides.items():
        if not settings.get("fit"):
            continue
        target = nodes_by_id[identifier]
        if target.get("asset"):
            raise ExportError("自动收紧边界请选分组或无图片的按钮容器：" + identifier)
        descendants = [node["rect"] for node in nodes
                       if identifier in ancestry[node["id"]] and node.get("asset") and visible[node["id"]]]
        if not descendants:
            raise ExportError("没有可用于计算边界的可见图片：" + identifier)
        left, top = min(rect["x"] for rect in descendants), min(rect["y"] for rect in descendants)
        right = max(rect["x"] + rect["width"] for rect in descendants)
        bottom = max(rect["y"] + rect["height"] for rect in descendants)
        target["sourceLayoutRect"] = target.get("layoutRect", target["rect"])
        target["rect"] = target["layoutRect"] = {"x": left, "y": top, "width": right-left, "height": bottom-top}
    marker_path = output / ".auto-ui-compose.json"
    marker = read_json(marker_path) if marker_path.is_file() else {}
    if output.exists() and any(output.iterdir()) and not marker:
        raise ExportError("组装输出目录已有其他文件，请选择空目录。")
    if marker and (marker.get("sourceDocumentId") != layout["documentId"] or marker.get("recipeId") != recipe_id):
        raise ExportError("该组装目录属于另一份文档或配置。")
    source_id = layout["documentId"]
    layout["documentId"] = uuid.uuid5(uuid.NAMESPACE_URL, "auto-ui-compose:" + source_id + ":" + recipe_id).hex
    layout["name"] = recipe.get("name", layout["name"])
    layout["generator"] = "auto-ui/" + __version__
    layout["nodes"] = nodes
    layout["composition"] = {"sourceDocumentId": source_id, "recipeId": recipe_id,
                              "removedNodeCount": len(nodes_by_id)-len(nodes), "excludedSubtrees": sorted(excluded),
                              "retainedSubtrees": sorted(retained)}
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".auto-ui-compose-", dir=output.parent) as temp:
        staging = Path(temp)
        resources = ResourceStore(staging)
        reconstructed = Image.new("RGBA", (layout["width"], layout["height"]))
        for node in nodes:
            if not node.get("asset"):
                continue
            notify("整理素材：" + node.get("name", node["id"]))
            with Image.open(safe_file(source_root, node["asset"])) as image:
                image = image.convert("RGBA")
                rect = node["rect"]
                if image.size != (rect["width"], rect["height"]):
                    raise ExportError("切图尺寸与节点矩形不符：" + node["id"])
                asset = resources.add(image, node["id"])
                node["asset"], node["assetId"] = asset["file"], asset["id"]
                if visible[node["id"]]:
                    reconstructed.alpha_composite(image, (int(rect["x"]), int(rect["y"])))
        if not resources.assets:
            raise ExportError("组装包没有图片资源。")
        layout["assets"] = resources.records()
        layout["issues"] = [issue for issue in layout.get("issues", []) if not issue.get("nodeId") or issue["nodeId"] in keep]
        layout["reviewRequired"] = bool(original["layout"].get("reviewRequired"))
        report = {"nodeCount": len(nodes), "imageNodeCount": sum(bool(node.get("asset")) for node in nodes),
                  "buttonCount": sum(node["kind"] == "button" for node in nodes),
                  "spriteCount": len(resources.assets), "reviewRequired": layout["reviewRequired"],
                  "reusedImageCount": sum(bool(node.get("asset")) for node in nodes)-len(resources.assets),
                  "comparison": None, "sourceComparison": original["report"].get("comparison") or original["report"].get("sourceComparison"),
                  "issues": layout["issues"], "composition": layout["composition"]}
        reconstructed.save(staging / "reconstructed.png")
        backdrop = Image.new("RGBA", reconstructed.size, (40, 47, 60, 255))
        backdrop.alpha_composite(reconstructed)
        backdrop.convert("RGB").save(staging / "preview.png")
        for filename in ("reference.png", "source-layers.json"):
            if (source_root / filename).is_file():
                shutil.copyfile(source_root / filename, staging / filename)
        write_json(staging / "layout.json", layout)
        write_json(staging / "report.json", report)
        write_json(staging / "ui.recipe.json", recipe)
        write_json(staging / ".auto-ui-compose.json", {"sourceDocumentId": source_id, "recipeId": recipe_id,
                                                       "sourceManifest": str(original["manifest"]),
                                                       "sourceManifestSha256": file_sha256(original["manifest"])})
        (staging / "report.html").write_text(report_html(layout, report, (staging / "reference.png").is_file()), encoding="utf-8")
        files = [path for path in staging.rglob("*") if path.is_file()]
        files.sort(key=lambda path: path.name == "layout.json")
        output.mkdir(parents=True, exist_ok=True)
        for path in files:
            destination = safe_file(output, path.relative_to(staging).as_posix())
            destination.parent.mkdir(parents=True, exist_ok=True)
            os.replace(path, destination)
    notify("组装包已生成，无需重新读取 PSD。")
    return {"output": str(output), **report}
