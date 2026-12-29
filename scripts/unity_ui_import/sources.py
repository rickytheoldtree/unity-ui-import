"""What was handed over: a PSD, an H5 page, loose images (file, folder or zip) or a finished export package."""
from __future__ import annotations

import contextlib
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from .package_io import ExportError

IMAGES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tga", ".gif"}


def kind_of(source: str | Path) -> str:
    source = Path(source)
    if not source.exists():
        raise ExportError(f"File not found: {source}")
    if source.name == "layout.json" or (source / "layout.json").is_file():
        return "package"
    suffix = source.suffix.lower()
    if suffix in (".psd", ".psb"):
        return "psd"
    if suffix in (".html", ".htm"):
        return "h5"
    if source.is_dir() or suffix == ".zip" or suffix in IMAGES:
        return "files"
    raise ExportError(f"Unsupported file type: {source.name}. PSD/PSB, HTML, images, folders and zips work.")


def _entry_name(info: zipfile.ZipInfo) -> str:
    # Chinese Windows tools store GBK names without the UTF-8 flag; zipfile then reads them as cp437.
    if not info.flag_bits & 0x800:
        with contextlib.suppress(UnicodeError):
            return info.filename.encode("cp437").decode("gbk")
    return info.filename


@contextlib.contextmanager
def open_files(source: str | Path):
    """Yield the folder holding the files, unpacking a zip into a temporary one."""
    source = Path(source).resolve()
    if source.is_dir():
        yield source
    elif source.suffix.lower() != ".zip":
        yield source.parent
    else:
        with tempfile.TemporaryDirectory(prefix="ui-import-zip-") as temp:
            root = Path(temp).resolve()
            try:
                with zipfile.ZipFile(source) as archive:
                    if sum(info.file_size for info in archive.infolist()) > 4 * 1024 ** 3:
                        raise ExportError("The zip is larger than 4 GB when unpacked; split it.")
                    for info in archive.infolist():
                        name = _entry_name(info).replace("\\", "/")
                        target = (root / name).resolve()
                        if info.is_dir() or not target.is_relative_to(root):
                            continue
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(archive.read(info))
            except (zipfile.BadZipFile, RuntimeError) as exc:
                raise ExportError(f"Could not unpack {source.name}: {exc}") from exc
            yield root


def list_files(root: Path, source: str | Path) -> list[Path]:
    source = Path(source).resolve()
    if source.is_file() and source.suffix.lower() != ".zip":
        return [source]
    return sorted(path for path in root.rglob("*") if path.is_file()
                  and not any(part.startswith((".", "__MACOSX")) for part in path.relative_to(root).parts))


def image_id(path: Path, root: Path) -> str:
    return PurePosixPath(path.relative_to(root)).with_suffix("").as_posix()
