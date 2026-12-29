"""What a Unity project already holds, read from its files: sprites, atlases and references. Unity need not run."""
from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath

from PIL import Image

from .matching import signature
from .package_io import ExportError, file_sha256
from .resources import pixel_digest

# Raised when index entries gain fields, so older caches are rebuilt.
INDEX_VERSION = 3
# Text assets that can hold a reference to a sprite. Sprite atlases list folders and textures, not uses.
REFERENCE_SUFFIXES = {".prefab", ".unity", ".asset", ".mat", ".controller", ".overrideController", ".anim", ".playable"}
BORDER = re.compile(r"spriteBorder: \{x: ([-\d.e]+), y: ([-\d.e]+), z: ([-\d.e]+), w: ([-\d.e]+)\}")


def open_project(project: str | Path) -> Path:
    project = Path(project).resolve()
    if not (project / "Assets").is_dir() or not (project / "ProjectSettings").is_dir():
        raise ExportError("Choose the root folder of a Unity project (the one with Assets and ProjectSettings).")
    return project


def asset_path(path: str) -> str:
    path = path.replace("\\", "/").rstrip("/")
    if not (path + "/").startswith("Assets/") or any(part in ("..", ".") for part in PurePosixPath(path).parts):
        raise ExportError(f"The path must be inside Assets: {path}")
    return path


def _guid(meta: Path) -> str | None:
    try:
        found = re.search(r"^guid: ([0-9a-f]{32})", meta.read_text(encoding="utf-8"), re.MULTILINE)
    except (OSError, UnicodeDecodeError):
        return None
    return found.group(1) if found else None


def _read_meta(path: Path) -> dict | None:
    guid = _guid(path)
    if not guid:
        return None
    text = path.read_text(encoding="utf-8")
    texture_type = re.search(r"^\s*textureType: (\d+)", text, re.MULTILINE)
    sprite_mode = re.search(r"^\s*spriteMode: (\d+)", text, re.MULTILINE)
    limit = re.search(r"^  maxTextureSize: (\d+)", text, re.MULTILINE)
    border = BORDER.search(text)
    # Unity stores the border as x=left, y=bottom, z=right, w=top; this tool uses left/top/right/bottom.
    left, bottom, right, top = (float(value) for value in border.groups()) if border else (0, 0, 0, 0)
    return {"guid": guid, "sprite": bool(texture_type and texture_type.group(1) == "8" and sprite_mode and sprite_mode.group(1) == "1"),
            "multiple": bool(sprite_mode and sprite_mode.group(1) == "2"), "border": [left, top, right, bottom], "maxSize": int(limit.group(1)) if limit else 0}


def _default_cache(project: Path) -> Path:
    root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".cache") / "unity-ui-import" / "index"
    return root / (hashlib.sha1(str(project).lower().encode("utf-8")).hexdigest() + ".json")


def index_images(project: Path, folders: list[str], cache_file: Path | None = None) -> dict[str, dict]:
    """Pixel identity of every imported PNG under the given folders, cached by size and timestamps."""
    cache_file = cache_file or _default_cache(project)
    try:
        cache = json.loads(cache_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}

    def read(path: Path):
        meta_path = path.with_name(path.name + ".meta")
        try:
            stat, meta_stat = path.stat(), meta_path.stat()
        except OSError:
            return None
        relative = path.relative_to(project).as_posix()
        stamp = [INDEX_VERSION, stat.st_size, stat.st_mtime_ns, meta_stat.st_mtime_ns]
        entry = cache.get(relative)
        if entry and entry.get("stamp") == stamp:
            return relative, entry
        meta = _read_meta(meta_path)
        if meta is None:
            return None
        try:
            with Image.open(path) as image:
                digest, _ = pixel_digest(image)
                return relative, {"stamp": stamp, "size": list(image.size), "contentSha256": digest,
                                  "fileSha256": file_sha256(path), **(signature(image) or {}), **meta}
        except (OSError, ValueError, Image.DecompressionBombError):
            return None
    paths = sorted({path for folder in folders for path in (project / folder).rglob("*.png")})
    with ThreadPoolExecutor(min(8, os.cpu_count() or 1)) as pool:
        index = dict(entry for entry in pool.map(read, paths) if entry)
    # Entries outside the folders of this run stay cached.
    kept = {path: entry for path, entry in cache.items() if path not in index and (project / path).is_file()}
    try:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        temporary = cache_file.with_suffix(f".{uuid.uuid4().hex}.tmp")
        temporary.write_text(json.dumps({**kept, **index}, ensure_ascii=False), encoding="utf-8")
        os.replace(temporary, cache_file)
    except OSError:
        pass
    return index


def find_references(project: Path, guids: set[str]) -> dict[str, list[str]]:
    """Project files that mention each GUID."""
    found: dict[str, list[str]] = {guid: [] for guid in guids}
    if not guids:
        return found
    needles = [(guid, guid.encode("ascii")) for guid in guids]

    def scan(path: Path):
        data = path.read_bytes()
        return path, [guid for guid, needle in needles if needle in data]
    paths = sorted(path for path in (project / "Assets").rglob("*") if path.suffix in REFERENCE_SUFFIXES and path.is_file())
    with ThreadPoolExecutor(min(8, os.cpu_count() or 1)) as pool:
        for path, hits in pool.map(scan, paths):
            for guid in hits:
                found[guid].append(path.relative_to(project).as_posix())
    return found


def read_atlases(project: Path) -> dict[str, str]:
    """GUID of every folder or texture a sprite atlas packs → that atlas."""
    packed = {}
    for atlas in (project / "Assets").rglob("*.spriteatlas*"):
        if atlas.suffix not in (".spriteatlas", ".spriteatlasv2"):
            continue
        section = re.search(r"packables:\n((?:\s*- .*\n)+)", atlas.read_text(encoding="utf-8", errors="replace"))
        for guid in re.findall(r"guid: ([0-9a-f]{32})", section.group(1)) if section else []:
            packed[guid] = atlas.relative_to(project).as_posix()
    return packed


def atlas_of(project: Path, path: str, atlases: dict[str, str]) -> str | None:
    """The atlas that packs a file, through the file itself or any folder above it."""
    for part in (PurePosixPath(path), *PurePosixPath(path).parents):
        found = atlases.get(_guid(project / f"{part}.meta") or "")
        if found:
            return found
    return None


# Lines of a .meta that belong to one file; the rest are settings that neighbours share.
OWN_LINES = re.compile(r"^(guid: |\s*spriteID: |\s*spriteBorder: |\s*internalID: ).*$", re.MULTILINE)


def _usable_template(text: str) -> bool:
    """A single sprite without shapes or bones drawn for that one picture."""
    return (re.search(r"^  textureType: 8\b", text, re.MULTILINE) is not None
            and re.search(r"^  spriteMode: 1\b", text, re.MULTILINE) is not None
            and all(re.search(rf"^    {key}: (?!\[\]).*$", text, re.MULTILINE) is None for key in ("outline", "physicsShape", "bones")))


def settings_template(project: Path, folder: str) -> str:
    """Import settings most single sprites near the target folder use: the folder itself, then its surroundings."""
    current = PurePosixPath(folder)
    while str(current).startswith("Assets"):
        root = project / str(current)
        for metas in (root.glob("*.png.meta"), root.rglob("*.png.meta")) if root.is_dir() else ():
            texts = []
            for meta in sorted(metas):
                try:
                    text = meta.read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError):
                    continue
                if _usable_template(text):
                    texts.append((OWN_LINES.sub("", text), meta))
            if texts:
                common = Counter(text for text, _ in texts).most_common(1)[0][0]
                return next(meta for text, meta in texts if text == common).relative_to(project).as_posix()
        current = current.parent
    raise ExportError(f"There is no single sprite near {folder} to take import settings from; import one in Unity first, or name one with like.")


def sprite_meta(template: str, border: list | None = None) -> tuple[str, str]:
    """The template's settings under a new identity. Returns the GUID and the .meta text."""
    guid = uuid.uuid4().hex
    text = re.sub(r"^guid: [0-9a-f]{32}", f"guid: {guid}", template, count=1, flags=re.MULTILINE)
    text = re.sub(r"^(    spriteID: )\S+", lambda match: match[1] + uuid.uuid4().hex, text, flags=re.MULTILINE)
    return guid, with_border(text, border or [0, 0, 0, 0])


def with_border(text: str, border: list) -> str:
    left, top, right, bottom = (f"{float(value):g}" for value in border)
    return BORDER.sub(f"spriteBorder: {{x: {left}, y: {bottom}, z: {right}, w: {top}}}", text, count=1)


def folder_meta() -> str:
    return (f"fileFormatVersion: 2\nguid: {uuid.uuid4().hex}\nfolderAsset: yes\nDefaultImporter:\n  externalObjects: {{}}\n"
            "  userData: \n  assetBundleName: \n  assetBundleVariant: \n")
