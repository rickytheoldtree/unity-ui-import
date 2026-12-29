"""Take an H5 demo apart: its pictures, where and how they move, and reference frames at fixed times.

The page runs in a real browser on a clock this module steps, so every run shows the same frames. Pictures drawn on a
canvas or placed as elements are recovered with their motion; whatever code paints itself is only measured and reported."""
from __future__ import annotations

import base64
import contextlib
import functools
import hashlib
import http.server
import io
import json
import re
import threading
import time
import urllib.parse
import uuid
from pathlib import Path
from typing import Callable

from PIL import Image

from . import __version__
from .browser import open_page
from .h5_motion import FPS, Builder, write_motion
from .package_io import ExportError, file_sha256, output_state, staging_folder, write_json

EMBEDDED = re.compile(r"data:image/([\w.+-]+);base64,([A-Za-z0-9+/=]+)")
KEY = re.compile(r"([A-Za-z_$][\w$-]*)(?:\\?[\"'`])?\s*[:=]\s*(?:url\()?(?:\\?[\"'`]|&quot;|&#39;)?$")
GENERIC = {"src", "href", "url", "data", "image", "img", "srcset", "content", "b64", "base64", "uri", "png", "jpg", "jpeg", "webp", "gif", "svg"}


def _embedded(text: str) -> dict[str, dict]:
    """Every picture written into the page, by content, with the variable or key it is stored under."""
    found = {}
    for match in EMBEDDED.finditer(text):
        try:
            data = base64.b64decode(match[2] + "=" * (-len(match[2]) % 4))
        except ValueError:
            continue
        key = KEY.search(text[max(0, match.start() - 80):match.start()])
        name = key[1] if key and key[1].lower() not in GENERIC else ""
        entry = found.setdefault(hashlib.sha1(data).hexdigest(), {"data": data, "type": match[1], "name": name})
        entry["name"] = entry["name"] or name
    return found


def describe_h5(source: str | Path) -> str:
    source = Path(source)
    text = source.read_text(encoding="utf-8", errors="replace")
    code = EMBEDDED.sub("data:", text)
    title = re.search(r"<title>(.*?)</title>", code, re.DOTALL)
    lines = [f"{source.name}: {title[1].strip() if title else 'no title'}, {len(code) // 1024} KB of code."]
    for number, entry in enumerate(_embedded(text).values(), 1):
        try:
            with Image.open(io.BytesIO(entry["data"])) as image:
                size = f"{image.width}×{image.height}"
        except OSError:
            size = "unreadable"
        lines.append(f"embedded image {number}: {entry['name'] or '(unnamed)'}  {size}  {entry['type']}")
    features = [label for pattern, label in (("drawImage", "images drawn on canvas"), (r"webgl|three|pixi", "WebGL"), ("@keyframes", "CSS keyframes"),
                                             (r"\.animate\(", "Web Animations"), ("<iframe", "embedded page"), (r"addEventListener|onclick", "interaction"),
                                             ("lottie|bodymovin", "Lottie")) if re.search(pattern, code, re.IGNORECASE)]
    lines.append("Uses: " + (", ".join(features) or "no animation recognized"))
    buttons = []
    for attributes, content in re.findall(r"<button\b([^>]*)>(.*?)</button>", code, re.DOTALL):
        own, label = re.search(r"""\bid=["']?([\w-]+)""", attributes), " ".join(re.sub(r"<[^>]*>", " ", content).split())
        if own or label:
            buttons.append(" ".join(filter(None, (own and "#" + own[1], label))))
    if buttons:
        lines.append("Buttons: " + ", ".join(buttons[:20]))
    links = sorted(set(re.findall(r"""(?:src|href)=["'](https?://[^"']+)""", code)))
    if links:
        lines.append("External files: " + ", ".join(links[:10]))
    lines.append("Use export to record it and get images, motion and reference frames. For motion that only plays after a click add --click, such as --click \"#start@500\" (a selector, button text or coordinates; the number after @ is milliseconds).")
    return "\n".join(lines)


@contextlib.contextmanager
def _serve(folder: Path):
    """Serve the page's folder to this computer only: a page opened as a file may not read back its own pictures."""
    class Handler(http.server.SimpleHTTPRequestHandler):
        extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript", ".mjs": "text/javascript",
                          ".html": "text/html", ".htm": "text/html", ".css": "text/css", ".json": "application/json", ".wasm": "application/wasm"}

        def log_message(self, *_):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=str(folder)))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


class Recording:
    """Every document of the page (it may hold frames), stepped together."""

    def __init__(self, page):
        self.page = page

    def ask(self, context: int, expression: str):
        return self.page.evaluate(f"window.__uiImport ? __uiImport.{expression} : null", context)

    def load(self, url: str):
        self.page.call("Page.navigate", url=url)
        deadline, quiet = time.monotonic() + 45, 0
        # Several checks in a row, because frames and pictures can still be added after the page itself has loaded.
        while quiet < 6:
            if time.monotonic() > deadline:
                raise ExportError("The page took longer than 45 seconds to load; it may be waiting for an external file it cannot reach.")
            time.sleep(0.08)
            known = set(self.page.contexts)
            try:
                states = [self.ask(context, "ready()") for context in known]
            except ExportError:
                states = [False]
            quiet = quiet + 1 if states and all(state is not False for state in states) and known == set(self.page.contexts) else 0
        for _ in range(12):
            self.step(0, False)
            time.sleep(0.025)

    def step(self, now: float, record: bool) -> dict[int, dict]:
        result = {}
        for context in list(self.page.contexts):
            data = self.ask(context, f"step({now}, {'true' if record else 'false'})")
            if data:
                result[context] = json.loads(data)
        return result

    def click(self, target: str):
        point = [float(part) for part in target.split(",")] if re.fullmatch(r"\s*[\d.]+\s*,\s*[\d.]+\s*", target) else None
        if point is None:
            for context in list(self.page.contexts):
                point = self.ask(context, f"press({json.dumps(target)})")
                if point:
                    break
            if point is True:
                return
            if not point:
                raise ExportError(f"There is no {target} to click on the page.")
        for kind in ("mouseMoved", "mousePressed", "mouseReleased"):
            moved = kind == "mouseMoved"
            self.page.call("Input.dispatchMouseEvent", type=kind, x=point[0], y=point[1], button="none" if moved else "left", clickCount=0 if moved else 1)

    def origins(self) -> dict[int, list[float]]:
        """Where each document lies on the page and its scale: frames count coordinates from their own corner."""
        self.page.call("DOM.enable")
        result = {}
        for context, info in self.page.contexts.items():
            result[context] = [0, 0, 1, 1]
            # The page itself has no owner element.
            with contextlib.suppress(ExportError):
                owner = self.page.call("DOM.getFrameOwner", frameId=info["auxData"]["frameId"])
                box = self.page.call("DOM.getBoxModel", backendNodeId=owner["backendNodeId"])["model"]
                quad, inside = box["content"], self.page.evaluate("[innerWidth, innerHeight]", context)
                result[context] = [quad[0], quad[1], (quad[2] - quad[0]) / max(1, inside[0]), (quad[5] - quad[1]) / max(1, inside[1])]
        return result

    def save_canvases(self, folder: Path, number: int):
        """Transparent copies of the canvases on the page."""
        for order, context in enumerate(list(self.page.contexts)):
            for thing in self.ask(context, "canvases()") or []:
                data = self.ask(context, f"canvas({thing})")
                if data:
                    target = folder / f"d{order}_c{thing}"
                    target.mkdir(parents=True, exist_ok=True)
                    (target / f"{number:04d}.png").write_bytes(base64.b64decode(data))


def _clicks(values: list[str]) -> list[tuple[float, str]]:
    result = []
    for value in values:
        target, _, at = value.rpartition("@")
        if not target or not re.fullmatch(r"\d+(\.\d+)?", at):
            raise ExportError("--click has the form TARGET@MS, such as \"#open@500\", \"Start@500\" or \"540,1200@500\".")
        result.append((float(at), target))
    return sorted(result)


def export_h5(source: str | Path, output: str | Path, *, seconds: float = 4, at: list[float] | None = None, clicks: list[str] | None = None,
              size: tuple[int, int] = (1080, 1920), sequence: int | None = None, progress: Callable[[str], None] | None = None) -> dict:
    notify = progress or (lambda message: None)
    source, output = Path(source).resolve(), Path(output).resolve()
    if not 0 < seconds <= 60:
        raise ExportError("--seconds must be between 0 and 60.")
    if sequence is not None and not 1 <= sequence <= FPS:
        raise ExportError(f"--sequence must be between 1 and {FPS}.")
    state = output_state(output, source)
    pending = _clicks(clicks or [])
    count = round(seconds * FPS) + 1
    shots = {min(count - 1, max(0, round(value * FPS / 1000))) for value in at or [seconds * 200 * number for number in range(6)]}
    script = Path(__file__).with_name("h5_record.js").read_text(encoding="utf-8")
    embedded = _embedded(source.read_text(encoding="utf-8", errors="replace"))
    with staging_folder(output) as staging, _serve(source.parent) as base, open_page(script, size) as page:
        (staging / "frames").mkdir()
        recording = Recording(page)
        notify("Opening the page…")
        recording.load(f"{base}/{urllib.parse.quote(source.name)}")
        frames, unexplained = [], {}
        for number in range(count):
            now = round(number * 1000 / FPS, 4)
            while pending and pending[0][0] <= now:
                recording.click(pending.pop(0)[1])
            data = recording.step(now, True)
            frames.append(data)
            if number in shots:
                notify(f"Recording {now / 1000:.1f} / {seconds:g} s")
                (staging / "frames" / f"t{round(now):05d}.png").write_bytes(page.screenshot())
                for context, entry in data.items():
                    for target in {draw[0] for draw in entry["draws"]}:
                        part = recording.ask(context, f"replay({json.dumps(entry['draws'])}, {target})")
                        if part is not None:
                            unexplained.setdefault((context, target), []).append(part)
            if sequence and number % round(FPS / sequence) == 0:
                recording.save_canvases(staging / "sequence", number // round(FPS / sequence))
        summaries = {context: json.loads(recording.ask(context, "summary()")) for context in frames[-1]}
        notify("Extracting images and motion…")
        builder = Builder(recording.ask, summaries, frames, recording.origins(), embedded, staging, size)
        report = builder.build(unexplained)
        report["errors"] = page.errors[:10]
        nodes = builder.nodes or [{"id": "page", "parentId": "", "name": "page", "sourceName": source.stem, "kind": "group", "asset": "",
                                   "rect": {"x": 0, "y": 0, "width": size[0], "height": size[1]}}]
        layout = {"schemaVersion": 1, "generator": f"unity-ui-import/{__version__}", "documentId": state.get("documentId") or uuid.uuid4().hex,
                  "name": source.stem, "width": size[0], "height": size[1], "renderBackend": "browser", "selection": True, "origin": "topLeft",
                  "units": "px", "colorSpace": "sRGB", "drawOrder": "backToFront", "sourceSha256": file_sha256(source),
                  "nodes": nodes, "assets": builder.resources.records(), "reviewRequired": bool(report["needsWork"]), "issues": []}
        write_json(staging / "layout.json", layout)
        write_json(staging / "report.json", report)
        write_motion(staging / "motion.json", builder.motion)
        write_json(staging / ".ui-import-state.json", {"documentId": layout["documentId"], "sourcePath": str(source)})
        shown = sorted(path.name for path in (staging / "frames").iterdir())
    notify(f"Done: {len(builder.nodes)} images, {len(builder.motion['tracks'])} motion tracks")
    return {"output": str(output), "frames": shown, **report}
