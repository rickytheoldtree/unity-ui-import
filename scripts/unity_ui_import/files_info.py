"""List what a folder, zip or image holds."""
from __future__ import annotations

from pathlib import Path

from PIL import Image

from .sources import IMAGES, list_files, open_files


def describe_files(source: str | Path) -> str:
    lines, others = [], []
    with open_files(source) as root:
        for path in list_files(root, source):
            name = path.relative_to(root).as_posix()
            if path.suffix.lower() not in IMAGES:
                others.append(name)
                continue
            try:
                with Image.open(path) as image:
                    alpha = image.convert("RGBA").getchannel("A")
                    box = alpha.getbbox()
                    notes = [image.format]
                    if getattr(image, "n_frames", 1) > 1:
                        notes.append(f"{image.n_frames} frames, only the first is used")
                    if alpha.getextrema()[0] == 255:
                        notes.append("opaque")
                    elif box is None:
                        notes.append("fully transparent")
                    elif box != (0, 0, *image.size):
                        notes.append(f"transparent edges, content {box[2] - box[0]}×{box[3] - box[1]}")
                    lines.append(f"{name}  {image.width}×{image.height}  [{'; '.join(notes)}]")
            except (OSError, ValueError) as exc:
                others.append(f"{name} (unreadable: {exc})")
    head = f"{Path(source).name}: {len(lines)} images."
    return "\n".join([head, *lines, *(["Other files: " + ", ".join(others)] if others else [])])
