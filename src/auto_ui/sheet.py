"""Labelled contact sheet of a package's sprites, so a reviewer (or AI) can name many nodes from one image."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .package_io import ExportError, read_json, safe_file
from .project_plan import meaningless_name

TILE, LABEL, COLUMNS = 180, 34, 6


def contact_sheet(package: str | Path, output: str | Path, node_ids: list[str] | None = None,
                  unnamed: bool = False) -> dict:
    package = Path(package).resolve()
    layout = read_json(package / "layout.json")
    nodes = [node for node in layout["nodes"] if node.get("asset")]
    if node_ids:
        wanted = set(node_ids)
        unknown = wanted - {node["id"] for node in nodes}
        if unknown:
            raise ExportError(f"以下节点不存在或没有切图：{sorted(unknown)}")
        nodes = [node for node in nodes if node["id"] in wanted]
    elif unnamed:
        nodes = [node for node in nodes if node["name"] == node["id"] and meaningless_name(node.get("sourceName", ""))]
    if not nodes:
        raise ExportError("没有需要展示的切图。")
    rows = (len(nodes) + COLUMNS - 1) // COLUMNS
    sheet = Image.new("RGB", (COLUMNS * TILE, rows * (TILE + LABEL)), (255, 255, 255))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=14)
    for index, node in enumerate(nodes):
        x, y = (index % COLUMNS) * TILE, (index // COLUMNS) * (TILE + LABEL)
        # Checkerboard shows transparency, so white or pale sprites stay visible.
        for cy in range(0, TILE, 12):
            for cx in range(0, TILE, 12):
                shade = 205 if (cx + cy) // 12 % 2 else 235
                draw.rectangle((x + cx, y + cy, x + cx + 11, y + cy + 11), fill=(shade, shade, shade))
        with Image.open(safe_file(package, node["asset"])) as image:
            image = image.convert("RGBA")
            image.thumbnail((TILE - 8, TILE - 8))
            sheet.paste(image, (x + (TILE - image.width) // 2, y + (TILE - image.height) // 2), image)
        rect = node["rect"]
        draw.text((x + 4, y + TILE + 2), node["id"], fill=(0, 0, 0), font=font)
        draw.text((x + 4, y + TILE + 18), f"{int(rect['width'])}x{int(rect['height'])}", fill=(110, 110, 110), font=font)
        draw.rectangle((x, y, x + TILE - 1, y + TILE + LABEL - 1), outline=(200, 200, 200))
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output)
    return {"output": str(output), "count": len(nodes), "nodes": [node["id"] for node in nodes]}
