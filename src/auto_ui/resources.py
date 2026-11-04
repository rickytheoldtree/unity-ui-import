"""Content-addressed images, separate from the identity of layout instances."""
from __future__ import annotations

import hashlib
import struct
from pathlib import Path

from PIL import Image


def pixel_digest(image: Image.Image) -> tuple[str, Image.Image]:
    """Content identity shared by export packages and Unity project indexes."""
    rgba = image.convert("RGBA")
    # 完全透明像素的 RGB 不参与身份；半透明像素仍逐通道精确比较。
    values = Image.new("RGBA", rgba.size)
    values.paste(rgba, mask=rgba.getchannel("A").point(lambda alpha: 255 if alpha else 0))
    return hashlib.sha256(struct.pack(">II", image.width, image.height) + values.tobytes()).hexdigest(), values


def perceptual_hash(image: Image.Image) -> str:
    """64-bit difference hash over the image composited on mid gray; only for reporting near matches."""
    flat = Image.new("RGBA", image.size, (128, 128, 128, 255))
    flat.alpha_composite(image.convert("RGBA"))
    gray = flat.convert("L").resize((9, 8), Image.Resampling.LANCZOS).tobytes()
    bits = [gray[row * 9 + column + 1] > gray[row * 9 + column] for row in range(8) for column in range(8)]
    return "%016x" % int("".join("1" if bit else "0" for bit in bits), 2)


class ResourceStore:
    def __init__(self, directory: Path):
        self.directory = directory
        self.assets: dict[str, dict] = {}

    def add(self, image: Image.Image, node_id: str) -> dict:
        digest, values = pixel_digest(image)
        resource_id = "r_" + digest
        if resource_id not in self.assets:
            filename = "sprites/img_" + resource_id + ".png"
            (self.directory / "sprites").mkdir(parents=True, exist_ok=True)
            values.save(self.directory / filename)
            self.assets[resource_id] = {"id": resource_id, "file": filename, "width": image.width,
                                        "height": image.height, "contentSha256": digest, "nodeIds": []}
        resource = self.assets[resource_id]
        resource["nodeIds"].append(node_id)
        return resource

    def records(self) -> list[dict]:
        return [{**asset, "usageCount": len(asset["nodeIds"])} for asset in self.assets.values()]
