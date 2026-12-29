"""Reading and writing export packages, shared by every command; needs no PSD library."""
from __future__ import annotations

import contextlib
import hashlib
import html
import json
import math
import os
import re
import tempfile
from pathlib import Path, PurePosixPath


class ExportError(ValueError):
    pass


def read_json(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ExportError(f"The JSON must be an object: {path}")
    return data


def safe_file(root: Path, relative: str) -> Path:
    if not relative or "\\" in relative or ":" in relative:
        raise ExportError(f"Invalid asset path: {relative}")
    part = PurePosixPath(relative)
    if part.is_absolute() or any(x in (".", "..") for x in part.parts):
        raise ExportError(f"Invalid asset path: {relative}")
    target = (root / relative).resolve()
    if not target.is_relative_to(root.resolve()):
        raise ExportError(f"The asset path leaves the export folder: {relative}")
    return target


def write_json(path: Path, data: dict):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def file_sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def output_state(output: Path, source: Path) -> dict:
    """An output folder belongs to one source file, so a later export can update it in place."""
    if source.is_relative_to(output):
        raise ExportError("The source file cannot be inside the export folder.")
    state_path = output / ".ui-import-state.json"
    if output.exists() and any(output.iterdir()) and not state_path.is_file():
        raise ExportError("The target folder holds other files. Choose an empty folder or an earlier export.")
    state = read_json(state_path) if state_path.exists() else {}
    if state and os.path.normcase(state.get("sourcePath", "")) != os.path.normcase(str(source)):
        raise ExportError("This export folder belongs to another source file; use a separate folder for each file.")
    return state


@contextlib.contextmanager
def staging_folder(output: Path):
    """Build a package aside, then move it into place with the manifest last. Unchanged file names are kept."""
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".ui-import-", dir=output.parent) as temp:
        staging = Path(temp)
        (staging / "sprites").mkdir()
        yield staging
        files = [path for path in staging.rglob("*") if path.is_file()]
        files.sort(key=lambda path: path.name == "layout.json")
        names = {path.relative_to(staging).as_posix() for path in files}
        output.mkdir(parents=True, exist_ok=True)
        for path in files:
            destination = safe_file(output, path.relative_to(staging).as_posix())
            destination.parent.mkdir(parents=True, exist_ok=True)
            os.replace(path, destination)
        # Pictures of an earlier export would be taken for this one's.
        stale = [output / name for name in ("reference.png", "difference.png", "source-layers.json", "motion.json")]
        stale += [path for folder in ("frames", "sequence") for path in (output / folder).rglob("*.png")]
        for path in stale:
            if path.relative_to(output).as_posix() not in names:
                path.unlink(missing_ok=True)


def open_package(path: str | Path) -> dict:
    """Read and check an export package (a folder with layout.json, or that file)."""
    path = Path(path).resolve()
    manifest = path / "layout.json" if path.is_dir() else path
    if manifest.name != "layout.json" or not manifest.is_file():
        raise ExportError("Choose an export folder with a layout.json, or the layout.json itself.")
    layout = read_json(manifest)
    if layout.get("schemaVersion") != 1 or not isinstance(layout.get("nodes"), list) or not layout["nodes"]:
        raise ExportError("Not a supported export.")
    seen = set()
    for node in layout["nodes"]:
        identifier, parent = node.get("id"), node.get("parentId")
        if not isinstance(identifier, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", identifier) or identifier in seen or (parent and parent not in seen):
            raise ExportError("Duplicate layout nodes, or a parent after its child.")
        seen.add(identifier)
        rect = node.get("rect", {})
        if any(not isinstance(rect.get(key), (int, float)) or not math.isfinite(rect[key]) for key in ("x", "y", "width", "height")):
            raise ExportError("Invalid rectangle in layout node: " + identifier)
        if node.get("asset") and not safe_file(manifest.parent, node["asset"]).is_file():
            raise ExportError("Missing slice: " + node["asset"])
    def optional(name):
        return read_json(manifest.parent / name) if (manifest.parent / name).is_file() else {}
    return {"directory": manifest.parent, "manifest": manifest, "layout": layout,
            "report": optional("report.json"), "state": optional(".ui-import-state.json")}


def report_html(layout, report, has_reference):
    rows = "".join(f"<tr><td>{html.escape(i['code'])}</td><td>{html.escape(i['nodeId'])}</td><td>{html.escape(i['message'])}</td></tr>" for i in report["issues"])
    names = "".join(f"<tr><td>{html.escape(n['id'])}</td><td>{html.escape(n.get('name', n['id']))}</td><td>{html.escape(n['sourceName'])}</td><td>{html.escape(n['asset'])}</td></tr>" for n in layout["nodes"])
    gallery = "".join(f'<article><a href="{html.escape(asset["file"], quote=True)}"><img class="thumb" src="{html.escape(asset["file"], quote=True)}"></a><p>{asset["width"]}×{asset["height"]} · used by {asset["usageCount"]} nodes</p><small>{html.escape(", ".join(asset["nodeIds"]))}</small></article>' for asset in layout.get("assets", []))
    images = ('<figure><figcaption>Picture stored in the PSD</figcaption><img src="reference.png"></figure>' if has_reference else "")
    images += '<figure><figcaption>Reconstructed from the slices</figcaption><img src="reconstructed.png"></figure>'
    if report["comparison"]:
        images += '<figure><figcaption>Difference, amplified 4 times</figcaption><img src="difference.png"></figure>'
    return f'''<!doctype html><html lang="en"><meta charset="utf-8"><title>Export report · {html.escape(layout['name'])}</title>
<style>body{{font:15px/1.6 system-ui;margin:32px;background:#161c26;color:#edf2f8}}h1{{font-size:26px}}.images{{display:flex;gap:20px;flex-wrap:wrap}}figure{{margin:0;max-width:32%;min-width:230px}}img{{width:100%;background:repeating-conic-gradient(#394352 0% 25%,#242d3a 0% 50%) 0/20px 20px}}table{{border-collapse:collapse;width:100%;margin:24px 0}}td,th{{text-align:left;border-bottom:1px solid #445;padding:8px;overflow-wrap:anywhere}}code{{color:#9ad9ed}}.gallery{{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:16px}}article{{padding:12px;background:#222c3a;border-radius:8px;overflow-wrap:anywhere}}.thumb{{height:130px;object-fit:contain}}small{{color:#b8c9dc}}</style>
<h1>{html.escape(layout['name'])} · {'needs a look' if report['reviewRequired'] else 'automatic checks passed'}</h1>
<p>{layout['width']} × {layout['height']} px · {report.get('imageNodeCount', report['spriteCount'])} image nodes · {report['spriteCount']} unique slices · {report.get('reusedImageCount', 0)} reused · {report.get('expandedSmartObjectCount', 0)} smart objects expanded</p>
<div class="images">{images}</div><h2>Checks</h2><table><tr><th>Check</th><th>Node</th><th>Message</th></tr>{rows or '<tr><td colspan="3">No difference above the threshold. Fonts and layout still have to be checked in the engine.</td></tr>'}</table>
<h2>Unique slices and reuse</h2><div class="gallery">{gallery}</div><h2>Layers and names</h2><table><tr><th>ID</th><th>Name</th><th>Artist's name</th><th>Slice</th></tr>{names}</table></html>'''
