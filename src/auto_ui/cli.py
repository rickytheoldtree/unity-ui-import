from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from . import __version__
from .package_io import ExportError, read_json

# 给 AI skill 用的精简版 CLI 不带这些依赖，只能处理已有导出包。
FULL_ONLY_MODULES = {"numpy", "psd_tools", "scipy", "aggdraw", "tkinter"}


def main(argv=None):
    # Windows 打包程序也固定输出 UTF-8，便于各引擎和服务读取 JSON/中文进度。
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Auto UI：PSD/PSB → 跨引擎切图和布局包")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command")
    export = commands.add_parser("export", help="导出切图和引擎无关布局")
    export.add_argument("source", type=Path)
    export.add_argument("--output", "-o", required=True, type=Path)
    export.add_argument("--config", type=Path)
    export.add_argument("--smart-depth", type=int, choices=range(5), help="智能对象展开层数：默认 0，整体导出")
    export.add_argument("--strict", action="store_true", help="需要人工检查时返回退出码 2，导出包仍保留")
    commands.add_parser("gui", help="打开本地桌面界面")
    job = commands.add_parser("photoshop-job", help="生成 Photoshop 原生导出脚本")
    job.add_argument("output", type=Path, help="第一步已有导出包的目录")
    job.add_argument("--all-nodes", action="store_true", help="全部切图交给 PS；默认只渲染 psd-tools 无法还原的效果节点")
    native = commands.add_parser("finalize-photoshop", help="合并 Photoshop 原生导出结果并重新检查效果")
    native.add_argument("output", type=Path)
    automatic = commands.add_parser("photoshop-render", help="自动调用已安装的 Photoshop，渲染并回填结果")
    automatic.add_argument("output", type=Path, help="原始切图包目录")
    automatic.add_argument("--all-nodes", action="store_true", help="全部切图交给 PS；默认只渲染 psd-tools 无法还原的效果节点")
    plan = commands.add_parser("plan", help="按 Unity 项目档案生成导入计划，不修改项目")
    plan.add_argument("package", type=Path, help="导出包或组装包目录")
    plan.add_argument("--project", required=True, type=Path, help="Unity 项目根目录")
    plan.add_argument("--profile", required=True, type=Path, help="项目内的 autoui.profile.json")
    plan.add_argument("--module", required=True, help="目标模块，例如 CheckIn")
    plan.add_argument("--page", help="页面名，默认取布局名")
    plan.add_argument("--out", type=Path, help="计划文件路径，默认写到包目录 import-plan.json")
    plan.add_argument("--no-prefab", action="store_true", help="只导入素材，不生成视觉 Prefab（换皮已有界面时使用）")
    plan.add_argument("--prune", action="store_true", help="删除本页面上次导入、本次不再使用的文件")
    plan.add_argument("--adopt-manifest", action="store_true", help="接管同一页面旧导出包的登记表（设计稿换了新 PSD 时使用）")
    inspect = commands.add_parser("inspect", help="打开并检查已有导出包，无需源 PSD")
    inspect.add_argument("package", type=Path)
    inspect.add_argument("--nodes", action="store_true", help="附带供 AI 整理组件的精简节点列表")
    sheet = commands.add_parser("sheet", help="把切图拼成带节点 ID 的缩略图，便于命名和检查")
    sheet.add_argument("package", type=Path)
    sheet.add_argument("--output", "-o", required=True, type=Path)
    sheet.add_argument("--nodes", help="逗号分隔的节点 ID；默认全部图片节点")
    sheet.add_argument("--unnamed", action="store_true", help="只包含图层名没有含义、也未在配置中命名的节点")
    compose = commands.add_parser("compose", help="按组件配置生成引擎组装包，无需重新切图")
    compose.add_argument("package", type=Path)
    compose.add_argument("--output", "-o", required=True, type=Path)
    compose.add_argument("--recipe", type=Path)
    template = commands.add_parser("recipe-template", help="为已有导出包生成组装配置模板")
    template.add_argument("package", type=Path)
    template.add_argument("--output", "-o", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command in (None, "gui"):
            from .gui import launch
            launch()
            return 0
        logging.basicConfig(level=logging.ERROR)
        if args.command == "inspect":
            from .composition import open_package
            package = open_package(args.package)
            data, report = package["layout"], package["report"]
            summary = {"manifest": str(package["manifest"]), "name": data["name"], "documentId": data["documentId"],
                       "nodeCount": len(data["nodes"]), "imageNodeCount": sum(bool(n.get("asset")) for n in data["nodes"]),
                       "buttonCount": sum(n["kind"] == "button" for n in data["nodes"]),
                       "spriteCount": report.get("spriteCount", len(data.get("assets", []))),
                       "reviewRequired": bool(data.get("reviewRequired")), "comparison": report.get("comparison")}
            if args.nodes:
                summary["nodes"] = [{**{key: node.get(key) for key in ("id", "parentId", "name", "sourceName", "kind", "rect", "assetId")},
                                     "text": (node.get("text") or {}).get("content")} for node in data["nodes"]]
            print(json.dumps(summary, ensure_ascii=False, indent=2))
            return 0
        if args.command == "recipe-template":
            from .composition import recipe_template
            from .package_io import write_json
            if args.output.exists():
                raise ExportError("配置文件已存在，请选择新文件名，避免覆盖手工设置。")
            args.output.parent.mkdir(parents=True, exist_ok=True)
            write_json(args.output, recipe_template(args.package))
            print(str(args.output))
            return 0
        if args.command == "sheet":
            from .sheet import contact_sheet
            nodes = [value.strip() for value in args.nodes.split(",") if value.strip()] if args.nodes else None
            print(json.dumps(contact_sheet(args.package, args.output, nodes, args.unnamed), ensure_ascii=False))
            return 0
        if args.command == "compose":
            from .composition import compose_package
            result = compose_package(args.package, args.output, read_json(args.recipe) if args.recipe else None,
                                     progress=lambda message: print(message, file=sys.stderr, flush=True))
            print(json.dumps(result, ensure_ascii=False))
            return 0
        if args.command == "plan":
            from .project_plan import make_plan, write_plan
            result = make_plan(args.package, args.project, args.profile, args.module, args.page,
                               prefab=not args.no_prefab, prune=args.prune, adopt=args.adopt_manifest)
            path = write_plan(result, args.out)
            compare = path.with_suffix(".compare.png")
            print(json.dumps({"plan": str(path), **({"compare": str(compare)} if compare.is_file() else {}), **result["summary"]},
                             ensure_ascii=False))
            return 1 if result["summary"]["errors"] else 0
        if args.command == "photoshop-job":
            from .photoshop import prepare_job
            print(prepare_job(args.output, all_nodes=args.all_nodes))
            return 0
        if args.command == "photoshop-render":
            from .photoshop_automation import run_photoshop
            result = run_photoshop(args.output, all_nodes=args.all_nodes, progress=lambda message: print(message, file=sys.stderr, flush=True))
            print(json.dumps(result, ensure_ascii=False))
            return 0
        if args.command == "finalize-photoshop":
            from .photoshop import finalize_job
            print(json.dumps(finalize_job(args.output), ensure_ascii=False))
            return 0
        from .exporter import export_psd
        options = read_json(args.config) if args.config else {}
        if args.smart_depth is not None:
            options["smartDepth"] = args.smart_depth
        result = export_psd(args.source, args.output, options,
                            progress=lambda message: print(message, file=sys.stderr, flush=True))
        print(json.dumps(result, ensure_ascii=False))
        return 2 if args.strict and result["reviewRequired"] else 0
    except ModuleNotFoundError as exc:
        if exc.name not in FULL_ONLY_MODULES:
            raise
        print(f"{args.command or 'gui'} 需要完整版 AutoUI.exe：当前程序不含 {exc.name}。", file=sys.stderr)
        return 1
    except (ExportError, OSError, ValueError, RuntimeError) as exc:
        print(f"导出失败：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
