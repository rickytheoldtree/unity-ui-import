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
                        notes.append(f"{image.n_frames} 帧，只会取第一帧")
                    if alpha.getextrema()[0] == 255:
                        notes.append("不透明")
                    elif box is None:
                        notes.append("全透明")
                    elif box != (0, 0, *image.size):
                        notes.append(f"有透明边，内容 {box[2] - box[0]}×{box[3] - box[1]}")
                    lines.append(f"{name}  {image.width}×{image.height}  [{'；'.join(notes)}]")
            except (OSError, ValueError) as exc:
                others.append(f"{name}（无法读取：{exc}）")
    head = f"{Path(source).name}：{len(lines)} 张图片。"
    return "\n".join([head, *lines, *(["其他文件：" + "、".join(others)] if others else [])])
