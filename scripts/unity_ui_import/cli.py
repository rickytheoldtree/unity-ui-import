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
    parser = argparse.ArgumentParser(prog="ui.py", description="把 PSD、H5 或图片变成可用的切图，并放进 Unity 项目")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)

    inspect = commands.add_parser("inspect", help="看里面有什么：PSD 图层（含隐藏）、H5、图片、文件夹、zip 或导出包")
    inspect.add_argument("source", type=Path)
    inspect.add_argument("--smart-depth", type=int, choices=range(5), default=0, help="PSD：展开智能对象的层数")

    export = commands.add_parser("export", help="从 PSD 或 H5 导出切图、位置和参考图")
    export.add_argument("source", type=Path)
    export.add_argument("--output", "-o", required=True, type=Path)
    psd = export.add_argument_group("PSD")
    psd.add_argument("--layers", help="只导出这些图层，隐藏的也可以：逗号分隔；用 + 把几个图层合成一张，如 l_12,l_30+l_31")
    psd.add_argument("--hidden", action="store_true", help="导出所有隐藏内容，每处一张图；可与 --layers 同用")
    psd.add_argument("--native", action="store_true", help="与 --layers/--hidden 同用：智能对象按内嵌原图的尺寸导出")
    psd.add_argument("--show", help="导出整页前先显示这些图层（及所在分组）")
    psd.add_argument("--hide", help="导出整页前先隐藏这些图层")
    psd.add_argument("--config", type=Path, help="切图配置 JSON：拆分或合并分组、命名、九宫格等")
    psd.add_argument("--smart-depth", type=int, choices=range(5), help="展开智能对象的层数；默认 0，整体导出")
    psd.add_argument("--photoshop", action="store_true", help="含效果的切图再用本机 Photoshop 渲染一遍")
    h5 = export.add_argument_group("H5")
    h5.add_argument("--seconds", type=float, default=4, help="录制时长，默认 4 秒")
    h5.add_argument("--at", help="输出参考帧的时刻（毫秒），逗号分隔；默认均匀取 6 帧")
    h5.add_argument("--click", action="append", default=[], metavar="目标@毫秒", help="在某个时刻点击：CSS 选择器、按钮文字或 x,y；可多次使用，如 \"#open@500\"")
    h5.add_argument("--size", default="1080x1920", help="浏览器窗口尺寸，默认 1080x1920")
    h5.add_argument("--sequence", type=int, metavar="FPS", help="另外把画布按这个帧率导出成透明 PNG 序列")

    diff = commands.add_parser("diff", help="比较两个版本的 PSD：新增、删除和改动的图层")
    diff.add_argument("old", type=Path)
    diff.add_argument("new", type=Path)
    diff.add_argument("--sheet", type=Path, help="把改动的图层新旧并排画成一张图")

    sheet = commands.add_parser("sheet", help="把导出包的切图拼成一张带 ID 的缩略图")
    sheet.add_argument("package", type=Path)
    sheet.add_argument("--output", "-o", required=True, type=Path)
    sheet.add_argument("--nodes", help="逗号分隔的节点 ID；默认全部")
    sheet.add_argument("--unnamed", action="store_true", help="只包含名字没有含义的节点")

    unity = commands.add_parser("import", help="把导出包或图片放进 Unity 项目；不加 --apply 只报告会做什么")
    unity.add_argument("source", type=Path, help="导出包、图片、文件夹或 zip")
    unity.add_argument("--project", required=True, type=Path, help="Unity 项目根目录")
    unity.add_argument("--to", help="新图放到哪个目录，如 Assets/Game/UI/Shop/Sprites")
    unity.add_argument("--map", type=Path, help="每张图怎么处理的 JSON，见 reference/import-map.md")
    unity.add_argument("--only", help="只处理这些图，逗号分隔")
    unity.add_argument("--library", action="append", help="查重范围，默认整个 Assets；可多次使用")
    unity.add_argument("--sheet", type=Path, help="把新图和项目里相近或要替换的图并排画成一张图")
    unity.add_argument("--apply", action="store_true", help="确认后写入 PNG 和 .meta")
    unity.add_argument("--out", type=Path, help="把结果同时写成 JSON 文件")

    compare = commands.add_parser("compare", help="比较设计稿和游戏截图")
    compare.add_argument("design", type=Path)
    compare.add_argument("shot", type=Path)
    compare.add_argument("--output", "-o", required=True, type=Path, help="并排对比图")
    compare.add_argument("--design-area", help="设计稿里要比的区域 x,y,宽,高")
    compare.add_argument("--shot-area", help="截图里对应的区域 x,y,宽,高")

    photoshop = commands.add_parser("photoshop-render", help="用本机 Photoshop 重新渲染已有导出包里含效果的切图")
    photoshop.add_argument("output", type=Path, help="导出包目录")
    photoshop.add_argument("--all-nodes", action="store_true", help="全部切图交给 Photoshop")
    job = commands.add_parser("photoshop-job", help="生成 Photoshop 脚本，由人手动运行")
    job.add_argument("output", type=Path)
    job.add_argument("--all-nodes", action="store_true")
    commands.add_parser("finalize-photoshop", help="合并手动运行脚本的结果").add_argument("output", type=Path)
    return parser


def _package_summary(result: dict) -> dict:
    """The part of an export report worth reading; report.json keeps everything."""
    layout = read_json(Path(result["output"]) / "layout.json")
    native = [node["id"] for node in layout["nodes"] if node.get("asset") and node.get("nativeReasons")]
    issues = [issue for issue in result["issues"] if issue["code"] not in ("LAYER_EFFECTS", "SMART_OBJECT_KEPT", "ADJUSTMENT_LAYER")]
    comparison = result.get("comparison")
    return {"output": result["output"], "images": result["imageNodeCount"], "sprites": result["spriteCount"],
            **({"differentFromPhotoshop": f"{comparison['differentPixelFraction']:.2%}"} if comparison else {}),
            **({"approximated": native, "approximatedNote": "这些图含效果，目前是近似渲染；要精确请加 --photoshop 或运行 photoshop-render。"}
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
            raise ExportError("--size 的格式是 宽x高，如 1080x1920。")
        _print(export_h5(args.source, args.output, seconds=args.seconds, at=[float(value) for value in _ids(args.at)],
                         clicks=args.click, size=(int(width), int(height)), sequence=args.sequence, progress=_notify))
        return
    if kind != "psd":
        raise ExportError("图片不需要导出，直接用 import；export 只处理 PSD 和 H5。")
    from .exporter import export_layers, export_psd
    if args.layers or args.hidden:
        if args.show or args.hide or args.config or args.smart_depth is not None:
            raise ExportError("--layers/--hidden 单独取图，不能和 --show、--hide、--config、--smart-depth 同用。")
        result = export_layers(args.source, args.output, _ids(args.layers), hidden=args.hidden, native=args.native, progress=_notify)
    else:
        if args.native:
            raise ExportError("--native 要和 --layers 或 --hidden 一起用。")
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
    # 固定输出 UTF-8，便于读取 JSON 和中文。
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = _parser().parse_args(argv)
    logging.basicConfig(level=logging.ERROR)
    try:
        return _run(args)
    except (ExportError, OSError, ValueError, RuntimeError) as exc:
        print(f"未完成：{exc}", file=sys.stderr)
        return 1

