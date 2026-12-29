"""Find project sprites that show the same picture as an exported one, even when size or transparent margin differ."""
from __future__ import annotations

import base64
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageStat

from .sheet import label_font

THUMB = 24
VISIBLE_ALPHA = 8
SOLID_ALPHA = 128
DETAIL = 256
# Pixels by which two bodies may be moved or stretched against each other before they are compared.
ALIGN = 2
MOVES = [(1, 0, 1, 0), (-1, 0, -1, 0), (0, 1, 0, 1), (0, -1, 0, -1), (1, 0, 0, 0), (-1, 0, 0, 0), (0, 1, 0, 0), (0, -1, 0, 0),
         (0, 0, 1, 0), (0, 0, -1, 0), (0, 0, 0, 1), (0, 0, 0, -1)]
# Error is relative to the picture's own opacity: 0 is identical, 1 is nothing in common.
COARSE_ERROR = 0.12
NEAR_ERROR = 0.06
SAME_ERROR = 0.03
# The worst of 8×8 areas: a changed digit or icon barely moves the average but stands out here.
SAME_LOCAL_ERROR = 0.12
# Reusing a sprite enlarged beyond this looks blurry.
MAX_ENLARGE = 1.1
REPORT_ENLARGE = 1.5


def _area(box) -> int:
    return (box[2] - box[0]) * (box[3] - box[1])


def body_box(image: Image.Image) -> tuple[tuple, tuple] | None:
    """Box of the picture's body and of everything visible.

    Exports of one design differ in how much faint shadow they keep, so pictures are aligned by their bodies. A
    picture that is mostly translucent has no separate body."""
    alpha = image.convert("RGBA").getchannel("A")
    visible, solid = (alpha.point(lambda value: 255 if value > limit else 0).getbbox() for limit in (VISIBLE_ALPHA, SOLID_ALPHA))
    if not visible:
        return None
    return (solid if solid and _area(solid) >= 0.6 * _area(visible) else visible), visible


def _premultiplied(image: Image.Image) -> Image.Image:
    # Colour under transparent pixels must not count. The RGBa bytes are viewed as RGBA so that ImageChops accepts them.
    image = image.convert("RGBA").convert("RGBa")
    return Image.frombytes("RGBA", image.size, image.tobytes())


def signature(image: Image.Image) -> dict | None:
    """Boxes and a thumbnail of the body; None for an image with nothing visible."""
    boxes = body_box(image)
    if not boxes:
        return None
    box, visible = boxes
    thumb = _premultiplied(image.convert("RGBA").crop(box)).resize((THUMB, THUMB), Image.Resampling.BOX)
    return {"body": list(box), "visible": list(visible), "thumb": base64.b64encode(thumb.tobytes()).decode("ascii")}


def _thumb(entry: dict) -> Image.Image:
    return Image.frombytes("RGBA", (THUMB, THUMB), base64.b64decode(entry["thumb"]))


def _errors(first: Image.Image, second: Image.Image) -> tuple[float, float]:
    """Average and worst-area difference of two premultiplied images of one size."""
    bands = ImageChops.difference(first, second).split()
    difference = bands[0]
    for band in bands[1:]:
        difference = ImageChops.lighter(difference, band)
    cover = ImageChops.lighter(first.getchannel("A"), second.getchannel("A"))
    total = ImageStat.Stat(cover).sum[0]
    if not total:
        return 1.0, 1.0
    opacity = ImageStat.Stat(cover, cover.point(lambda value: 255 if value else 0)).mean[0]
    worst = difference.resize((8, 8), Image.Resampling.BOX).getextrema()[1]
    return ImageStat.Stat(difference).sum[0] / total, worst / opacity


def box_size(box) -> tuple[int, int]:
    return box[2] - box[0], box[3] - box[1]


def same_proportions(first: tuple[int, int], second: tuple[int, int]) -> bool:
    """Whether one size is the other scaled evenly, allowing the pixel or two that cropping adds."""
    width, height = first[0] / second[0], first[1] / second[1]
    slack = max(0.05, 3 / min(*first, *second))
    return abs(width - height) <= slack * max(width, height)


def compare(first: Image.Image, second: Image.Image) -> tuple[float, float]:
    """Average and worst-area difference of two images' bodies at the smaller one's resolution."""
    images, boxes = [image.convert("RGBA") for image in (first, second)], [body_box(image)[0] for image in (first, second)]
    width, height = (min(box_size(box)[axis] for box in boxes) for axis in (0, 1))
    shrink = min(1, DETAIL / max(width, height))
    size = max(1, round(width * shrink)), max(1, round(height * shrink))
    # Room around the body, so that its box can be moved a little.
    images = [_premultiplied(image.crop((box[0] - ALIGN, box[1] - ALIGN, box[2] + ALIGN, box[3] + ALIGN))) for image, box in zip(images, boxes)]
    boxes = [(ALIGN, ALIGN, ALIGN + box_size(box)[0], ALIGN + box_size(box)[1]) for box in boxes]
    own = images[0].resize(size, Image.Resampling.BILINEAR, boxes[0])
    errors = _errors(own, images[1].resize(size, Image.Resampling.BILINEAR, boxes[1]))
    if not SAME_ERROR / 2 < errors[0] <= COARSE_ERROR:
        return errors
    # One drawing exported from two places lands on different fractions of a pixel, which alone changes every edge.
    small = tuple(max(1, side // 2) for side in size)
    target, box = own.resize(small, Image.Resampling.BOX), boxes[1]
    best, step = _errors(target, images[1].resize(small, Image.Resampling.BILINEAR, box))[0], 1.0
    while step >= 0.25:
        moves = [tuple(side + step * change for side, change in zip(box, move)) for move in MOVES]
        moves = [move for move in moves if all(abs(side - start) <= ALIGN for side, start in zip(move, boxes[1])) and move[0] < move[2] and move[1] < move[3]]
        error, move = min((_errors(target, images[1].resize(small, Image.Resampling.BILINEAR, move))[0], move) for move in moves)
        if error < best:
            best, box = error, move
        else:
            step /= 2
    return min(errors, _errors(own, images[1].resize(size, Image.Resampling.BILINEAR, box)))


def fit_rect(rect: dict, own: dict, other: dict, sliced: bool) -> dict:
    """Rect at which a differently sized project sprite covers the same place as the exported image drawn at rect.

    A nine-sliced sprite keeps its margins at their own size; any other is scaled whole."""
    (left, top, right, bottom), body = own["body"], other["body"]
    width, height = right - left, bottom - top
    scale = (1, 1) if sliced else tuple(a / b for a, b in zip((width, height), box_size(body)))
    before = body[0] * scale[0], body[1] * scale[1]
    after = (other["size"][0] - body[2]) * scale[0], (other["size"][1] - body[3]) * scale[1]
    values = (rect["x"] + left - before[0], rect["y"] + top - before[1], width + before[0] + after[0], height + before[1] + after[1])
    return {key: round(value, 2) for key, value in zip(("x", "y", "width", "height"), values)}


def _same_surroundings(first: dict, second: dict, scale: float) -> bool:
    """Whether shadow or glow reaches about equally far beyond both bodies."""
    size = box_size(first["body"])
    for side in range(4):
        reach = [abs(entry["body"][side] - entry["visible"][side]) for entry in (first, second)]
        if abs(reach[0] - reach[1] * scale) > max(5, 0.05 * size[side % 2]):
            return False
    return True


def find_matches(image: Image.Image, index: dict[str, dict], project: Path, limit: int = 3) -> list[dict]:
    """Project sprites that look like the image, best first.

    scale is the drawn size of the image relative to the project sprite; identical means nobody would see the
    difference, so importing the image would only add a duplicate."""
    own = signature(image)
    if own is None:
        return []
    size, thumb = box_size(own["body"]), _thumb(own)
    candidates = []
    for path, entry in index.items():
        if not entry["sprite"] or not entry.get("thumb") or not same_proportions(size, box_size(entry["body"])):
            continue
        error, _ = _errors(thumb, _thumb(entry))
        if error <= COARSE_ERROR:
            candidates.append((error, path))
    matches = []
    for _, path in sorted(candidates)[:limit * 4]:
        with Image.open(project / path) as other:
            error, local = compare(image, other)
        if error > NEAR_ERROR:
            continue
        other_size = box_size(index[path]["body"])
        scale = (size[0] * size[1] / (other_size[0] * other_size[1])) ** 0.5
        if scale > REPORT_ENLARGE:
            continue
        matches.append({"path": path, "similarity": round(1 - error, 4), "localDifference": round(local, 4),
                        "scale": round(scale, 3), "size": index[path]["size"],
                        "identical": error <= SAME_ERROR and local <= SAME_LOCAL_ERROR and scale <= MAX_ENLARGE
                                     and _same_surroundings(own, index[path], scale)})
    matches.sort(key=lambda match: (not match["identical"], -match["similarity"], match["path"]))
    return matches[:limit]


def comparison_sheet(rows: list[tuple[str, Image.Image, Path]], output: Path):
    """One labelled row per pair: new image, project sprite, and their difference where both have the same shape."""
    tile, label, gap = 220, 24, 8
    sheet = Image.new("RGB", (3 * (tile + gap) + gap, len(rows) * (tile + label) + gap), (118, 118, 140))
    draw = ImageDraw.Draw(sheet)
    font = label_font(13)
    for number, (text, new, path) in enumerate(rows):
        top = number * (tile + label)
        draw.text((gap, top + 4), text, fill=(255, 255, 255), font=font)
        with Image.open(path) as image:
            images = [new, image.convert("RGBA")]
        boxes = [body_box(image) for image in images]
        if all(boxes) and same_proportions(*(box_size(box[0]) for box in boxes)):
            parts = [_premultiplied(image.crop(box[0])).resize((tile, tile), Image.Resampling.BILINEAR) for image, box in zip(images, boxes)]
            difference = ImageChops.difference(*parts).convert("RGB")
            width, height = box_size(boxes[0][0])
            ratio = tile / max(width, height)
            difference = difference.resize((max(1, round(width * ratio)), max(1, round(height * ratio))))
            sheet.paste(difference, (gap + 2 * (tile + gap), top + label))
        for column, image in enumerate(images):
            ratio = min(tile / image.width, tile / image.height, 2)
            image = image.resize((max(1, round(image.width * ratio)), max(1, round(image.height * ratio))), Image.Resampling.LANCZOS)
            sheet.paste(image, (gap + column * (tile + gap), top + label), image)
    sheet.save(output)
