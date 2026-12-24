"""Plan how an export package lands in one Unity project, following that project's profile.

Planning needs no Unity: it reads the project's PNG files and .meta GUIDs directly. Unity applies
the plan only after re-checking every input it was based on, so a stale plan is never executed.
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import uuid
from pathlib import Path, PurePosixPath

from PIL import Image

from . import __version__
from .matching import (MAX_ENLARGE, box_size, comparison_sheet, find_matches, fit_rect, same_proportions,
                       signature)
from .package_io import ExportError, file_sha256, read_json, safe_file, write_json
from .resources import pixel_digest

PROFILE_KEYS = {"schemaVersion", "name", "canvas", "library", "placement", "naming", "textureImport",
                "prefab", "manifest", "postImport", "validators", "integration"}
# Photoshop's default layer names say nothing about the asset.
DEFAULT_NAME = re.compile(r"(图层|layer|组|group|矩形|rectangle|圆角矩形|rounded rectangle|椭圆|ellipse|形状|shape|"
                          r"多边形|polygon|直线|line|路径|path)?\s*\d*", re.IGNORECASE)
COPY_SUFFIX = re.compile(r"(\s*(拷贝|副本|copy)(\s*\d+)?|\s*\(\d+\))+$", re.IGNORECASE)
INVALID_FILE_CHARS = re.compile(r"[\\/:*?\"<>|\s]+")
# Raised when index entries gain fields, so older caches are rebuilt.
INDEX_VERSION = 2
# Text assets that can hold a reference to a sprite. Sprite atlases list folders and textures, not uses.
REFERENCE_SUFFIXES = {".prefab", ".unity", ".asset", ".mat", ".controller", ".overrideController", ".anim", ".playable"}


def load_profile(project: Path, profile_path: Path) -> dict:
    profile = read_json(profile_path)
    unknown = set(profile) - PROFILE_KEYS
    if unknown or profile.get("schemaVersion") != 1:
        raise ExportError(f"项目档案格式不正确或包含未知字段：{sorted(unknown)}")
    for key in ("library", "placement", "prefab", "manifest"):
        if key not in profile:
            raise ExportError(f"项目档案缺少 {key}。")
    if not profile_path.resolve().is_relative_to(project):
        raise ExportError("项目档案必须放在 Unity 项目内，随项目一起维护。")
    return profile


def _expand(pattern: str, values: dict) -> str:
    path = pattern.format(**values)
    pure = PurePosixPath(path)
    if not path.startswith("Assets/") or "\\" in path or any(part in ("..", ".") for part in pure.parts):
        raise ExportError(f"档案路径必须位于 Assets 内且使用正斜杠：{path}")
    return path


def _inside(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder.rstrip("/") + "/")


def _read_meta(path: Path) -> dict | None:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    guid = re.search(r"^guid: ([0-9a-f]{32})", text, re.MULTILINE)
    if not guid:
        return None
    texture_type = re.search(r"^\s*textureType: (\d+)", text, re.MULTILINE)
    sprite_mode = re.search(r"^\s*spriteMode: (\d+)", text, re.MULTILINE)
    border = re.search(r"spriteBorder: \{x: ([-\d.e]+), y: ([-\d.e]+), z: ([-\d.e]+), w: ([-\d.e]+)\}", text)
    # Unity stores the border as x=left, y=bottom, z=right, w=top; the layout uses left/top/right/bottom.
    left, bottom, right, top = (float(value) for value in border.groups()) if border else (0, 0, 0, 0)
    return {"guid": guid.group(1),
            "sprite": bool(texture_type and texture_type.group(1) == "8" and sprite_mode and sprite_mode.group(1) == "1"),
            "border": [left, top, right, bottom]}


def index_library(project: Path, folders: list[str], cache_file: Path | None = None) -> dict[str, dict]:
    """Pixel identity of every PNG under the given project folders, cached by size and timestamps."""
    cache = {}
    if cache_file and cache_file.is_file():
        try:
            cache = json.loads(cache_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cache = {}
    index = {}
    for folder in sorted(set(folders)):
        root = project / folder
        if not root.is_dir():
            continue
        for path in root.rglob("*.png"):
            meta_path = path.with_name(path.name + ".meta")
            if not meta_path.is_file():
                continue
            relative = path.relative_to(project).as_posix()
            if relative in index:
                continue
            stat, meta_stat = path.stat(), meta_path.stat()
            stamp = [INDEX_VERSION, stat.st_size, stat.st_mtime_ns, meta_stat.st_mtime_ns]
            entry = cache.get(relative)
            if not entry or entry.get("stamp") != stamp:
                meta = _read_meta(meta_path)
                if meta is None:
                    continue
                try:
                    with Image.open(path) as image:
                        digest, _ = pixel_digest(image)
                        entry = {"stamp": stamp, "size": list(image.size), "contentSha256": digest,
                                 "fileSha256": file_sha256(path), **(signature(image) or {}), **meta}
                except OSError:
                    continue
            index[relative] = entry
    if cache_file:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
    return index


def find_references(project: Path, guids: set[str]) -> dict[str, list[str]]:
    """Project files that mention each GUID."""
    found: dict[str, list[str]] = {guid: [] for guid in guids}
    for path in sorted((project / "Assets").rglob("*")):
        if path.suffix not in REFERENCE_SUFFIXES or not path.is_file():
            continue
        data = path.read_bytes()
        for guid in guids:
            if guid.encode("ascii") in data:
                found[guid].append(path.relative_to(project).as_posix())
    return found


def _default_cache(project: Path) -> Path:
    root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".cache") / "AutoUI" / "index"
    return root / (hashlib.sha1(str(project).lower().encode("utf-8")).hexdigest() + ".json")


def meaningless_name(name: str) -> bool:
    stripped = COPY_SUFFIX.sub("", name.strip())
    return DEFAULT_NAME.fullmatch(stripped) is not None


def _file_name(name: str) -> str:
    return INVALID_FILE_CHARS.sub("_", COPY_SUFFIX.sub("", name.strip())).strip("._")[:60]


def make_plan(package: str | Path, project: str | Path, profile_path: str | Path, module: str,
              page: str | None = None, cache_file: Path | None = None, prefab: bool = True,
              prune: bool = False, adopt: bool = False) -> dict:
    """prefab=False imports sprites only, e.g. to reskin an existing panel; prune deletes files this page
    imported before and no longer uses (only registered files, and only if unchanged since they were written).
    adopt takes over a manifest written for another package of the same page, e.g. a revised PSD."""
    package, project = Path(package).resolve(), Path(project).resolve()
    profile_path = Path(profile_path).resolve()
    if not (project / "Assets").is_dir() or not (project / "ProjectSettings").is_dir():
        raise ExportError("请选择 Unity 项目根目录（包含 Assets 与 ProjectSettings）。")
    if not re.fullmatch(r"[A-Za-z0-9_]{1,60}", module):
        raise ExportError("模块名只能包含字母、数字和下划线。")
    profile = load_profile(project, profile_path)
    layout_path = package / "layout.json"
    layout = read_json(layout_path)
    page = page or layout["name"]
    if not re.fullmatch(r"[A-Za-z0-9_]{1,60}", page):
        raise ExportError("页面名只能包含字母、数字和下划线，例如 UICheckIn。")
    values = {"module": module, "page": page}
    library, placement = profile["library"], profile["placement"]
    reuse_scopes = [_expand(folder, values) for folder in library.get("reuse", [])]
    report_scopes = [_expand(folder, values) for folder in library.get("report", [])]
    atlas_folder = _expand(placement["atlas"], values)
    single_folder = _expand(placement["single"], values)
    collected = [_expand(folder, values) for folder in placement.get("collectedFolders", [])]
    single_area = int(placement.get("singleMinArea", 512 * 1024))
    prefab_path = _expand(profile["prefab"], values)
    manifest_path = _expand(profile["manifest"], values)
    issues: list[dict] = []

    def issue(severity, code, message, node_ids=(), path=""):
        issues.append({"severity": severity, "code": code, "message": message, "nodeIds": list(node_ids), "path": path})

    canvas = profile.get("canvas")
    if canvas and list(canvas) != [layout["width"], layout["height"]]:
        issue("warning", "CANVAS_MISMATCH", f"导出画布 {layout['width']}×{layout['height']} 与项目设计分辨率 {canvas[0]}×{canvas[1]} 不同。")
    if layout.get("reviewRequired"):
        issue("warning", "REVIEW_REQUIRED", "导出包仍有待检查的效果差异，请先查看 report.html。")

    manifest_file = project / manifest_path
    manifest = read_json(manifest_file) if manifest_file.is_file() else {"assets": []}
    owned = {entry["path"]: entry for entry in manifest.get("assets", [])}
    # Node IDs in an adopted manifest belong to the old package and say nothing about this one.
    adopting = manifest.get("documentId") not in (None, layout["documentId"])
    if adopting and not adopt:
        issue("error", "MANIFEST_OTHER_DOCUMENT", "该页面的登记表属于另一份导出包；请确认页面名，避免覆盖其他界面。确认是同一页面的新稿时加 --adopt-manifest 接管。", path=manifest_path)
    elif adopting:
        issue("info", "MANIFEST_ADOPTED", "接管另一份导出包的登记表：相同像素的素材保持登记，旧稿独有的素材列为 ORPHAN。", path=manifest_path)
        if prefab and manifest.get("prefab"):
            issue("error", "ADOPT_PREFAB", "旧视觉 Prefab 按旧稿节点生成，不能由新稿接管；换皮请加 --no-prefab，否则请换页面名。", path=manifest["prefab"].get("path", ""))
    if prefab and (project / prefab_path).exists() and (manifest.get("prefab") or {}).get("path") != prefab_path:
        issue("error", "PREFAB_CONFLICT", "目标位置已有未登记的 Prefab，拒绝覆盖。", path=prefab_path)

    index = index_library(project, reuse_scopes + report_scopes, cache_file or _default_cache(project))
    by_content: dict[str, list[str]] = {}
    for path, entry in index.items():
        by_content.setdefault(entry["contentSha256"], []).append(path)

    nodes = {node["id"]: node for node in layout["nodes"]}
    taken = {path.lower() for path in index} | {path.lower() for path in owned}
    used_owned = set()
    assets = []
    # Files about to receive new pixels must not be matched, reused or updated by any other image.
    replaced_by: dict[str, set[str]] = {}
    for record in layout["assets"]:
        for node_id in record["nodeIds"]:
            if nodes[node_id].get("replace"):
                replaced_by.setdefault(nodes[node_id]["replace"], set()).add(record["id"])
    planned_paths = set(replaced_by)
    match_index = {path: entry for path, entry in index.items() if path not in replaced_by}
    other_pages = {}
    if replaced_by:
        for path in project.glob(_expand(profile["manifest"], {**values, "page": "*"})):
            if path != manifest_file:
                for item in read_json(path).get("assets", []):
                    other_pages.setdefault(item["path"], []).append(path.stem)

    def free_path(folder, base):
        path, counter = f"{folder}/{base}.png", 2
        while (path.lower() in taken or path.lower() in {p.lower() for p in planned_paths}
               or (project / path).exists()):
            path, counter = f"{folder}/{base}_{counter}.png", counter + 1
        planned_paths.add(path)
        return path

    def replace_file(entry, path):
        """Write the image over an existing project file: same GUID, same import settings, every reference kept."""
        old, node_ids, wanted = index[path], entry["nodeIds"], entry["importBorder"]
        # Without a border of its own the image keeps the file's border.
        entry["importBorder"] = wanted if wanted and any(wanted) else None
        same = old["contentSha256"] == entry["contentSha256"] and entry["importBorder"] in (None, old["border"])
        entry.update(action="keep" if same else "replace", path=path, guid=old["guid"], projectFileSha256=old["fileSha256"],
                     previousSize=old["size"])
        if path not in owned or owned[path].get("replaced"):
            # Not created by this tool, so later plans must not delete or rename it.
            entry["replaced"] = True
        if path in owned:
            used_owned.add(path)
        size = [entry["width"], entry["height"]]
        if old["size"] != size:
            issue("warning", "REPLACE_SIZE", f"新图 {size[0]}×{size[1]} 与原文件 {old['size'][0]}×{old['size'][1]} 尺寸不同；引用它的节点不会自动改尺寸，需要在预制体里核对。", node_ids, path)
        left, top, right, bottom = entry["importBorder"] or old["border"]
        if left + right > size[0] or top + bottom > size[1]:
            issue("error", "REPLACE_BORDER", "原文件的九宫格超出新图尺寸；请在页面配置中为该节点写新的 border。", node_ids, path)
        for page_name in other_pages.get(path, []):
            issue("warning", "REPLACE_OTHER_PAGE", f"该文件登记在页面 {page_name} 名下，替换会同时改变那个页面。", node_ids, path)
        others = {other: item for other, item in match_index.items() if other != path}
        elsewhere = [other for other in by_content.get(entry["contentSha256"], []) if other in others and others[other]["sprite"]]
        if not elsewhere:
            with Image.open(safe_file(package, entry["source"])) as image:
                elsewhere = [match["path"] for match in find_matches(image, others, project) if match["identical"]]
        if elsewhere:
            issue("warning", "REPLACE_DUPLICATE", f"项目里已有同款 {elsewhere[0]}；直接引用它可以少一张图。", node_ids, path)

    def fit_reused(entry, source_file, candidate):
        """Place a project sprite of another size where the exported image was drawn."""
        with Image.open(source_file) as image:
            own = signature(image)
        if own is None:
            issue("error", "REUSE_INVALID", "切图没有可见内容，无法与复用素材对齐。", entry["nodeIds"], entry["path"])
            return
        size, other = box_size(own["body"]), box_size(candidate["body"])
        scale = (size[0] * size[1] / (other[0] * other[1])) ** 0.5
        even = same_proportions(size, other)
        border = candidate["border"] if any(candidate["border"]) else entry["importBorder"] or [0, 0, 0, 0]
        if border[0] + border[2] > candidate["size"][0] or border[1] + border[3] > candidate["size"][1]:
            border = [0, 0, 0, 0]
        # An evenly scaled copy looks right only when scaled whole; slicing would keep its corners at the old size.
        sliced = any(border) and not (even and not 1 / MAX_ENLARGE <= scale <= MAX_ENLARGE)
        entry["borders"] = {node_id: border if sliced else [0, 0, 0, 0] for node_id in entry["nodeIds"]}
        entry["rects"] = {node_id: fit_rect(nodes[node_id]["rect"], own, candidate, sliced) for node_id in entry["nodeIds"]}
        entry["sliced"] = sliced
        if not sliced and not even:
            issue("warning", "REUSE_STRETCHED", "复用素材的宽高比不同且没有九宫格，会被拉伸变形；请给项目素材设置九宫格或另选素材。", entry["nodeIds"], entry["path"])
        elif not sliced and scale > MAX_ENLARGE:
            issue("warning", "REUSE_ENLARGED", f"复用素材需要放大到 {scale:.2f} 倍，可能发虚。", entry["nodeIds"], entry["path"])

    def report_near(near, node_ids, declined):
        allowed = [match for match in near if match["identical"]
                   and any(_inside(match["path"], scope) for scope in reuse_scopes)]
        best = (allowed or near)[0]
        detail = f"相似度 {best['similarity']:.1%}，新图是它的 {best['scale']:g} 倍大小；对比图见与计划同名的 .compare.png。"
        if declined:
            issue("info", "NEAR_MATCH", "页面配置已决定新建，不复用相近素材。" + detail, node_ids, best["path"])
        elif allowed:
            issue("error", "REUSE_DECISION", "项目里已有同款素材，请在页面配置中决定：reuse 写它的路径表示复用，写 false 表示仍然新建。" + detail, node_ids, best["path"])
        elif best["identical"]:
            issue("warning", "CROSS_SCOPE_DUPLICATE", "其他模块已有同款素材；跨模块共用的素材建议移到 Shared 后复用。" + detail, node_ids, best["path"])
        else:
            issue("info", "NEAR_MATCH", "项目中有相近的素材，看过对比图后可在页面配置中改为复用。" + detail, node_ids, best["path"])

    for record in layout["assets"]:
        node_ids = record["nodeIds"]
        source = record["file"]
        source_file = safe_file(package, source)
        names = []
        for node_id in node_ids:
            node = nodes[node_id]
            semantic = node["name"] if node["name"] != node_id else node.get("sourceName", "")
            names.append(semantic)
        borders = {node_id: nodes[node_id].get("border", [0, 0, 0, 0]) for node_id in node_ids}
        distinct = {tuple(border) for border in borders.values()}
        import_border = list(distinct.pop()) if len(distinct) == 1 else None
        if import_border is None:
            issue("warning", "BORDER_CONFLICT", "同一张图在不同节点使用不同九宫格，" + ("将生成不进图集的 Sprite 变体。" if prefab else "只导入素材时不会设置九宫格。"), node_ids)
        semantic = next((name for name in names if name and not meaningless_name(name)), "")
        entry = {"resourceId": record["id"], "source": source, "sourceSha256": file_sha256(source_file),
                 "contentSha256": record["contentSha256"], "width": record["width"], "height": record["height"],
                 "nodeIds": node_ids, "names": names, "borders": borders, "importBorder": import_border}
        matches = [path for path in by_content.get(record["contentSha256"], []) if path not in replaced_by]
        sprites = [path for path in matches if index[path]["sprite"]]
        own = next((path for path in sprites if path in owned), None)
        chosen = {nodes[node_id].get("reuse") for node_id in node_ids} - {None, False}
        targets = {nodes[node_id].get("replace") for node_id in node_ids} - {None}
        if targets:
            target = sorted(targets)[0]
            if len(targets) > 1 or chosen or len(replaced_by[target]) > 1 or not index.get(target, {}).get("sprite"):
                issue("error", "REPLACE_INVALID", "要替换的素材不存在、不在档案的素材范围内或不是单张 Sprite，或者新图与旧素材不是一对一。", node_ids, target)
            else:
                replace_file(entry, target)
                assets.append(entry)
                continue
        # The page config may choose a project sprite that shows the same picture.
        if chosen:
            target = chosen.pop() if len(chosen) == 1 else None
            candidate = match_index.get(target) if target else None
            if candidate is None or not candidate["sprite"] or not candidate.get("body"):
                issue("error", "REUSE_INVALID", "页面配置指定的复用素材不存在、不是单张 Sprite、没有可见内容、正要被替换，或同一张图指定了多个目标。", node_ids, target or "")
            else:
                entry.update(action="reuse", byConfig=True, path=target, guid=candidate["guid"],
                             projectFileSha256=candidate["fileSha256"])
                issue("info", "REUSE_BY_CONFIG", "按页面配置复用项目素材（像素不完全一致）。", node_ids, target)
                if candidate["size"] != [record["width"], record["height"]]:
                    fit_reused(entry, source_file, candidate)
                assets.append(entry)
                continue
        reusable = sorted((path for path in sprites if any(_inside(path, scope) for scope in reuse_scopes)),
                          key=lambda path: (not _inside(path, single_folder) and not _inside(path, atlas_folder), path))
        if own or reusable:
            path = own or reusable[0]
            entry.update(action="keep" if own else "reuse", path=path, guid=index[path]["guid"],
                         projectFileSha256=index[path]["fileSha256"])
            replaced = bool(own and owned[own].get("replaced"))
            if replaced:
                entry["replaced"] = True
            if own and not replaced and PurePosixPath(own).stem.startswith(f"{page}_"):
                # A temporary name is replaced once the page config names the node; moving keeps the GUID.
                if semantic and _file_name(semantic):
                    entry["renameTo"] = free_path(str(PurePosixPath(own).parent), _file_name(semantic))
                else:
                    issue("warning", "NAME_UNCLEAR", "该素材仍使用临时文件名；请在页面配置中为节点命名。", node_ids, own)
            if own:
                used_owned.add(own)
            if import_border and any(import_border) and index[path]["border"] != import_border:
                if own:
                    # The page's own file takes the new nine-slice; its pixels stay the same.
                    entry["action"] = "replace" if replaced else "update"
                else:
                    issue("warning", "BORDER_MISMATCH", "复用素材的九宫格与需要的不同，" + ("将生成 Sprite 变体。" if prefab else "只导入素材时不会改动它。"), node_ids, path)
            assets.append(entry)
            continue
        for path in sprites:
            issue("warning", "CROSS_SCOPE_DUPLICATE", "项目中已有相同像素的素材，但不在允许直接复用的范围内；跨模块共用的素材建议移到 Shared 后复用。", node_ids, path)
        for path in matches:
            if not index[path]["sprite"]:
                issue("info", "MATCH_NOT_SPRITE", "项目中已有相同像素的图片，但导入类型不是单张 Sprite，未复用。", node_ids, path)
        # Content changed for nodes that already own a file: update that file so its GUID survives.
        previous = None if adopting else next((path for path, owned_entry in owned.items()
                         if path not in used_owned and set(owned_entry.get("nodeIds", [])) & set(node_ids)
                         and path not in planned_paths), None)
        if previous and owned[previous].get("replaced") and index.get(previous, {}).get("sprite"):
            replace_file(entry, previous)
            planned_paths.add(previous)
            assets.append(entry)
            continue
        if not matches and not previous:
            with Image.open(source_file) as image:
                near = find_matches(image, match_index, project)
            if near:
                entry["matches"] = near
                report_near(near, node_ids, any(nodes[node_id].get("reuse") is False for node_id in node_ids))
        folder = single_folder if record["width"] * record["height"] >= single_area else atlas_folder
        if previous:
            used_owned.add(previous)
            planned_paths.add(previous)
            entry.update(action="update", previousSize=index.get(previous, {}).get("size"), path=previous, guid=owned[previous].get("guid", ""),
                         projectFileSha256=file_sha256(project / previous) if (project / previous).is_file() else None)
        else:
            if not semantic:
                issue("warning", "NAME_UNCLEAR", "源图层名没有含义（如“图层 32”），已使用临时文件名；请在页面配置中为节点命名。", node_ids)
            entry.update(action="create", path=free_path(folder, _file_name(semantic) or f"{page}_{node_ids[0]}"))
        assets.append(entry)
    replacements = [entry for entry in assets if entry["action"] == "replace"]
    if replacements:
        references = find_references(project, {entry["guid"] for entry in replacements})
        for entry in replacements:
            entry["usedBy"] = references[entry["guid"]]
            if len(entry["usedBy"]) > 1:
                shown = "、".join(PurePosixPath(path).name for path in entry["usedBy"][:5])
                issue("warning", "REPLACE_SHARED", f"该文件被 {len(entry['usedBy'])} 个资源引用（{shown}{' 等' if len(entry['usedBy']) > 5 else ''}），替换后都会变。",
                      entry["nodeIds"], entry["path"])
    if not prefab:
        # Nine-slice variants exist only for the generated prefab; sprites alone carry the border of their own file.
        for entry in assets:
            entry["borders"] = {node_id: [0, 0, 0, 0] for node_id in entry["nodeIds"]}
    for entry in assets:
        entry["atlas"] = any(_inside(entry["path"], folder) for folder in collected)
    created_small = [entry for entry in assets if entry["action"] in ("create", "update") and _inside(entry["path"], atlas_folder)]
    if created_small and not any(_inside(atlas_folder, folder) for folder in collected):
        issue("warning", "ATLAS_FOLDER_UNDEFINED", f"小图目标目录 {atlas_folder} 尚未被任何图集收集；需要在项目的图集定义中增加该目录，否则这些图会作为单图打包。",
              [node for entry in created_small for node in entry["nodeIds"]], atlas_folder)
    large = [entry for entry in assets if entry["action"] in ("create", "update") and entry["atlas"]
             and entry["width"] * entry["height"] >= single_area]
    # A collected single folder is a profile mistake even before this page has a large image.
    if large or any(_inside(single_folder, folder) for folder in collected):
        issue("warning", "SINGLE_IN_ATLAS", f"大图目标目录 {single_folder} 会被图集收集，整屏背景与大面板将进入图集；请在档案中为该模块指定不被收集的单图目录。",
              [node for entry in large for node in entry["nodeIds"]], single_folder)
    deletions = []
    unused = [(path, entry) for path, entry in owned.items()
              if path not in used_owned and not any(asset["path"] == path for asset in assets)]
    previous_prefab = (manifest.get("prefab") or {}).get("path")
    if previous_prefab and not prefab:
        unused.append((previous_prefab, manifest["prefab"]))
    for path, entry in unused:
        if not (project / path).is_file():
            continue
        if entry.get("replaced"):
            issue("info", "ORPHAN", "换皮时替换过的项目原有文件，本次不再使用；它不是本工具创建的，不会自动删除。", entry.get("nodeIds", []), path)
        elif adopting:
            # The old design's files may still be referenced by the panel; deleting them needs a look first.
            issue("info", "ORPHAN", "旧稿登记、本次不再使用的文件；确认面板不再引用后，下次生成计划时用 --prune 删除。", path=path)
        elif prune:
            deletions.append({"path": path, "guid": entry.get("guid", ""), "projectFileSha256": file_sha256(project / path)})
        else:
            issue("info", "ORPHAN", "上次导入生成的文件本次不再使用；用 --prune 生成删除计划，或确认后手动处理。", entry.get("nodeIds", []), path)

    order = {"error": 0, "warning": 1, "info": 2}
    issues.sort(key=lambda item: order[item["severity"]])
    actions = [entry["action"] for entry in assets]
    renames = sum("renameTo" in entry for entry in assets)
    # Version 2 needs a Unity package that can place a reused sprite of another size or keep a replaced file's settings.
    version = 2 if replacements or (prefab and any("rects" in entry for entry in assets)) else 1
    plan = {"schemaVersion": version, "planId": uuid.uuid4().hex, "generator": f"auto-ui/{__version__}",
            "project": str(project), "package": str(package), "page": page, "module": module,
            "documentId": layout["documentId"], "profile": profile_path.relative_to(project).as_posix(),
            "inputs": {"layoutSha256": file_sha256(layout_path), "profileSha256": file_sha256(profile_path),
                       "manifestSha256": file_sha256(manifest_file) if manifest_file.is_file() else None},
            "prefab": prefab_path if prefab else None, "manifest": manifest_path, "delete": deletions,
            "textureImport": profile.get("textureImport", {}),
            "postImport": profile.get("postImport", []), "validators": profile.get("validators", []),
            "summary": {action: actions.count(action) for action in ("create", "update", "replace", "reuse", "keep")}
                       | {"rename": renames, "delete": len(deletions), "errors": sum(i["severity"] == "error" for i in issues),
                          "warnings": sum(i["severity"] == "warning" for i in issues)},
            "assets": assets, "issues": issues}
    return plan


def write_plan(plan: dict, destination: str | Path | None = None) -> Path:
    destination = Path(destination) if destination else Path(plan["package"]) / "import-plan.json"
    write_json(destination, plan)
    destination.with_suffix(".html").write_text(_plan_html(plan, destination.parent), encoding="utf-8")
    rows = comparisons(plan)
    sheet = destination.with_suffix(".compare.png")
    if rows:
        comparison_sheet(rows, sheet)
    else:
        sheet.unlink(missing_ok=True)
    return destination


def comparisons(plan: dict) -> list[tuple[str, Path, Path]]:
    """Pairs worth looking at: near matches awaiting a decision, sprites reused by config and files to be replaced."""
    package, project, rows = Path(plan["package"]), Path(plan["project"]), []
    for entry in plan["assets"]:
        nodes, source = ",".join(entry["nodeIds"][:3]), package / entry["source"]
        for match in entry.get("matches", []):
            rows.append((f"{nodes}  {'同款' if match['identical'] else '近似'} {match['similarity']:.1%} ×{match['scale']}  {match['path']}",
                         source, project / match["path"]))
        if entry["action"] == "replace":
            rows.append((f"{nodes}  替换  {entry['path']}", source, project / entry["path"]))
        elif entry["action"] == "reuse" and entry.get("byConfig"):
            rows.append((f"{nodes}  复用  {entry['path']}", source, project / entry["path"]))
    return rows


def _plan_html(plan: dict, base: Path) -> str:
    labels = {"create": "新建", "update": "更新", "replace": "替换旧图", "reuse": "复用已有", "keep": "保持"}
    severity = {"error": "错误", "warning": "警告", "info": "提示"}
    package = Path(plan["package"])
    rows = []
    for entry in plan["assets"]:
        image = (package / entry["source"]).resolve().as_uri()
        project = Path(plan["project"])
        shown = [(match["path"], f"{match['similarity']:.1%} ×{match['scale']:g}") for match in entry.get("matches", [])]
        if entry["action"] == "replace" or entry.get("byConfig"):
            shown.append((entry["path"], "原文件" if entry["action"] == "replace" else "复用"))
        beside = "".join(f"<figure><img src='{(project / path).as_uri()}'><figcaption>{html.escape(path)}<br>{note}</figcaption></figure>"
                         for path, note in shown)
        rows.append(f"<tr><td><img src='{image}'></td><td>{beside}</td><td>{labels[entry['action']]}</td>"
                    f"<td>{html.escape(entry['path'])}{' → ' + html.escape(entry['renameTo']) if 'renameTo' in entry else ''}</td><td>{entry['width']}×{entry['height']}</td>"
                    f"<td>{'是' if entry['atlas'] else '否'}</td><td>{html.escape(', '.join(entry['nodeIds']))}</td></tr>")
    issue_rows = "".join(f"<tr class='{i['severity']}'><td>{severity[i['severity']]}</td><td>{i['code']}</td>"
                         f"<td>{html.escape(i['message'])}</td><td>{html.escape(', '.join(i['nodeIds']))}</td>"
                         f"<td>{html.escape(i['path'])}</td></tr>" for i in plan["issues"])
    summary = plan["summary"]
    deleted = ("<h2>删除</h2><table><tr><th>项目路径</th></tr>" + "".join(f"<tr><td>{html.escape(item['path'])}</td></tr>" for item in plan["delete"])
               + "</table>") if plan["delete"] else ""
    return f"""<!doctype html><meta charset="utf-8"><title>导入计划 · {html.escape(plan['page'])}</title>
<style>body{{font:14px system-ui,sans-serif;margin:24px;color:#222}}table{{border-collapse:collapse;width:100%;margin:12px 0 28px}}
td,th{{border:1px solid #ddd;padding:6px;text-align:left;vertical-align:top}}img{{max-width:96px;max-height:96px;background:#888}}figure{{margin:0 0 6px;font-size:12px}}
.error td{{background:#fde8e8}}.warning td{{background:#fff6dc}}</style>
<h1>导入计划 · {html.escape(plan['page'])}（{html.escape(plan['module'])}）</h1>
<p>新建 {summary['create']}，更新 {summary['update']}，替换旧图 {summary['replace']}，重命名 {summary['rename']}，复用已有 {summary['reuse']}，保持 {summary['keep']}；错误 {summary['errors']}，警告 {summary['warnings']}。
删除 {summary['delete']}。Prefab：{html.escape(plan['prefab'] or '不生成')}。有错误时 Unity 拒绝执行；输入变化后需重新生成计划。</p>
<h2>问题</h2><table><tr><th>级别</th><th>代码</th><th>说明</th><th>节点</th><th>路径</th></tr>{issue_rows}</table>
{deleted}<h2>素材</h2><table><tr><th>图</th><th>项目里的对照图</th><th>动作</th><th>项目路径</th><th>尺寸</th><th>进图集</th><th>节点</th></tr>{''.join(rows)}</table>
"""
