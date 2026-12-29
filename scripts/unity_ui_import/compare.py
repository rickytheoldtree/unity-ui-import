"""Compare a design with a screenshot of the game: where do they differ, and is it an offset or a different picture?"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageStat

from .package_io import ExportError
from .sheet import label_font

# Differences up to this (of 255) come from texture compression and anti-aliasing.
TOLERANCE = 24
CELL = 24


def _area(value: str | None, image: Image.Image) -> Image.Image:
    if not value:
        return image
    try:
        x, y, width, height = (round(float(part)) for part in value.split(","))
    except ValueError as exc:
        raise ExportError("A region has the form x,y,width,height.") from exc
    if width <= 0 or height <= 0 or x < 0 or y < 0 or x + width > image.width or y + height > image.height:
        raise ExportError(f"Region {value} reaches outside the image, {image.width}×{image.height}.")
    return image.crop((x, y, x + width, y + height))


def _difference(first: Image.Image, second: Image.Image) -> Image.Image:
    bands = ImageChops.difference(first, second).split()
    return ImageChops.lighter(ImageChops.lighter(bands[0], bands[1]), bands[2])


def _error(first: Image.Image, second: Image.Image, dx: int, dy: int) -> float:
    """Mean difference when the shot is moved by dx, dy, over the part both still cover."""
    width, height = first.width - abs(dx), first.height - abs(dy)
    left = first.crop((max(0, dx), max(0, dy), max(0, dx) + width, max(0, dy) + height))
    right = second.crop((max(0, -dx), max(0, -dy), max(0, -dx) + width, max(0, -dy) + height))
    return ImageStat.Stat(_difference(left, right)).mean[0]


def _offset(design: Image.Image, shot: Image.Image, reach: int = 24) -> tuple[int, int]:
    """Shift of the shot that matches the design best: searched on a small copy, then doubled and refined."""
    shrink = 1
    while max(design.size) / shrink > 160:
        shrink *= 2
    steps, middle, best = min(reach // shrink + 1, min(design.size) // shrink // 4), (0, 0), (0, 0)
    while shrink:
        small = [image.resize((max(1, image.width // shrink), max(1, image.height // shrink)), Image.Resampling.BOX) for image in (design, shot)]
        limit = min(small[0].size) // 3
        tried = {(middle[0] + dx, middle[1] + dy) for dx in range(-steps, steps + 1) for dy in range(-steps, steps + 1)} | {(0, 0)}
        best = min((_error(*small, dx, dy), abs(dx) + abs(dy), dx, dy) for dx, dy in tried if abs(dx) <= limit and abs(dy) <= limit)[2:]
        middle, steps, shrink = (best[0] * 2, best[1] * 2), 1, shrink // 2
    return best


def _regions(mask: Image.Image) -> list[tuple[int, int, int, int]]:
    """Boxes around connected areas of difference, largest first."""
    columns, rows = -(-mask.width // CELL), -(-mask.height // CELL)
    padded = Image.new("L", (columns * CELL, rows * CELL))
    padded.paste(mask)
    # A cell counts when a visible part of it differs, so single stray pixels do not.
    values = padded.resize((columns, rows), Image.Resampling.BOX).tobytes()
    left = {number for number, value in enumerate(values) if value > 255 * 0.06}
    boxes = []
    while left:
        stack, cells = [left.pop()], []
        while stack:
            cell = stack.pop()
            cells.append(cell)
            x, y = cell % columns, cell // columns
            near = {(y + dy) * columns + x + dx for dy in (-1, 0, 1) for dx in (-1, 0, 1) if 0 <= x + dx < columns and 0 <= y + dy < rows}
            stack += near & left
            left -= near
        xs, ys = [cell % columns for cell in cells], [cell // columns for cell in cells]
        boxes.append((len(cells), (min(xs) * CELL, min(ys) * CELL, min(mask.width, (max(xs) + 1) * CELL), min(mask.height, (max(ys) + 1) * CELL))))
    return [box for _, box in sorted(boxes, reverse=True)]


def compare_images(design_path: str | Path, shot_path: str | Path, output: str | Path, design_area: str | None = None,
                   shot_area: str | None = None) -> dict:
    images = []
    for path, area in ((design_path, design_area), (shot_path, shot_area)):
        with Image.open(path) as image:
            background = Image.new("RGBA", image.size, (40, 47, 60, 255))
            background.alpha_composite(image.convert("RGBA"))
        images.append(_area(area, background.convert("RGB")))
    design, shot = images
    result = {"designSize": list(design.size), "shotSize": list(shot.size)}
    if design.width * shot.height and abs(design.width / design.height - shot.width / shot.height) > 0.02 * design.width / design.height:
        raise ExportError(f"The two images have different aspect ratios ({design.width}×{design.height} and {shot.width}×{shot.height}). "
                          "Set the matching regions with --design-area and --shot-area.")
    if shot.size != design.size:
        result["shotScaled"] = round(design.width / shot.width, 4)
        # Resampling alone changes every edge; softening both keeps that from counting as a difference.
        soften = ImageFilter.GaussianBlur(1.2)
        design, shot = design.filter(soften), shot.resize(design.size, Image.Resampling.LANCZOS).filter(soften)
    dx, dy = _offset(design, shot)
    if (dx, dy) != (0, 0):
        result["shifted"] = [-dx, -dy]
    difference = _difference(design, shot)
    mask = difference.point(lambda value: 255 if value > TOLERANCE else 0)
    result["different"] = f"{ImageStat.Stat(mask).mean[0] / 255:.2%}"
    regions = _regions(mask)
    result["regionCount"] = len(regions)
    result["regions"] = []
    for box in regions[:12]:
        part, other = design.crop(box), shot.crop(box)
        entry = {"rect": [box[0], box[1], box[2] - box[0], box[3] - box[1]], "different": f"{ImageStat.Stat(mask.crop(box)).mean[0] / 255:.0%}"}
        if min(part.size) >= 2 * CELL:
            # The same picture a few pixels away is a layout error, not a different picture.
            shift = _offset(part, other, 16)
            before, after = _error(part, other, 0, 0), _error(part, other, *shift)
            if shift != (0, 0) and after < before * 0.5:
                entry["shifted"] = [-shift[0], -shift[1]]
        result["regions"].append(entry)
    height = min(1400, design.height)
    width = max(1, round(design.width * height / design.height))
    sheet = Image.new("RGB", (3 * width + 20, height), (118, 118, 140))
    marked = difference.point(lambda value: min(255, value * 3)).convert("RGB")
    draw = ImageDraw.Draw(marked)
    font = label_font(max(14, design.width // 40))
    for number, box in enumerate(regions[:12]):
        draw.rectangle((box[0], box[1], box[2] - 1, box[3] - 1), outline=(255, 80, 80), width=max(2, design.width // 400))
        draw.text((box[0] + 4, box[1] + 2), str(number + 1), fill=(255, 220, 0), font=font)
    for column, image in enumerate((design, shot, marked)):
        sheet.paste(image.resize((width, height), Image.Resampling.LANCZOS), (column * (width + 10), 0))
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output)
    result["sheet"] = str(output)
    return result
