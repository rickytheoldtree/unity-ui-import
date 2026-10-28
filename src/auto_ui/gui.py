"""Desktop window: cut the PSD, check fidelity (optionally with Photoshop), then hand the package to AI."""
from __future__ import annotations

import os
import queue
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import __version__
from .composition import open_package
from .exporter import export_psd, read_json
from .session import load_session, save_session

FONT = "Microsoft YaHei UI"
SKILL = "auto-ui-import"


def package_summary(package: dict) -> dict:
    """What the window shows about a package: sprite count, fidelity and the Photoshop option."""
    layout, report = package["layout"], package["report"]
    images = [node for node in layout["nodes"] if node.get("asset")]
    # A composed package compares against the source package; it has no PSD of its own.
    comparison = report.get("comparison") or report.get("sourceComparison") or {}
    backend = layout.get("renderBackend", "psd-tools")
    native = [node for node in images if node.get("nativeReasons", True)]
    return {"images": len(images), "sprites": report.get("spriteCount", len(layout.get("assets", []))),
            "difference": comparison.get("differentPixelFraction"), "review": bool(layout.get("reviewRequired")),
            "backend": backend, "native": len(native), "hasSource": bool(package["state"].get("sourcePath")),
            "composed": (Path(package["directory"]) / ".auto-ui-compose.json").is_file()}


def readme_path() -> Path:
    # The packaged EXE ships README.md next to it; a source checkout keeps it at the repository root.
    return Path(sys.executable).parent / "README.md" if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[2] / "README.md"


def photoshop_available() -> bool:
    try:
        from .photoshop_automation import detect_photoshop
        detect_photoshop()
        return True
    except Exception:
        return False


def config_key(output: str) -> str:
    return os.path.normcase(os.path.abspath(output)) if output else ""


def ai_instruction(package: str, project: str, module: str) -> str:
    lines = [f"/{SKILL}", f"导出包：{package}"]
    if project:
        lines.append(f"Unity 项目：{project}")
    lines.append(f"模块：{module}" if module else "模块：（由 AI 根据界面判断）")
    return "\n".join(lines)


def launch():
    root = tk.Tk()
    root.title(f"Auto UI {__version__}")
    root.geometry("780x780")
    root.minsize(720, 720)
    root.option_add("*Font", (FONT, 10))
    style = ttk.Style(root)
    style.configure("Step.TLabelframe.Label", font=(FONT, 11, "bold"))
    style.configure("Hint.TLabel", foreground="#666666")
    style.configure("Good.TLabel", foreground="#1a7f37")
    style.configure("Warn.TLabel", foreground="#b35900")
    style.configure("Primary.TButton", font=(FONT, 10, "bold"), padding=(14, 4))

    events: queue.Queue = queue.Queue()
    state = {"package": None, "running": False}
    psd, output, project, module, config = [tk.StringVar() for _ in range(5)]
    smart_depth = tk.StringVar(value="0")
    status = tk.StringVar(value="选择 PSD 开始切图，或打开已有导出包。")
    busy_controls: list = []
    has_photoshop = photoshop_available()
    use_photoshop = tk.BooleanVar(value=has_photoshop)
    configs: dict = {}

    def remember():
        package = state["package"]
        if output.get():
            configs[config_key(output.get())] = config.get().strip()
        try:
            save_session({"package": str(package["directory"]) if package else "", "psd": psd.get(),
                          "output": output.get(), "project": project.get(), "module": module.get(),
                          "configs": {key: value for key, value in configs.items() if value}})
        except OSError:
            pass

    frame = ttk.Frame(root, padding=(20, 16))
    frame.pack(fill="both", expand=True)
    header = ttk.Frame(frame)
    header.pack(fill="x")
    ttk.Label(header, text="Auto UI", font=(FONT, 18, "bold")).pack(side="left")
    ttk.Label(header, text="切图 → 检查还原 → 交给 AI 导入项目", style="Hint.TLabel").pack(side="left", padx=(12, 0), pady=(8, 0))

    def row(parent, label, variable, browse, button_text="选择…"):
        line = ttk.Frame(parent)
        line.pack(fill="x", pady=3)
        ttk.Label(line, text=label, width=10).pack(side="left")
        entry = ttk.Entry(line, textvariable=variable)
        entry.pack(side="left", fill="x", expand=True)
        button = ttk.Button(line, text=button_text, command=browse, width=8)
        button.pack(side="left", padx=(8, 0))
        busy_controls.extend((entry, button))
        return line

    # 1 · 切图
    step1 = ttk.LabelFrame(frame, text=" 1  切图 ", style="Step.TLabelframe", padding=(14, 8))
    step1.pack(fill="x", pady=(14, 0))

    def choose_psd():
        chosen = filedialog.askopenfilename(filetypes=[("Photoshop", "*.psd *.psb")])
        if chosen:
            previous = psd.get()
            psd.set(chosen)
            default = str(Path(previous).with_name(Path(previous).stem + "_autoui")) if previous else ""
            if not output.get() or output.get() == default:
                output.set(str(Path(chosen).with_name(Path(chosen).stem + "_autoui")))

    row(step1, "PSD / PSB", psd, choose_psd)
    row(step1, "输出目录", output, lambda: output.set(filedialog.askdirectory() or output.get()), "更改…")
    advanced = ttk.Frame(step1)
    show_advanced = tk.BooleanVar(value=False)
    row(advanced, "切图配置", config, lambda: config.set(filedialog.askopenfilename(filetypes=[("JSON", "*.json")]) or config.get()))
    depth_line = ttk.Frame(advanced)
    depth_line.pack(fill="x", pady=3)
    ttk.Label(depth_line, text="智能对象", width=10).pack(side="left")
    depth = ttk.Spinbox(depth_line, from_=0, to=4, textvariable=smart_depth, width=4)
    depth.pack(side="left")
    ttk.Label(depth_line, text="展开层数；默认 0，智能对象整体导出", style="Hint.TLabel").pack(side="left", padx=(8, 0))
    busy_controls.append(depth)
    actions1 = ttk.Frame(step1)
    actions1.pack(fill="x", pady=(8, 0))

    def toggle_advanced():
        if show_advanced.get():
            advanced.pack(fill="x", before=actions1)
        else:
            advanced.pack_forget()

    export_button = ttk.Button(actions1, text="开始切图", style="Primary.TButton", command=lambda: export())
    export_button.pack(side="left")
    photoshop_toggle = ttk.Checkbutton(actions1, text="用 Photoshop 渲染效果" if has_photoshop else "未检测到 Photoshop",
                                       variable=use_photoshop)
    photoshop_toggle.pack(side="left", padx=(12, 0))
    advanced_toggle = ttk.Checkbutton(actions1, text="高级选项", variable=show_advanced, command=toggle_advanced)
    advanced_toggle.pack(side="left", padx=(12, 0))
    open_button = ttk.Button(actions1, text="打开已有导出包…", command=lambda: browse_package())
    open_button.pack(side="right")
    busy_controls.extend((export_button, advanced_toggle, open_button) + ((photoshop_toggle,) if has_photoshop else ()))
    if not has_photoshop:
        photoshop_toggle.configure(state="disabled")
    ttk.Label(step1, text="勾选后，切图完成会自动用本机 Photoshop 只渲染含阴影、描边等效果的切图（约 1 分钟，Photoshop 窗口可能出现）。"
              if has_photoshop else "含阴影、描边等效果的切图将由 psd-tools 近似渲染，可能还原不准。",
              style="Hint.TLabel", wraplength=700).pack(anchor="w", pady=(6, 0))

    def config_for_output(*_):
        # Re-exporting a page into the same folder reuses the export config chosen for it last time.
        saved = configs.get(config_key(output.get()), "")
        if saved and not config.get():
            config.set(saved)
            show_advanced.set(True)
            toggle_advanced()

    output.trace_add("write", config_for_output)

    # 2 · 检查还原
    step2 = ttk.LabelFrame(frame, text=" 2  检查还原效果 ", style="Step.TLabelframe", padding=(14, 8))
    step2.pack(fill="x", pady=(12, 0))
    package_label = ttk.Label(step2, text="尚未切图。", font=(FONT, 10, "bold"))
    package_label.pack(anchor="w")
    package_path = ttk.Label(step2, text="", style="Hint.TLabel", wraplength=700)
    package_path.pack(anchor="w")
    fidelity = ttk.Label(step2, text="")
    fidelity.pack(anchor="w", pady=(2, 6))
    actions2 = ttk.Frame(step2)
    actions2.pack(fill="x")
    report_button = ttk.Button(actions2, text="查看效果报告", command=lambda: open_in_browser("report.html"))
    report_button.pack(side="left")
    folder_button = ttk.Button(actions2, text="打开文件夹", command=lambda: os.startfile(str(state["package"]["directory"])))
    folder_button.pack(side="left", padx=(8, 0))
    photoshop_hint = ttk.Label(step2, text="", style="Hint.TLabel", wraplength=700)
    photoshop_hint.pack(anchor="w", pady=(8, 0))
    package_controls = [report_button, folder_button]

    # 3 · 交给 AI
    step3 = ttk.LabelFrame(frame, text=" 3  交给 AI 导入项目 ", style="Step.TLabelframe", padding=(14, 8))
    step3.pack(fill="x", pady=(12, 0))
    row(step3, "Unity 项目", project, lambda: project.set(filedialog.askdirectory(title="选择 Unity 项目根目录") or project.get()))
    module_line = ttk.Frame(step3)
    module_line.pack(fill="x", pady=3)
    ttk.Label(module_line, text="模块", width=10).pack(side="left")
    module_entry = ttk.Entry(module_line, textvariable=module, width=24)
    module_entry.pack(side="left")
    ttk.Label(module_line, text="例如 CheckIn；可留空，由 AI 判断", style="Hint.TLabel").pack(side="left", padx=(8, 0))
    busy_controls.append(module_entry)
    instruction = tk.Text(step3, height=4, relief="solid", borderwidth=1, background="#f6f6f6", font=("Consolas", 10))
    instruction.pack(fill="x", pady=(6, 6))
    actions3 = ttk.Frame(step3)
    actions3.pack(fill="x")
    copy_button = ttk.Button(actions3, text="复制给 AI 的指令", style="Primary.TButton", command=lambda: copy_instruction())
    copy_button.pack(side="left")
    ttk.Label(actions3, text="在 Unity 项目目录打开 Claude Code，粘贴后由 AI 整理、导入并接入界面。",
              style="Hint.TLabel", wraplength=480).pack(side="left", padx=(10, 0))
    package_controls.append(copy_button)

    # 状态
    footer = ttk.Frame(frame)
    footer.pack(fill="both", expand=True, pady=(12, 0))
    status_line = ttk.Frame(footer)
    status_line.pack(fill="x")
    ttk.Label(status_line, textvariable=status, wraplength=600).pack(side="left", fill="x", expand=True)
    show_log = tk.BooleanVar(value=False)
    log = tk.Text(footer, height=6, state="disabled", relief="solid", borderwidth=1, font=(FONT, 9))
    ttk.Checkbutton(status_line, text="显示日志", variable=show_log,
                    command=lambda: log.pack(fill="both", expand=True, pady=(6, 0)) if show_log.get() else log.pack_forget()).pack(side="right")
    progress = ttk.Progressbar(footer, mode="indeterminate")

    def refresh_instruction(*_):
        package = state["package"]
        instruction.configure(state="normal")
        instruction.delete("1.0", "end")
        instruction.insert("1.0", ai_instruction(str(package["directory"]), project.get().strip(), module.get().strip())
                           if package else "切图完成后，这里会生成交给 AI 的指令。")
        instruction.configure(state="disabled")

    for variable in (project, module):
        variable.trace_add("write", refresh_instruction)

    def refresh_package():
        package = state["package"]
        enabled = package is not None and not state["running"]
        for control in package_controls:
            control.configure(state="normal" if enabled else "disabled")
        refresh_instruction()
        if not package:
            package_label.configure(text="尚未切图。")
            package_path.configure(text="")
            fidelity.configure(text="")
            photoshop_hint.configure(text="")
            return
        info = package_summary(package)
        directory = Path(package["directory"])
        package_label.configure(text=f"{directory.name}：{info['images']} 张切图，{info['sprites']} 张独立素材" + ("（组装包）" if info["composed"] else ""))
        package_path.configure(text=str(directory.parent))
        if info["difference"] is None:
            fidelity.configure(text="没有可比较的 PSD 合成图，请在报告里人工检查。", style="Warn.TLabel")
        elif info["review"]:
            fidelity.configure(text=f"重组图与 PSD 有 {info['difference']:.1%} 像素超出容差，请查看报告确认是否可以接受。", style="Warn.TLabel")
        else:
            fidelity.configure(text=f"还原检查通过（差异 {info['difference']:.2%}）。", style="Good.TLabel")
        if info["backend"] in ("photoshop", "hybrid"):
            photoshop_hint.configure(text=f"{info['native']} 张含效果的切图已用 Photoshop 渲染。", style="Hint.TLabel")
        elif not info["native"]:
            photoshop_hint.configure(text="没有需要 Photoshop 的效果，切图已与 Photoshop 一致。", style="Hint.TLabel")
        elif info["composed"] or not info["hasSource"]:
            photoshop_hint.configure(text=f"{info['native']} 张含效果的切图未用 Photoshop 渲染，可能还原不准；需要从原始导出包重新切图。", style="Warn.TLabel")
        else:
            photoshop_hint.configure(text=f"{info['native']} 张含阴影、描边等效果的切图未用 Photoshop 渲染，可能还原不准。"
                                          "可勾选「用 Photoshop 渲染效果」重新切图，或在「工具」菜单单独渲染。", style="Warn.TLabel")

    def use_package(path):
        state["package"] = open_package(path)
        refresh_package()
        remember()

    def browse_package():
        directory = filedialog.askdirectory(title="选择包含 layout.json 的导出包")
        if directory:
            try:
                use_package(directory)
                status.set("已打开导出包。")
            except Exception as exc:
                messagebox.showerror("无法打开导出包", str(exc))

    def open_in_browser(name):
        path = Path(state["package"]["directory"]) / name
        if path.is_file():
            webbrowser.open(path.as_uri())

    def start(work, label):
        if state["running"]:
            return
        state["running"] = True
        status.set(label)
        for control in busy_controls + package_controls:
            control.configure(state="disabled")
        progress.pack(fill="x", pady=(6, 0), before=log if show_log.get() else None)
        progress.start(12)

        def worker():
            try:
                work()
            except Exception as exc:
                events.put(("error", str(exc)))
        threading.Thread(target=worker, daemon=True).start()

    def export():
        values = psd.get().strip(), output.get().strip(), config.get().strip(), smart_depth.get()
        if not values[0] or not values[1]:
            messagebox.showerror("缺少输入", "请选择 PSD 和输出目录。")
            return
        remember()

        render = has_photoshop and use_photoshop.get()

        def work():
            options = read_json(Path(values[2])) if values[2] else {}
            options.setdefault("smartDepth", int(values[3]))
            result = export_psd(values[0], values[1], options, lambda value: events.put(("progress", value)))
            message = "切图完成。"
            from .photoshop import native_nodes
            needed = len(native_nodes(read_json(Path(result["output"]) / "layout.json")))
            if render and needed:
                try:
                    from .photoshop_automation import run_photoshop
                    rendered = run_photoshop(result["output"], progress=lambda value: events.put(("progress", value)))
                    message = f"切图完成，{rendered.get('nativeNodeCount', needed)} 张含效果的切图已用 Photoshop 渲染。"
                except Exception as exc:
                    # The psd-tools export stays valid; only the effect sprites are approximations.
                    events.put(("warning", "切图已完成，但 Photoshop 渲染未完成，含效果的切图仍是 psd-tools 的近似结果：\n" + str(exc)))
                    message = "切图完成，但 Photoshop 渲染未完成。"
            events.put(("done", (result["output"], message)))
        start(work, "正在读取 PSD…")

    def render_photoshop():
        directory = str(state["package"]["directory"])

        def work():
            from .photoshop_automation import run_photoshop
            result = run_photoshop(directory, progress=lambda value: events.put(("progress", value)))
            events.put(("done", (result["output"], f"Photoshop 渲染完成：{result.get('nativeNodeCount', result['imageNodeCount'])} 张切图已更新。")))
        start(work, "正在准备 Photoshop 任务…")

    def copy_instruction():
        root.clipboard_clear()
        root.clipboard_append(instruction.get("1.0", "end").strip())
        remember()
        status.set("指令已复制。在 Unity 项目目录打开 Claude Code 并粘贴。")

    def manual_photoshop(finalize):
        if not state["package"]:
            messagebox.showinfo("需要导出包", "请先切图或打开导出包。")
            return
        directory = str(state["package"]["directory"])

        def work():
            from .photoshop import finalize_job, prepare_job
            if finalize:
                result = finalize_job(directory)
                events.put(("done", (result["output"], "已合并 Photoshop 结果。")))
            else:
                events.put(("script", str(prepare_job(directory))))
        start(work, "正在处理 Photoshop 任务…")

    menu = tk.Menu(root)
    tools = tk.Menu(menu, tearoff=False)
    tools.add_command(label="用 Photoshop 渲染当前包", command=lambda: render_photoshop() if state["package"] and has_photoshop else
                      messagebox.showinfo("无法渲染", "需要先打开原始导出包，且本机已安装 Photoshop。"))
    tools.add_separator()
    tools.add_command(label="手动生成 Photoshop 脚本…", command=lambda: manual_photoshop(False))
    tools.add_command(label="合并手动 Photoshop 结果", command=lambda: manual_photoshop(True))
    tools.add_separator()
    tools.add_command(label="打开使用说明", command=lambda: webbrowser.open(readme_path().as_uri()))
    menu.add_cascade(label="工具", menu=tools)
    root.configure(menu=menu)

    def pump():
        while not events.empty():
            event, value = events.get_nowait()
            if event == "warning":
                messagebox.showwarning("Photoshop 渲染未完成", value)
                continue
            if event == "progress":
                status.set(value)
                log.configure(state="normal")
                log.insert("end", value + "\n")
                log.see("end")
                log.configure(state="disabled")
                continue
            state["running"] = False
            progress.stop()
            progress.pack_forget()
            for control in busy_controls:
                control.configure(state="normal")
            if event == "error":
                status.set("未完成：" + value)
                messagebox.showerror("处理未完成", value)
            elif event == "script":
                status.set("Photoshop 脚本已生成。")
                messagebox.showinfo("在 Photoshop 中继续", value + "\n\nPhotoshop → 文件 → 脚本 → 浏览。完成后在“工具”菜单合并结果。")
            elif event == "done":
                directory, message = value
                use_package(directory)
                status.set(message)
            refresh_package()
        root.after(100, pump)

    def close():
        if not state["running"] or messagebox.askyesno("正在处理", "关闭将停止工具处理；Photoshop 中已开始的渲染可能继续运行。确定关闭？"):
            remember()
            root.destroy()

    root.protocol("WM_DELETE_WINDOW", close)
    saved = load_session()
    configs.update(saved.get("configs", {}))
    for variable, key in ((psd, "psd"), (output, "output"), (project, "project"), (module, "module")):
        variable.set(saved.get(key, ""))
    if saved.get("package"):
        try:
            use_package(saved["package"])
            status.set("已恢复上次的导出包。")
        except (OSError, ValueError):
            status.set("上次的导出包已移动，请重新打开。")
    refresh_package()
    root.after(100, pump)
    root.mainloop()
