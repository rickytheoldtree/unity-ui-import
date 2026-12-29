"""Put images into a Unity project by writing PNG and .meta files; Unity only has to refresh afterwards.

A run first reports what would happen to every image. Decisions that need eyes (is this the same picture? what is it
called?) come from a map file; nothing is written while one is open."""
from __future__ import annotations

import contextlib
import io
import os
import uuid
from pathlib import Path, PurePosixPath

from PIL import Image

from .matching import (MAX_ENLARGE, box_size, comparison_sheet, find_matches, fit_rect, same_proportions, signature)
from .naming import file_name, meaningless_name
from .package_io import ExportError, open_package, safe_file
from .resources import pixel_digest
from .sources import IMAGES, image_id, kind_of, list_files, open_files
from .unity_project import (asset_path, atlas_of, find_references, folder_meta, index_images, open_project,
                            read_atlases, settings_template, sprite_meta, with_border)

OPTIONS = {"name", "to", "replace", "reuse", "new", "skip", "size", "scale", "trim", "border", "like"}


@contextlib.contextmanager
def _items(source: Path):
    """Images to import: every sprite of a package, or every loose image."""
    kind = kind_of(source)
    if kind in ("psd", "h5"):
        raise ExportError(f"{Path(source).name} 需要先用 export 导出，再导入导出目录。")
    if kind == "package":
        package = open_package(source)
        nodes = {node["id"]: node for node in package["layout"]["nodes"]}
        items = []
        for record in package["layout"]["assets"]:
            users = [nodes[node_id] for node_id in record["nodeIds"]]
            names = [node["name"] if node["name"] != node["id"] else node.get("sourceName", "") for node in users]
            borders = {tuple(node.get("border") or (0, 0, 0, 0)) for node in users}
            items.append({"id": users[0]["id"], "keys": {node["id"] for node in users} | {node["name"] for node in users},
                          "name": next((name for name in names if name and not meaningless_name(name)), ""),
                          "file": safe_file(package["directory"], record["file"]),
                          "border": list(borders.pop()) if len(borders) == 1 else None,
                          "rects": {node["id"]: node["rect"] for node in users}})
        yield items
        return
    with open_files(source) as root:
        files = [path for path in list_files(root, source) if path.suffix.lower() in IMAGES]
        if not files:
            raise ExportError("里面没有图片。")
        yield [{"id": image_id(path, root), "keys": {image_id(path, root), path.name, path.stem},
                "name": path.stem, "file": path, "border": None, "rects": {}} for path in files]


def _decisions(items: list[dict], decisions: dict) -> dict[str, dict]:
    """Map entries by item. "*" applies to all; other keys are an item ID, a node ID, or a file or node name."""
    common = decisions.get("*", {})
    result = {item["id"]: dict(common) for item in items}
    for key, value in decisions.items():
        if not isinstance(value, dict) or set(value) - OPTIONS:
            raise ExportError(f"决定“{key}”必须是对象，可用字段：{'、'.join(sorted(OPTIONS))}。")
        if key == "*":
            if set(value) - {"to", "size", "scale", "trim", "like", "new", "skip"}:
                raise ExportError("“*”只能写对所有图都成立的字段：to、size、scale、trim、like、new、skip。")
            continue
        found = [item for item in items if item["id"] == key] or [item for item in items if key in item["keys"]]
        if len(found) != 1:
            raise ExportError(f"决定“{key}”" + ("对应多张图，请写完整 ID：" + "、".join(item["id"] for item in found) if found else "没有对应的图。"))
        result[found[0]["id"]].update(value)
    for key, value in result.items():
        if sum(bool(value.get(option)) for option in ("replace", "reuse", "skip")) > 1:
            raise ExportError(f"“{key}”的 replace、reuse、skip 只能选一个。")
    return result


def _prepare(item: dict, wanted: dict) -> tuple[Image.Image, bytes]:
    """The picture to import and its PNG bytes; a PNG that needs no change is copied as it is."""
    with Image.open(item["file"]) as opened:
        opened.load()
        plain = opened.format == "PNG" and opened.mode in ("RGBA", "RGB") and not opened.info.get("icc_profile")
        image = opened
        if opened.info.get("icc_profile"):
            from PIL import ImageCms
            alpha = opened.convert("RGBA").getchannel("A")
            with contextlib.suppress(ImageCms.PyCMSError, OSError):
                profile = ImageCms.ImageCmsProfile(io.BytesIO(opened.info["icc_profile"]))
                image = ImageCms.profileToProfile(opened.convert("RGB"), profile, ImageCms.createProfile("sRGB"), outputMode="RGB")
                image.putalpha(alpha)
        image = image.convert("RGBA")
    before = image.size
    if wanted.get("trim"):
        box = image.getchannel("A").getbbox()
        if box and box != (0, 0, *image.size):
            image = image.crop(box)
            for key, rect in item["rects"].items():
                x, y = rect["width"] / before[0], rect["height"] / before[1]
                item["rects"][key] = {"x": rect["x"] + box[0] * x, "y": rect["y"] + box[1] * y,
                                      "width": image.width * x, "height": image.height * y}
    size = wanted.get("size")
    if size is None and wanted.get("scale"):
        size = [max(1, round(side * float(wanted["scale"]))) for side in image.size]
    if size and tuple(size) != image.size:
        if not isinstance(size, list) or len(size) != 2 or any(type(side) is not int or side < 1 for side in size):
            raise ExportError(f"{item['id']} 的 size 必须是 [宽, 高]。")
        if not same_proportions(image.size, tuple(size)):
            raise ExportError(f"{item['id']} 是 {image.width}×{image.height}，缩放到 {size[0]}×{size[1]} 会变形；请改用 scale，或先裁切。")
        # Scaling premultiplied colour keeps transparent edges free of dark or bright fringes.
        image = image.convert("RGBa").resize(tuple(size), Image.Resampling.LANCZOS).convert("RGBA")
    if plain and image.size == before:
        return image, item["file"].read_bytes()
    data = io.BytesIO()
    image.save(data, "PNG")
    return image, data.getvalue()


def _fit_reused(item: dict, image: Image.Image, target: dict) -> dict:
    """Where to draw a project sprite of another size or margin so that it covers what the exported image showed."""
    own = signature(image)
    size, other = box_size(own["body"]), box_size(target["body"])
    scale = (size[0] * size[1] / (other[0] * other[1])) ** 0.5
    even = same_proportions(size, other)
    border = target["border"] if border_fits(target["border"], target["size"]) else [0, 0, 0, 0]
    # An evenly scaled copy looks right only when scaled whole; slicing would keep its corners at the old size.
    sliced = any(border) and not (even and not 1 / MAX_ENLARGE <= scale <= MAX_ENLARGE)
    result = {"rects": {key: fit_rect(rect, own, target, sliced) for key, rect in item["rects"].items()}, "sliced": sliced}
    if not sliced and not even:
        result["note"] = "复用的图宽高比不同且没有九宫格，会被拉伸变形。"
    elif not sliced and scale > MAX_ENLARGE:
        result["note"] = f"复用的图要放大到 {scale:.2f} 倍，可能发虚。"
    return result


def border_fits(border, size) -> bool:
    return border[0] + border[2] <= size[0] and border[1] + border[3] <= size[1]


def run_import(source: str | Path, project: str | Path, to: str | None = None, decisions: dict | None = None,
               only: list[str] | None = None, library: list[str] | None = None, apply: bool = False,
               sheet: str | Path | None = None, cache_file: Path | None = None) -> dict:
    project = open_project(project)
    library = [asset_path(folder) for folder in library or ["Assets"]]
    with _items(Path(source)) as items:
        wanted = _decisions(items, decisions or {})
        if only:
            unknown = [key for key in only if not any(key in item["keys"] for item in items)]
            if unknown:
                raise ExportError(f"没有这些图：{unknown}")
            items = [item for item in items if item["keys"] & set(only)]
            wanted = {item["id"]: wanted[item["id"]] for item in items}
        index = index_images(project, sorted({*library, *(asset_path(folder) for folder in _targets(wanted, to) if (project / folder).is_dir())}), cache_file)
        # Files about to receive new pixels are no match for anything else.
        replaced = {asset_path(value["replace"]) for value in wanted.values() if value.get("replace")}
        plan = _Plan(project, to, index, replaced)
        rows = [plan.decide(item, wanted[item["id"]]) for item in items]
        plan.finish()
        blocked = [row["id"] for row in rows if row.get("problems")]
        if sheet:
            _compare_sheet(plan, Path(sheet))
        result = {"project": str(project), "applied": False, "blocked": blocked,
                  "summary": {action: count for action in ("create", "replace", "reuse", "keep", "skip")
                              if (count := sum(row.get("action") == action for row in rows))},
                  **({"sheet": str(sheet)} if sheet and plan.pairs else {}), "images": rows}
        if apply:
            if blocked:
                result["message"] = "还有需要决定的图，没有写入任何文件。"
            else:
                plan.write()
                result["applied"] = True
        for row in rows:
            if "rects" in row:
                row["rects"] = {key: [round(rect[side], 2) for side in ("x", "y", "width", "height")] for key, rect in row["rects"].items()}
            if not result["applied"] and row["action"] == "create":
                # A new file gets its GUID only when it is written.
                row.pop("guid", None)
    return result


def _targets(wanted: dict, to: str | None) -> set[str]:
    return {folder for folder in [to, *(value.get("to") for value in wanted.values())] if folder}


class _Plan:
    def __init__(self, project: Path, to: str | None, index: dict, replaced: set[str]):
        self.project, self.to, self.index = project, to, index
        self.stable = {path: entry for path, entry in index.items() if path not in replaced}
        self.atlases = read_atlases(project)
        self.by_content: dict[str, list[str]] = {}
        for path, entry in self.stable.items():
            self.by_content.setdefault(entry["contentSha256"], []).append(path)
        self.templates: dict[str, tuple[str, str]] = {}
        self.taken = {path.lower() for path in index}
        self.written: dict[Path, bytes] = {}
        self.batch: dict[str, dict] = {}
        self.pairs, self.replaced = [], {}

    def template(self, folder: str, like: str | None) -> tuple[str, str]:
        key = like or folder
        if key not in self.templates:
            path = asset_path(like) if like else settings_template(self.project, folder)
            meta = self.project / (path if path.endswith(".meta") else path + ".meta")
            if not meta.is_file():
                raise ExportError(f"参照的图没有 .meta：{path}")
            self.templates[key] = (path.removesuffix(".meta"), meta.read_text(encoding="utf-8"))
        return self.templates[key]

    def decide(self, item: dict, wanted: dict) -> dict:
        row = {"id": item["id"], "name": item["name"], "problems": [], "notes": []}
        if wanted.get("skip"):
            return {"id": item["id"], "action": "skip"}
        image, data = _prepare(item, wanted)
        digest, _ = pixel_digest(image)
        row["size"] = list(image.size)
        border = wanted.get("border") or (item["border"] if item["border"] and any(item["border"]) else None)
        if border is not None and (not isinstance(border, list) or len(border) != 4 or not border_fits(border, image.size)):
            row["problems"].append("BORDER：九宫格必须是 [左, 上, 右, 下]，且不能超过图的尺寸。")
            border = None
        if item["rects"]:
            row["rects"] = item["rects"]
        if wanted.get("replace"):
            self._replace(row, item, wanted, image, data, digest, border)
        elif wanted.get("reuse"):
            self._reuse(row, item, asset_path(wanted["reuse"]), image)
        else:
            self._create(row, item, wanted, image, data, digest, border)
        for key in [key for key, value in row.items() if value in ([], "")]:
            del row[key]
        return row

    def _limit(self, row: dict, image: Image.Image, limit: int):
        if limit and max(image.size) > limit:
            row["notes"].append(f"TEXTURE_LIMIT：导入设置的最大尺寸是 {limit}，Unity 会把这张图缩小。")

    def _replace(self, row, item, wanted, image, data, digest, border):
        path = asset_path(wanted["replace"])
        old = self.index.get(path)
        row.update(action="replace", path=path)
        if old is None:
            row["problems"].append("REPLACE_INVALID：要替换的文件不存在，或不是已导入的 PNG。")
            return
        if path in self.replaced:
            row["problems"].append(f"REPLACE_INVALID：{self.replaced[path]['id']} 也要替换这个文件。")
            return
        self.replaced[path] = row
        row["guid"] = old["guid"]
        self.pairs.append((f"{row['id']}  替换  {path}", image, path))
        if old["size"] != row["size"]:
            if old["multiple"]:
                row["problems"].append("REPLACE_INVALID：原文件切成了多张 Sprite，新图尺寸不同，切片会错位。")
            row["notes"].append(f"SIZE_CHANGED：原图 {old['size'][0]}×{old['size'][1]}；引用它的节点不会自动改尺寸，要在预制体里核对。")
        if not border_fits(border or old["border"], row["size"]):
            row["problems"].append("BORDER：原来的九宫格放不进新图，请用 border 写新的。")
        self._limit(row, image, old["maxSize"])
        if old["contentSha256"] == digest and border in (None, old["border"]):
            row["action"] = "keep"
            return
        self.written[self.project / path] = data
        if border and border != old["border"]:
            meta = self.project / (path + ".meta")
            self.written[meta] = with_border(meta.read_text(encoding="utf-8"), border).encode("utf-8")

    def _reuse(self, row, item, path, image):
        target = self.stable.get(path)
        row.update(action="reuse", path=path)
        if target is None or not target["sprite"] or not target.get("body"):
            row["problems"].append("REUSE_INVALID：要复用的图不存在、不是单张 Sprite、没有可见内容，或这次正要被替换。")
            return
        row["guid"] = target["guid"]
        self.pairs.append((f"{row['id']}  复用  {path}", image, path))
        if item["rects"] and signature(image):
            fitted = _fit_reused(item, image, target)
            row["rects"], row["sliced"] = fitted["rects"], fitted["sliced"]
            if "note" in fitted:
                row["notes"].append("REUSE_FIT：" + fitted["note"])

    def _create(self, row, item, wanted, image, data, digest, border):
        row["action"] = "create"
        folder = wanted.get("to") or self.to
        if not folder:
            row["problems"].append("FOLDER：没有指定放到哪个目录，请用 --to 或 to。")
            return
        folder = asset_path(folder)
        name = file_name(wanted.get("name") or item["name"])
        if not name or (not wanted.get("name") and meaningless_name(item["name"])):
            row["problems"].append("NAME：名字没有含义（如“图层 32”），看图后用 name 起名。")
            name = ""
        path = f"{folder}/{name}.png"
        first = self.batch.get(digest)
        if first and not wanted.get("new"):
            row.update(action="reuse", path=first["path"], guid=first.get("guid", ""), problems=[])
            row["notes"].append(f"SAME_IN_BATCH：和这次的 {first['id']} 是同一张图，只导入一份。")
            return
        same = [other for other in self.by_content.get(digest, []) if self.index[other]["sprite"]]
        here = next((other for other in sorted(same) if str(PurePosixPath(other).parent) == folder), None)
        if here and not wanted.get("new"):
            row.update(action="reuse", path=here, guid=self.index[here]["guid"], problems=[])
            row["notes"].append("ALREADY_THERE：目标目录里已有像素相同的图。")
            return
        matches = [{"path": other, "identical": True, "similarity": 1.0, "scale": 1.0} for other in sorted(same)[:3]] \
            or find_matches(image, self.stable, self.project)
        for match in matches:
            text = f"{match['path']}（相似度 {match['similarity']:.1%}，新图是它的 {match['scale']:g} 倍大小）"
            self.pairs.append((f"{row['id']}  {'同款' if match['identical'] else '近似'} {match['similarity']:.1%}  {match['path']}", image, match["path"]))
            if match["identical"] and not wanted.get("new"):
                row["problems"].append(f"DUPLICATE：项目里已有同款 {text}。看对比图后写 reuse、replace，或 new: true 仍然新建。")
            else:
                row["notes"].append(f"{'DUPLICATE' if match['identical'] else 'SIMILAR'}：{text}")
        if not name:
            return
        row["path"] = path
        other = next((entry["id"] for entry in self.batch.values() if entry["path"].lower() == path.lower()), None)
        if other:
            row["problems"].append(f"NAME_TAKEN：和这次的 {other} 重名，换个 name。")
            return
        if path.lower() in self.taken or (self.project / path).exists():
            row["problems"].append(f"NAME_TAKEN：{path} 已经存在。新图是它的新版本就写 replace，否则换个 name。")
            return
        elsewhere = [other for other in self.index if PurePosixPath(other).name.lower() == f"{name}.png".lower()][:3]
        if elsewhere:
            row["notes"].append("SAME_NAME：别处有同名文件 " + "、".join(elsewhere) + "；如果这是它的新版本，应写 replace。")
        source, template = self.template(folder, wanted.get("like"))
        guid, meta = sprite_meta(template, border)
        row.update(guid=guid, settingsFrom=source)
        atlas = atlas_of(self.project, path, self.atlases)
        if atlas:
            row["atlas"] = atlas
        limit = next((int(line.split(":")[1]) for line in template.splitlines() if line.startswith("  maxTextureSize:")), 0)
        self._limit(row, image, limit)
        self.batch[digest] = row
        self.written[self.project / path] = data
        self.written[self.project / (path + ".meta")] = meta.encode("utf-8")
        for parent in PurePosixPath(path).parents:
            if str(parent) in (".", "Assets") or (self.project / str(parent)).is_dir():
                break
            self.written.setdefault(self.project / f"{parent}.meta", folder_meta().encode("utf-8"))

    def finish(self):
        uses = find_references(self.project, {row["guid"] for row in self.replaced.values() if row["action"] == "replace"})
        for row in self.replaced.values():
            users = uses.get(row.get("guid"), [])
            if users:
                row["usedBy"] = users
            if len(users) > 1:
                row.setdefault("notes", []).append(f"SHARED：{len(users)} 个资源在用这张图，替换后都会变。")

    def write(self):
        """All files or none: anything already changed is put back if a later write fails."""
        done, made = [], []
        try:
            for path, data in self.written.items():
                for parent in reversed(path.parents):
                    if not parent.is_dir():
                        parent.mkdir()
                        made.append(parent)
                old = path.read_bytes() if path.is_file() else None
                temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
                try:
                    temporary.write_bytes(data)
                    os.replace(temporary, path)
                finally:
                    temporary.unlink(missing_ok=True)
                done.append((path, old))
        except OSError as exc:
            for path, old in reversed(done):
                path.unlink(missing_ok=True) if old is None else path.write_bytes(old)
            for folder in reversed(made):
                with contextlib.suppress(OSError):
                    folder.rmdir()
            raise ExportError(f"写入失败，已恢复原状：{exc}") from exc


def _compare_sheet(plan: _Plan, output: Path):
    output.unlink(missing_ok=True)
    if plan.pairs:
        output.parent.mkdir(parents=True, exist_ok=True)
        comparison_sheet([(text, image, plan.project / path) for text, image, path in plan.pairs], output)
