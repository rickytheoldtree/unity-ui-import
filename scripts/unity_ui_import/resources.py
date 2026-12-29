"""Content-addressed images, separate from the identity of layout instances."""
from __future__ import annotations

import hashlib
import struct
from pathlib import Path

from PIL import Image


def pixel_digest(image: Image.Image) -> tuple[str, Image.Image]:
    """Content identity shared by export packages and Unity project indexes."""
    rgba = image.convert("RGBA")
    # The RGB of fully transparent pixels does not count; all other pixels are compared exactly.
    values = Image.new("RGBA", rgba.size)
    values.paste(rgba, mask=rgba.getchannel("A").point(lambda alpha: 255 if alpha else 0))
    return hashlib.sha256(struct.pack(">II", image.width, image.height) + values.tobytes()).hexdigest(), values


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
