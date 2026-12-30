"""Draw layers with effects in PhotoCraft, a free image editor whose command line program needs no window."""
from __future__ import annotations

import contextlib
import io
import json
import subprocess
import tempfile
import threading
from pathlib import Path

from PIL import Image, ImageCms
from psd_tools.constants import Resource

from .package_io import ExportError
from .source_tree import effectful


class _Session:
    """One headless PhotoCraft that answers JSON lines. It can read and write only in the given folders."""

    def __init__(self, program: str, read: list[Path], write: Path, timeout: float = 300):
        self.timeout = timeout
        roots = [part for folder in read for part in ("--automation-read-root", str(folder))]
        self.log = tempfile.TemporaryFile()
        self.process = subprocess.Popen([program, "serve", "--no-gpu", *roots, "--automation-write-root", str(write)],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log, encoding="utf-8",
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def close(self):
        # Nothing it holds is worth saving: it works on copies in memory.
        self.process.kill()
        self.process.wait()
        self.process.stdout.close()
        with contextlib.suppress(OSError):
            self.process.stdin.close()
        self.log.close()

    def call(self, method: str, **params) -> dict:
        # Reading a reply blocks, so ending the process is what ends a wait that takes too long.
        timer = threading.Timer(self.timeout, self.process.kill)
        timer.start()
        try:
            self.process.stdin.write(json.dumps({"id": 1, "method": method, "params": params}) + "\n")
            self.process.stdin.flush()
            line = self.process.stdout.readline()
        except OSError:
            line = ""
        finally:
            timer.cancel()
        if not line:
            self.process.kill()
            self.process.wait()
            self.log.seek(0)
            detail = self.log.read().decode("utf-8", errors="replace").strip()[-500:]
            raise ExportError(f"{method} took too long or ended the program. {detail}".strip())
        reply = json.loads(line)
        if not reply.get("ok"):
            raise ExportError(f"{method}: {reply.get('error')}")
        return reply["result"]

    def run(self, command: str, **params):
        self.call("engine.execute", command=command, params=params)


class _Document:
    """A PSD open in PhotoCraft next to the same PSD in psd-tools, whose layer switches it follows."""

    def __init__(self, session: _Session, source, path: Path):
        self.session, self.source = session, source
        self.index = session.call("doc.open", path=str(path))["index"]
        self.numbers, self.shown = {}, {}
        self._pair(source, session.call("doc.inspect")["layers"])

    def _pair(self, layers, entries: list[dict]):
        """PhotoCraft numbers layers itself, so both trees are walked side by side. It lists the top layer first."""
        layers = list(layers)[::-1]
        if [layer.is_group() for layer in layers] != ["children" in entry for entry in entries]:
            raise ExportError("it reads other layers from this PSD than psd-tools")
        for layer, entry in zip(layers, entries):
            self.numbers[id(layer)], self.shown[id(layer)] = entry["id"], entry["visible"]
            stroke = layer.stroke if entry["kind"] == "Shape" and effectful(layer) else None
            if stroke and not stroke.fill_enabled and not (stroke.enabled and stroke.line_width):
                # Photoshop draws the effects of a shape without fill and stroke along its path, PhotoCraft draws nothing.
                self.session.run("shape.edit", layer=entry["id"], fill="#000000")
                self.session.run("layer.setProps", layer=entry["id"], fill=0)
            if layer.is_group():
                self._pair(layer, entry["children"])

    def _show_only(self, target):
        wanted = {id(layer): bool(layer.visible) for layer in self.source.descendants()}
        clipped = () if target is self.source else [id(layer) for layer in target.clip_layers]
        branch = target
        while branch is not self.source:
            for layer in branch.parent:
                if layer is not branch and not (branch is target and id(layer) in clipped):
                    wanted[id(layer)] = False
            wanted[id(branch)] = True
            branch = branch.parent
        for visible in (False, True):
            layers = [self.numbers[key] for key, value in wanted.items() if value == visible != self.shown[key]]
            if layers:
                self.session.run("layer.setProps", layers=layers, visible=visible)
        self.shown = wanted

    @contextlib.contextmanager
    def _without_surroundings(self, target, styled):
        """Take away what only the surroundings do to a layer: the base it is clipped to, and the opacity, masks and
        effects of the groups around it, except for the styled ones."""
        undo = []

        def change(layer, command, before, after):
            self.session.run(command, layer=self.numbers[id(layer)], **after)
            undo.append((command, {"layer": self.numbers[id(layer)], **before}))
        layer = target
        while layer is not self.source:
            if layer.clipping:
                change(layer, "layer.setProps", {"clipped": True}, {"clipped": False})
            if layer is not target and all(layer is not group for group in styled):
                if layer.opacity != 255:
                    change(layer, "layer.setProps", {"opacity": layer.opacity / 255}, {"opacity": 1})
                if effectful(layer):
                    change(layer, "layer.setEffectsVisible", {"visible": True}, {"visible": False})
                if layer.has_mask() and not layer.mask.disabled:
                    change(layer, "layer.layerMask.enabled", {"enabled": True}, {"enabled": False})
                if layer.has_vector_mask() and not layer.vector_mask.disabled:
                    change(layer, "layer.vectorMask.enabled", {"enabled": True}, {"enabled": False})
            layer = layer.parent
        yield
        for command, params in reversed(undo):
            self.session.run(command, **params)

    def draw(self, target, styled, path: Path) -> tuple[Image.Image, tuple] | tuple[None, None]:
        self.session.call("doc.select", index=self.index)
        self._show_only(target)
        with self._without_surroundings(target, styled):
            self.session.call("doc.save", path=str(path))
        with Image.open(path) as image:
            picture, profile = image.convert("RGBA"), image.info.get("icc_profile")
        box = picture.getchannel("A").getbbox()
        if not box:
            return None, None
        picture = picture.crop(box)
        # The PNG keeps the colours of the document, slices are sRGB. A document without a profile counts as sRGB.
        if profile and Resource.ICC_PROFILE in self.source.image_resources:
            alpha = picture.getchannel("A")
            picture = ImageCms.profileToProfile(picture.convert("RGB"), ImageCms.ImageCmsProfile(io.BytesIO(profile)),
                                                ImageCms.createProfile("sRGB"), ImageCms.Intent.RELATIVE_COLORIMETRIC,
                                                flags=ImageCms.Flags.BLACKPOINTCOMPENSATION)
            picture.putalpha(alpha)
        return picture, box


class PhotoCraft:
    """Starts with the first layer to draw. After a failure it stays off, and problem says why."""

    def __init__(self, program: str | None, source: Path, progress=None):
        self.program, self.path, self.notify = program, source, progress or (lambda message: None)
        self.problem = "" if program else "PhotoCraft's program has not been downloaded: ask the user whether to do that (about 90 MB, get-photocraft), then export again."
        self.session = self.folder = None
        self.documents: dict[int, _Document] = {}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        if self.session:
            self.session.close()
        if self.folder:
            self.folder.cleanup()
        self.session = self.folder = None

    def _document(self, context) -> _Document:
        if self.session is None:
            self.folder = tempfile.TemporaryDirectory(prefix="ui-import-photocraft-")
            folder = Path(self.folder.name).resolve()
            self.session = _Session(self.program, [self.path.parent, folder], folder)
        key = id(context.document)
        if key not in self.documents:
            path = self.path
            if context.data is not None:
                path = Path(self.folder.name).resolve() / f"embedded{len(self.documents)}{'.psb' if context.data[5] == 2 else '.psd'}"
                path.write_bytes(context.data)
            self.documents[key] = _Document(self.session, context.document, path)
        return self.documents[key]

    def draw(self, layer, context, styled=()) -> tuple | None:
        """Pixels of one layer, group or document and their place on its canvas, both None when nothing is visible.

        Layers are drawn as psd-tools has them switched on at the moment, and the layer itself is always shown. Only the
        groups in styled lend it their opacity, mask and effects. Returns None if PhotoCraft can't draw it."""
        if self.problem:
            return None
        try:
            return self._document(context).draw(layer, styled, Path(self.folder.name).resolve() / "layer.png")
        except (OSError, ValueError, KeyError, ImageCms.PyCMSError) as exc:
            self.problem = f"PhotoCraft failed. {exc}"
            self.notify(self.problem)
            return None
