"""Turn a recording of an H5 page into named pictures and one motion track per picture."""
from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import json
import math
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

from .naming import file_name, meaningless_name
from .resources import ResourceStore

FPS = 60
# More different cut-outs of one picture than this are a warped mesh, not a sprite sheet.
MAX_CELLS = 64
# Class names that say what an element is for the page, not what it shows.
GENERIC = {"layer", "img", "image", "sprite", "icon", "canvas", "texture"}
CHANNELS = ("x", "y", "scaleX", "scaleY", "rotation", "alpha", "cell")
DIGITS = {"x": 2, "y": 2, "scaleX": 4, "scaleY": 4, "rotation": 2, "alpha": 3, "cell": 0}


def pose(center, u, v, part_size) -> list[float]:
    """Centre, scale relative to the exported picture, and rotation in degrees, clockwise as on screen."""
    width, height = math.hypot(*u), math.hypot(*v)
    if u[0] * v[1] - u[1] * v[0] < 0:
        height = -height
    return [center[0], center[1], width / max(1, part_size[0]), height / max(1, part_size[1]), math.degrees(math.atan2(u[1], u[0]))]


def _skewed(u, v) -> bool:
    lengths = math.hypot(*u) * math.hypot(*v)
    return lengths > 0 and abs(u[0] * v[0] + u[1] * v[1]) / lengths > 0.02


def channels(poses: list[list[float] | None], cells: int = 1) -> dict:
    """One value where a channel never changes, else one per frame; null while the picture is not shown."""
    result, turn, last, rows = {}, 0.0, None, []
    for entry in poses:
        if entry is not None:
            entry = list(entry)
            if last is not None:
                turn += -360 if entry[4] - last > 180 else 360 if entry[4] - last < -180 else 0
            last = entry[4]
            entry[4] += turn
        rows.append(entry)
    shown = [number for number, row in enumerate(rows) if row is not None]
    for index, name in enumerate(CHANNELS):
        if name == "cell" and cells < 2:
            continue
        present = [rows[number][index] for number in shown]
        steady = max(present) - min(present) <= {"x": 0.05, "y": 0.05, "rotation": 0.05}.get(name, 0.002)
        result[name] = round(present[0], DIGITS[name]) if steady else [round(row[index], DIGITS[name]) if row is not None else None for row in rows]
    if len(shown) < len(rows):
        result["shownMs"] = [round(shown[0] * 1000 / FPS), round(shown[-1] * 1000 / FPS)]
    return result


def loop_ms(track: dict) -> int | None:
    """Time after which every channel repeats, if it does within half the recording."""
    moving = [track[name] for name in CHANNELS if isinstance(track.get(name), list)]
    if not moving or "shownMs" in track:
        return None
    data = np.array(moving, dtype=float)
    spread = data.max(axis=1) - data.min(axis=1)
    for period in range(6, data.shape[1] // 2):
        if np.all(np.abs(data[:, period:] - data[:, :-period]).max(axis=1) <= np.maximum(0.03 * spread, 0.02)):
            return round(period * 1000 / FPS)
    return None


def ranges(track: dict) -> dict | None:
    """What one track does, without its frames: the lowest and highest value of each channel that changes."""
    moving = {}
    for name in CHANNELS:
        if isinstance(track.get(name), list):
            values = [value for value in track[name] if value is not None]
            moving[name] = [min(values), max(values)]
    if not moving and "shownMs" not in track:
        return None
    return {**{key: track[key] for key in ("part", "image", "name", "space", "copy", "blend", "loopMs", "shownMs") if key in track}, **moving}


class Builder:
    """ask(document, expression) queries the recorder that is still running in the page."""

    def __init__(self, ask, summaries: dict[int, dict], frames: list[dict], origins: dict[int, list[float]],
                 embedded: dict[str, dict], staging: Path, size: tuple[int, int]):
        self.ask, self.summaries, self.frames, self.origins, self.embedded = ask, summaries, frames, origins, embedded
        self.resources = ResourceStore(staging)
        self.nodes: list[dict] = []
        self.parts: dict[tuple, dict | None] = {}
        self.placed: dict[str, tuple[float, float]] = {}
        self.used: set[str] = set()
        self.names: Counter = Counter()
        self.blends: set[str] = set()
        self.work: list[str] = []
        self.motion = {"fps": FPS, "frames": len(frames),
                       "note": "The origin is at the top left, y goes down; x and y are the centre of the image, scale is relative to the exported image size, rotation is in degrees clockwise. "
                               "A channel with a single value never changes, a list has one value per frame, null means not shown. Tracks in one space are ordered by z from back to front; "
                               "a space with onPage is a canvas on the page, and its z compares with the tracks in page.",
                       "spaces": {"page": {"size": list(size)}}, "tracks": [], "particles": [], "meshes": [], "cssAnimations": [], "texts": []}

    # --- pictures ---
    def _add(self, key: tuple, data: bytes | None, hints: list[str], redraw=None, note: str = "") -> dict | None:
        """Register a picture. redraw returns the browser's own pixels, for vector files no image library reads."""
        if key in self.parts:
            return self.parts[key]
        image, content = None, hashlib.sha1(data).hexdigest() if data else ""
        for source in (lambda: data, redraw):
            if image is None and source and (raw := source()):
                with contextlib.suppress(OSError, ValueError), Image.open(io.BytesIO(raw)) as opened:
                    image = opened.convert("RGBA")
        self.parts[key] = None
        if content in self.embedded:
            self.used.add(content)
            hints = [self.embedded[content]["name"], *hints]
        if image is None or not image.getchannel("A").getbbox():
            return None
        name = next((file_name(hint) for hint in hints if hint and not meaningless_name(hint)), "")
        if name:
            self.names[name] += 1
            name += f"_{self.names[name]}" if self.names[name] > 1 else ""
        node_id = f"p{len(self.nodes) + 1:02d}"
        resource = self.resources.add(image, node_id)
        node = {"id": node_id, "parentId": "", "name": name or node_id, "sourceName": name or node_id, "kind": "image", "asset": resource["file"],
                "assetId": resource["id"], "rect": {"x": 0, "y": 0, "width": image.width, "height": image.height}, "nativeSize": list(image.size),
                "border": [0, 0, 0, 0], **({"note": note} if note else {})}
        self.nodes.append(node)
        self.parts[key] = node
        return node

    @staticmethod
    def _hints(item: dict) -> list[str]:
        words = [word for word in item.get("class", "").split() if word.lower() not in GENERIC]
        return [item.get("alt", ""), item.get("id", ""), "_".join(words)]

    def _picture(self, document: int, number: int) -> dict | None:
        """The picture behind a canvas draw or an <img>."""
        if (document, number) not in self.parts:
            data = self.ask(document, f"picture({number})")
            self._add((document, number), base64.b64decode(data) if data else None, self._hints(self.summaries[document]["things"][number]),
                      lambda: base64.b64decode(self.ask(document, f"canvas({number})") or ""))
        return self.parts[(document, number)]

    def _place(self, node: dict, space: str, z: float, at: list[float]):
        """Position in the layout: where the picture first shows, in page pixels."""
        info = self.motion["spaces"][space]
        if node["id"] in self.placed or space != "page" and "onPage" not in info:
            return
        x, y, width, height = at[0], at[1], abs(at[2]) * node["nativeSize"][0], abs(at[3]) * node["nativeSize"][1]
        if space != "page":
            left, top, shown_width, shown_height = info["onPage"]
            sx, sy = shown_width / max(1, info["size"][0]), shown_height / max(1, info["size"][1])
            x, y, width, height = left + x * sx, top + y * sy, width * sx, height * sy
        node["rect"] = {"x": round(x - width / 2, 2), "y": round(y - height / 2, 2), "width": round(width, 2), "height": round(height, 2)}
        self.placed[node["id"]] = (z, 0) if space == "page" else (info["z"], z)

    # --- motion ---
    def build(self, unexplained: dict[tuple[int, int], list[float]]) -> dict:
        """unexplained: per canvas, how much of it its picture draws failed to reproduce at each reference frame."""
        canvases = []
        for order, (document, summary) in enumerate(self.summaries.items()):
            targets = {draw[0] for frame in self.frames for draw in frame.get(document, {}).get("draws", [])}
            targets |= {number for number, item in enumerate(summary["things"]) if item["codeDrawn"]}
            for target in targets:
                self._space(document, f"d{order}_c{target}", target)
            self._canvas_tracks(document, order, targets)
            self._layer_tracks(document, targets)
            self._css_animations(document)
            self.motion["texts"] += summary["texts"]
            for number, item in enumerate(summary["things"]):
                if item.get("texture"):
                    self._picture(document, number)
            if summary["webgl"]:
                self.work.append("Uses WebGL: textures were extracted where possible, but motion and shading cannot be; rebuild them from the reference frames.")
            for target in sorted(targets):
                item = summary["things"][target]
                missing = max(unexplained.get((document, target), [1 if item["codeDrawn"] else 0]))
                name, shown = f"d{order}_c{target}", item.get("layer") is not None
                canvases.append({"id": name, "size": item["size"], "onPage": shown, "notFromPictures": f"{missing:.1%}",
                                 **({"codeDrawn": item["codeDrawn"]} if item["codeDrawn"] else {})})
                if shown and missing > 0.03:
                    self.work.append(f"Up to {missing:.0%} of canvas {name} is more than plain images: shapes drawn by code, text, dimming or masking. Rebuild it in Unity from the reference frames, or export an image sequence with --sequence.")
        self.motion["tracks"].sort(key=lambda track: (track["space"], track["z"]))
        self.nodes.sort(key=lambda node: self.placed.get(node["id"], (math.inf, 0)))
        if any("image" in track for track in self.motion["tracks"]):
            self.work.append("Some content is drawn to an intermediate canvas first and then drawn as a whole (the track has image instead of part): add the position of that canvas to the motion inside it.")
        blends = sorted(self.blends - {"source-over", "normal"})
        # These cut one picture by another instead of adding light.
        cuts = [blend for blend in blends if blend.startswith(("source-", "destination-", "copy", "xor"))]
        if cuts:
            self.work.append(f"Some images are used as masks ({', '.join(cuts)}): use a Mask in Unity, or bake the masked result into an image.")
        if len(cuts) < len(blends):
            self.work.append(f"Uses the blend modes {', '.join(blend for blend in blends if blend not in cuts)}: Unity needs a matching material.")
        if self.motion["meshes"]:
            self.work.append("Some images are cut into many small deformed pieces (see meshes): this needs mesh deformation or bones, the tracks cannot be copied as they are.")
        if any(track.get("skewed") for track in self.motion["tracks"]):
            self.work.append("Some tracks are skewed: position, rotation and scale cannot express that in Unity; use mesh deformation or an approximation.")
        for key, entry in self.embedded.items():
            if key not in self.used:
                self._add(("unused", key), entry["data"], [entry["name"]], note="never appears directly in the recording: it may not have been played, or the page turned it into another image first")
        moving = [entry for entry in map(ranges, self.motion["tracks"]) if entry]
        return {"imageNodeCount": len(self.nodes), "spriteCount": len(self.resources.assets), "canvases": canvases,
                "images": [{"id": node["id"], "name": node["name"], "size": node["nativeSize"], **({"note": node["note"]} if "note" in node else {})}
                           for node in self.nodes],
                "motion": {key: len(self.motion[key]) for key in ("tracks", "particles", "meshes", "cssAnimations")}, "moving": moving,
                "needsWork": list(dict.fromkeys(self.work))}

    def _layer(self, document: int, number: int) -> list[list | None]:
        """Placement of one page element in every frame."""
        left, top, sx, sy = self.origins[document]
        result = []
        for frame in self.frames:
            layers = frame.get(document, {}).get("layers", [])
            place = layers[number] if len(layers) > number else None
            result.append([left + place[0] * sx, top + place[1] * sy, place[2] * sx, place[3] * sy, *place[4:]] if place else None)
        return result

    def _depth(self, document: int, element: int) -> int:
        """Back-to-front position among everything on the page; a frame's content counts as above the page around it."""
        return list(self.summaries).index(document) * 1000 + self.summaries[document]["elements"][element]["z"]

    def _space(self, document: int, name: str, target: int):
        item = self.summaries[document]["things"][target]
        space = {"size": item["size"]}
        place = next((place for place in self._layer(document, item["layer"]) if place), None) if item.get("layer") is not None else None
        if place:
            x, y, width, height, a, b, c, d, _ = place
            width, height = width * math.hypot(a, b), height * math.hypot(c, d)
            space["onPage"] = [round(x - width / 2, 2), round(y - height / 2, 2), round(width, 2), round(height, 2)]
            space["z"] = self._depth(document, item["layer"])
        self.motion["spaces"][name] = space

    def _canvas_tracks(self, document: int, order: int, targets: set[int]):
        uses: dict[tuple[int, int], list[list]] = {}
        for number, frame in enumerate(self.frames):
            for depth, draw in enumerate(frame.get(document, {}).get("draws", [])):
                # A single number marks that the canvas was cleared.
                if len(draw) > 1:
                    uses.setdefault((draw[0], draw[1]), [[] for _ in self.frames])[number].append((depth, draw))
        tracks = []
        for (target, source), shown in uses.items():
            space, draws = f"d{order}_c{target}", [draw for frame in shown for _, draw in frame]
            self.blends |= {draw[6] for draw in draws}
            if source in targets:
                node, common = None, {"image": f"d{order}_c{source}"}
            else:
                node = self._picture(document, source)
                if node is None:
                    continue
                common = {"part": node["id"], "name": node["name"]}
            common |= {"space": space, "z": round(float(np.mean([depth for frame in shown for depth, _ in frame])), 1)}
            blend = sorted({draw[6] for draw in draws} - {"source-over"})
            if blend:
                common["blend"] = blend[0] if len(blend) == 1 else blend
            for index, label in ((7, "clipped"), (8, "filtered")):
                if any(draw[index] for draw in draws):
                    common[label] = True
            cells = sorted({tuple(round(value, 1) for value in draw[2]) for draw in draws})
            counts = [len(frame) for frame in shown if frame]
            if len(cells) > MAX_CELLS:
                self.motion["meshes"].append({**common, "piecesPerFrame": [min(counts), max(counts)]})
                continue
            lookup = {cell: index for index, cell in enumerate(cells)}
            if len(cells) > 1 or cells[0] != (0, 0, *(round(float(side), 1) for side in self.summaries[document]["things"][source]["size"])):
                common["cells"] = [list(cell) for cell in cells]
            poses = []
            for frame in shown:
                row = []
                for _, draw in frame:
                    cut, (x, y, width, height), (a, b, c, d, e, f) = draw[2:5]
                    u, v = (a * width, b * width), (c * height, d * height)
                    if _skewed(u, v):
                        common["skewed"] = True
                    center = a * x + c * y + e + (u[0] + v[0]) / 2, b * x + d * y + f + (u[1] + v[1]) / 2
                    row.append([*pose(center, u, v, cut[2:]), draw[5], lookup[tuple(round(value, 1) for value in cut)]])
                poses.append(row)
            if node:
                self._place(node, space, common["z"], next(row for row in poses if row)[0])
            if min(counts) != max(counts) and max(counts) > 3 or max(counts) > 64:
                self.motion["particles"].append({**common, "count": [min(counts), max(counts)], "columns": list(CHANNELS[:6]), "perFrame": [
                    [[round(value, DIGITS[name]) for name, value in zip(CHANNELS, entry[:6])] for entry in row] for row in poses]})
                continue
            for copy in range(max(counts)):
                track = channels([row[copy] if len(row) > copy else None for row in poses], len(cells))
                loop = loop_ms(track)
                tracks.append({**common, **({"copy": copy + 1} if max(counts) > 1 else {}), **({"loopMs": loop} if loop else {}), **track})
        self.motion["tracks"] += tracks

    def _layer_tracks(self, document: int, targets: set[int]):
        for number, element in enumerate(self.summaries[document]["elements"]):
            places = self._layer(document, number)
            if element["thing"] in targets or not any(places) or element["thing"] is None and "background" not in element:
                continue
            if element["thing"] is not None:
                node = self._picture(document, element["thing"])
            else:
                data = self.ask(document, f"background({number})")
                node = self._add((document, "background", number), base64.b64decode(data) if data else None, self._hints(element))
            if node is None:
                continue
            poses = []
            for place in places:
                if place:
                    x, y, width, height, a, b, c, d, opacity = place
                    poses.append([*pose((x, y), (a * width, b * width), (c * height, d * height), node["nativeSize"]), opacity])
                else:
                    poses.append(None)
            self._place(node, "page", self._depth(document, number), next(entry for entry in poses if entry))
            track = channels(poses)
            loop = loop_ms(track)
            self.blends.add(element["blend"])
            self.motion["tracks"].append({"part": node["id"], "name": node["name"], "space": "page", "z": self._depth(document, number),
                                          **({"blend": element["blend"]} if element["blend"] != "normal" else {}),
                                          **({"background": True} if element["thing"] is None else {}), **({"loopMs": loop} if loop else {}), **track})

    def _css_animations(self, document: int):
        summary = self.summaries[document]
        for entry in summary["css"]:
            element = summary["elements"][entry["layer"]] if entry["layer"] is not None else {}
            part = self.parts.get((document, element.get("thing"))) or self.parts.get((document, "background", entry["layer"]))
            label = " ".join(filter(None, (element.get("tag"), element.get("id") and "#" + element["id"], element.get("class"))))
            self.motion["cssAnimations"].append({**({"part": part["id"], "partName": part["name"]} if part else {}), "element": label,
                                                 **{key: entry[key] for key in ("name", "at", "timing", "keyframes")}})


def write_motion(path: Path, motion: dict):
    """One line per track, so a single one can be found and read without loading the whole recording."""
    def compact(value):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    fields = [f'"{key}":[\n' + ",\n".join(compact(item) for item in value) + "\n]" if isinstance(value, list) and value else f'"{key}":{compact(value)}'
              for key, value in motion.items()]
    path.write_text("{" + ",\n".join(fields) + "}\n", encoding="utf-8")
