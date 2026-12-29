from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from . import __version__
from .package_io import ExportError, open_package, read_json


def _notify(message: str):
    print(message, file=sys.stderr, flush=True)


def _print(data: dict):
    """Valid JSON with one line per field and per listed object: easy to scan and short to read for an AI."""
    def compact(value):
        return json.dumps(value, ensure_ascii=False, separators=(", ", ": "))
    fields = []
    for key, value in data.items():
        if isinstance(value, list) and value and all(isinstance(item, dict) for item in value):
            fields.append(f'"{key}": [\n  ' + ",\n  ".join(compact(item) for item in value) + "\n]")
        else:
            fields.append(f'"{key}": {compact(value)}')
    print("{\n" + ",\n".join(fields) + "\n}")


def _ids(value: str | None) -> list[str]:
    return [part.strip() for part in (value or "").split(",") if part.strip()]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ui.py", description="Turn a PSD, an H5 page or images into usable slices and put them into a Unity project")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)

    inspect = commands.add_parser("inspect", help="show what is inside: PSD layers (hidden ones too), H5, images, a folder, a zip or an export")
    inspect.add_argument("source", type=Path)
    inspect.add_argument("--smart-depth", type=int, choices=range(5), default=0, help="PSD: how many levels of smart objects to expand")

    export = commands.add_parser("export", help="export slices, positions and a reference picture from a PSD or H5")
    export.add_argument("source", type=Path)
    export.add_argument("--output", "-o", required=True, type=Path)
    psd = export.add_argument_group("PSD")
    psd.add_argument("--layers", help="export only these layers, hidden ones too: separated by commas; + combines layers into one image, as in l_12,l_30+l_31")
    psd.add_argument("--hidden", action="store_true", help="export all hidden content, one image each; can be combined with --layers")
    psd.add_argument("--native", action="store_true", help="with --layers/--hidden: export smart objects at the size of their embedded original")
    psd.add_argument("--show", help="show these layers (and the groups around them) before exporting the page")
    psd.add_argument("--hide", help="hide these layers before exporting the page")
    psd.add_argument("--config", type=Path, help="slicing config (JSON): split or merge groups, names, 9-slice borders and so on")
    psd.add_argument("--smart-depth", type=int, choices=range(5), help="how many levels of smart objects to expand; 0 by default, which keeps them whole")
    psd.add_argument("--photoshop", action="store_true", help="render the slices with effects again in the installed Photoshop")
    h5 = export.add_argument_group("H5")
    h5.add_argument("--seconds", type=float, default=4, help="how long to record, 4 seconds by default")
    h5.add_argument("--at", help="moments (ms) to take reference frames at, separated by commas; 6 evenly spaced frames by default")
    h5.add_argument("--click", action="append", default=[], metavar="TARGET@MS", help="click at a moment: a CSS selector, button text or x,y; can be repeated, as in \"#open@500\"")
    h5.add_argument("--size", default="1080x1920", help="size of the browser window, 1080x1920 by default")
    h5.add_argument("--sequence", type=int, metavar="FPS", help="also export each canvas as a sequence of transparent PNGs at this frame rate")

    diff = commands.add_parser("diff", help="compare two versions of a PSD: layers added, removed and changed")
    diff.add_argument("old", type=Path)
    diff.add_argument("new", type=Path)
    diff.add_argument("--sheet", type=Path, help="draw the changed layers side by side, old and new")

    sheet = commands.add_parser("sheet", help="draw all slices of an export in one picture with their IDs")
    sheet.add_argument("package", type=Path)
    sheet.add_argument("--output", "-o", required=True, type=Path)
    sheet.add_argument("--nodes", help="node IDs separated by commas; all by default")
    sheet.add_argument("--unnamed", action="store_true", help="only nodes whose name means nothing")

    unity = commands.add_parser("import", help="put an export or images into a Unity project; without --apply it only reports what it would do")
    unity.add_argument("source", type=Path, help="an export, an image, a folder or a zip")
    unity.add_argument("--project", required=True, type=Path, help="root folder of the Unity project")
    unity.add_argument("--to", help="folder for new images, such as Assets/Game/UI/Shop/Sprites")
    unity.add_argument("--map", type=Path, help="JSON that says what to do with each image, see reference/import-map.md")
    unity.add_argument("--only", help="handle only these images, separated by commas")
    unity.add_argument("--library", action="append", help="where to look for duplicates, all of Assets by default; can be repeated")
    unity.add_argument("--sheet", type=Path, help="draw new images next to the similar or replaced ones in the project")
    unity.add_argument("--apply", action="store_true", help="write the PNG and .meta files")
    unity.add_argument("--out", type=Path, help="also write the result to a JSON file")

    compare = commands.add_parser("compare", help="compare a design with a game screenshot")
    compare.add_argument("design", type=Path)
    compare.add_argument("shot", type=Path)
    compare.add_argument("--output", "-o", required=True, type=Path, help="the side-by-side picture")
    compare.add_argument("--design-area", help="region of the design to compare: x,y,width,height")
    compare.add_argument("--shot-area", help="matching region of the screenshot: x,y,width,height")

    photoshop = commands.add_parser("photoshop-render", help="render the slices with effects in an existing export again in the installed Photoshop")
    photoshop.add_argument("output", type=Path, help="export folder")
    photoshop.add_argument("--all-nodes", action="store_true", help="let Photoshop render every slice")
    job = commands.add_parser("photoshop-job", help="write a Photoshop script for someone to run by hand")
    job.add_argument("output", type=Path)
    job.add_argument("--all-nodes", action="store_true")
    commands.add_parser("finalize-photoshop", help="merge the result of a script that was run by hand").add_argument("output", type=Path)
    return parser


def _package_summary(result: dict) -> dict:
    """The part of an export report worth reading; report.json keeps everything."""
    layout = read_json(Path(result["output"]) / "layout.json")
    native = [node["id"] for node in layout["nodes"] if node.get("asset") and node.get("nativeReasons")]
    issues = [issue for issue in result["issues"] if issue["code"] not in ("LAYER_EFFECTS", "SMART_OBJECT_KEPT", "ADJUSTMENT_LAYER")]
    comparison = result.get("comparison")
    return {"output": result["output"], "images": result["imageNodeCount"], "sprites": result["spriteCount"],
            **({"differentFromPhotoshop": f"{comparison['differentPixelFraction']:.2%}"} if comparison else {}),
            **({"approximated": native, "approximatedNote": "These images have effects and are rendered approximately. For an exact result add --photoshop or run photoshop-render."}
               if native and layout["renderBackend"] == "psd-tools" else {}),
            **({"hidden": result["hidden"]} if result.get("hidden") else {}),
            "issues": [{key: issue[key] for key in ("severity", "code", "nodeId", "message")} for issue in issues]}


def _inspect(args):
    from .sources import kind_of
    kind = kind_of(args.source)
    if kind == "psd":
        from .psd_info import describe_psd
        print(describe_psd(args.source, args.smart_depth))
    elif kind == "h5":
        from .h5 import describe_h5
        print(describe_h5(args.source))
    elif kind == "files":
        from .files_info import describe_files
        print(describe_files(args.source))
    else:
        package = open_package(args.source)
        layout, report = package["layout"], package["report"]
        _print({"name": layout["name"], "canvas": [layout["width"], layout["height"]], "comparison": report.get("comparison"),
                "nodes": [{**{key: node.get(key) for key in ("id", "parentId", "name", "sourceName", "kind", "rect", "asset")},
                           **({"text": node["text"]["content"]} if node.get("text") else {})} for node in layout["nodes"]]})


def _export(args):
    from .sources import kind_of
    kind = kind_of(args.source)
    if kind == "h5":
        from .h5 import export_h5
        width, _, height = args.size.partition("x")
        if not (width.isdigit() and height.isdigit()):
            raise ExportError("--size has the form WIDTHxHEIGHT, such as 1080x1920.")
        _print(export_h5(args.source, args.output, seconds=args.seconds, at=[float(value) for value in _ids(args.at)],
                         clicks=args.click, size=(int(width), int(height)), sequence=args.sequence, progress=_notify))
        return
    if kind != "psd":
        raise ExportError("Images need no export, use import directly; export only takes PSD and H5.")
    from .exporter import export_layers, export_psd
    if args.layers or args.hidden:
        if args.show or args.hide or args.config or args.smart_depth is not None:
            raise ExportError("--layers/--hidden take single images and cannot be combined with --show, --hide, --config or --smart-depth.")
        result = export_layers(args.source, args.output, _ids(args.layers), hidden=args.hidden, native=args.native, progress=_notify)
    else:
        if args.native:
            raise ExportError("--native needs --layers or --hidden.")
        options = read_json(args.config) if args.config else {}
        if args.smart_depth is not None:
            options["smartDepth"] = args.smart_depth
        for key, value in (("show", args.show), ("hide", args.hide)):
            if value:
                options[key] = [*options.get(key, []), *_ids(value)]
        result = export_psd(args.source, args.output, options, progress=_notify)
    if args.photoshop:
        from .photoshop import native_nodes
        if native_nodes(read_json(Path(result["output"]) / "layout.json")):
            from .photoshop_automation import run_photoshop
            result = run_photoshop(result["output"], progress=_notify)
    _print(_package_summary(result))


def _run(args) -> int:
    if args.command == "inspect":
        _inspect(args)
    elif args.command == "export":
        _export(args)
    elif args.command == "diff":
        from .psd_info import diff_psd
        _print(diff_psd(args.old, args.new, args.sheet))
    elif args.command == "sheet":
        from .sheet import contact_sheet
        _print(contact_sheet(args.package, args.output, _ids(args.nodes) or None, args.unnamed))
    elif args.command == "import":
        from .package_io import write_json
        from .unity_import import run_import
        result = run_import(args.source, args.project, args.to, read_json(args.map) if args.map else None, _ids(args.only),
                            args.library, args.apply, args.sheet)
        if args.out:
            write_json(args.out, result)
        _print(result)
        return 1 if result["blocked"] else 0
    elif args.command == "compare":
        from .compare import compare_images
        _print(compare_images(args.design, args.shot, args.output, args.design_area, args.shot_area))
    elif args.command == "photoshop-render":
        from .photoshop_automation import run_photoshop
        _print(_package_summary(run_photoshop(args.output, all_nodes=args.all_nodes, progress=_notify)))
    elif args.command == "photoshop-job":
        from .photoshop import prepare_job
        print(prepare_job(args.output, all_nodes=args.all_nodes))
    elif args.command == "finalize-photoshop":
        from .photoshop import finalize_job
        _print(_package_summary(finalize_job(args.output)))
    return 0


def main(argv=None):
    # Always UTF-8, so JSON and layer names in any language can be read.
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = _parser().parse_args(argv)
    logging.basicConfig(level=logging.ERROR)
    try:
        return _run(args)
    except (ExportError, OSError, ValueError, RuntimeError) as exc:
        print(f"Failed: {exc}", file=sys.stderr)
        return 1

