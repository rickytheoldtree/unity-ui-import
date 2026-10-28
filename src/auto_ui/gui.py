from __future__ import annotations

import os
import queue
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .composition import compose_package, open_package, recipe_template
from .exporter import export_psd, read_json, write_json
from .session import load_session, save_session


def launch():
    root = tk.Tk()
    root.title("Auto UI · 切图与引擎组装准备")
    root.geometry("900x760")
    root.minsize(800, 680)
    frame = ttk.Frame(root, padding=20)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="Auto UI", font=("Microsoft YaHei UI", 20, "bold")).pack(anchor="w")
    ttk.Label(frame, text="已有切图包可直接继续整理，无需重新导出 PSD。素材可供 Unity、Cocos、Godot 使用。").pack(anchor="w", pady=(4, 12))
    current_package, prepared_package = None, None
    running = False
    events = queue.Queue()
    source, output, config, recipe, prepared_output = [tk.StringVar() for _ in range(5)]
    selected = tk.StringVar(value="尚未打开导出包")
    status = tk.StringVar(value="选择 PSD 开始切图，或打开已有导出包继续。")
    smart_depth = tk.StringVar(value="1")
    controls = []
    top = ttk.Frame(frame)
    top.pack(fill="x", pady=(0, 10))
    ttk.Entry(top, textvariable=selected, state="readonly").pack(side="left", fill="x", expand=True)

    def remember():
        try:
            save_session({"package": str(current_package["directory"]) if current_package else "",
                          "recipe": recipe.get(), "preparedOutput": prepared_output.get()})
        except OSError:
            pass

    def use_package(path, restore=False):
        nonlocal current_package, prepared_package
        current_package = open_package(path)
        prepared_package = None
        directory = current_package["directory"]
        selected.set(str(directory))
        output.set(str(directory))
        source.set(current_package["state"].get("sourcePath", ""))
        if not restore:
            recipe.set(str(directory / "ui.recipe.json") if (directory / "ui.recipe.json").is_file() else "")
        if not restore or not prepared_output.get():
            prepared_output.set(str(directory.with_name(directory.name + "_ui")))
        report = current_package["report"]
        images = report.get("imageNodeCount", sum(bool(n.get("asset")) for n in current_package["layout"]["nodes"]))
        assets = report.get("spriteCount", len(current_package["layout"].get("assets", [])))
        status.set(f"已打开：{images} 个图片节点、{assets} 张素材。可直接准备组装包。" + ("原稿效果待检查。" if current_package["layout"].get("reviewRequired") else ""))
        remember()

    def browse_package():
        directory = filedialog.askdirectory(title="选择包含 layout.json 的导出包")
        if directory:
            try:
                use_package(directory)
            except Exception as exc:
                messagebox.showerror("无法打开导出包", str(exc))

    open_button = ttk.Button(top, text="打开已有导出包", command=browse_package)
    open_button.pack(side="right", padx=(8, 0))
    controls.append(open_button)
    notebook = ttk.Notebook(frame)
    notebook.pack(fill="both", expand=True)
    export_tab, compose_tab, native_tab = [ttk.Frame(notebook, padding=14) for _ in range(3)]
    notebook.add(export_tab, text="PSD 切图")
    notebook.add(compose_tab, text="组装准备")
    notebook.add(native_tab, text="可选：PS 高保真")

    def field(parent, title, variable, browse):
        ttk.Label(parent, text=title).pack(anchor="w")
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=(4, 12))
        entry = ttk.Entry(row, textvariable=variable)
        entry.pack(side="left", fill="x", expand=True)
        browse_button = ttk.Button(row, text="选择…", command=browse)
        browse_button.pack(side="right", padx=(8, 0))
        controls.extend((entry, browse_button))

    def source_browse():
        previous = source.get()
        chosen = filedialog.askopenfilename(filetypes=[("Photoshop", "*.psd *.psb")])
        if chosen:
            old_default = str(Path(previous).with_name(Path(previous).stem + "_autoui")) if previous else ""
            source.set(chosen)
            if not output.get() or Path(output.get()) == Path(old_default):
                output.set(str(Path(chosen).with_name(Path(chosen).stem + "_autoui")))

    field(export_tab, "分层 PSD / PSB", source, source_browse)
    field(export_tab, "切图输出目录", output, lambda: output.set(filedialog.askdirectory() or output.get()))
    field(export_tab, "切图配置（可选）", config,
          lambda: config.set(filedialog.askopenfilename(filetypes=[("JSON", "*.json")]) or config.get()))
    row = ttk.Frame(export_tab)
    row.pack(fill="x", pady=(0, 12))
    ttk.Label(row, text="智能对象展开层数：0 保留整图；配置文件可覆盖").pack(side="left")
    depth_control = ttk.Spinbox(row, from_=0, to=4, textvariable=smart_depth, width=4)
    depth_control.pack(side="right")
    controls.append(depth_control)

    def start(work, label):
        nonlocal running
        if running:
            return
        running = True
        status.set(label)
        for button in controls:
            button.configure(state="disabled")
        def worker():
            try:
                work()
            except Exception as exc:
                events.put(("error", str(exc)))
        threading.Thread(target=worker, daemon=True).start()

    def export():
        values = source.get(), output.get(), config.get(), smart_depth.get()
        if not values[0] or not values[1]:
            messagebox.showerror("缺少输入", "请选择 PSD 和切图输出目录。已有导出包可直接在“组装准备”继续。")
            return
        def work():
            options = read_json(Path(values[2])) if values[2] else {}
            options.setdefault("smartDepth", int(values[3]))
            result = export_psd(values[0], values[1], options, lambda value: events.put(("progress", value)))
            events.put(("exported", result))
        start(work, "正在读取 PSD…")
    button = ttk.Button(export_tab, text="导出切图与布局", command=export)
    button.pack(anchor="w")
    controls.append(button)

    ttk.Label(compose_tab, text="在已有切图上整理组件名称、按钮类型、点击区域和参考背景，通常几秒即可完成。", wraplength=790).pack(anchor="w", pady=(0, 12))
    field(compose_tab, "组装配置 ui.recipe.json（可选，可由 AI 根据 layout.json 填写）", recipe,
          lambda: recipe.set(filedialog.askopenfilename(filetypes=[("JSON", "*.json")]) or recipe.get()))
    field(compose_tab, "组装包独立目录", prepared_output,
          lambda: prepared_output.set(filedialog.askdirectory() or prepared_output.get()))

    def create_template():
        if not current_package:
            messagebox.showerror("需要导出包", "请先打开已有导出包。")
            return
        chosen = filedialog.asksaveasfilename(title="创建组装配置", initialdir=str(current_package["directory"]), initialfile="ui.recipe.json", defaultextension=".json")
        if chosen:
            if Path(chosen).exists():
                messagebox.showinfo("配置已存在", "已有配置不会被模板覆盖。可直接选择现有配置，或换一个文件名。")
                return
            write_json(Path(chosen), recipe_template(current_package["directory"]))
            recipe.set(chosen)
            remember()
            status.set("配置模板已生成。可交给 AI 标记组件、按钮和需要排除的参考层。")

    def compose():
        if not current_package or not prepared_output.get():
            messagebox.showerror("需要导出包", "请先打开已有导出包并选择组装包目录。")
            return
        values = str(current_package["directory"]), prepared_output.get(), recipe.get()
        remember()
        def work():
            result = compose_package(values[0], values[1], read_json(Path(values[2])) if values[2] else None,
                                     lambda value: events.put(("progress", value)))
            events.put(("composed", result))
        start(work, "正在准备引擎组装包…")
    actions = ttk.Frame(compose_tab)
    actions.pack(fill="x", pady=(4, 10))
    for label, command in (("生成配置模板", create_template), ("生成引擎组装包", compose)):
        button = ttk.Button(actions, text=label, command=command)
        button.pack(side="left", padx=(0, 10))
        controls.append(button)
    ttk.Label(compose_tab, text="Unity 中将组装包目录或 layout.json 拖入 Tools → Auto UI 窗口。业务回调由项目接入。", wraplength=790).pack(anchor="w")

    ttk.Label(native_tab, text="用于改善阴影、描边、调整层等 Photoshop 效果。需要安装 Photoshop；普通切图无需此步骤。", wraplength=790).pack(anchor="w", pady=(0, 12))
    ttk.Label(native_tab, text="打开原始切图包后，可一键调用已安装的 PS 并合并结果。\n无需手动启动或选择脚本；运行时 PS 进程必须存在，窗口可能显示。\n完成后重新生成组装包。手动脚本入口仍可使用。", wraplength=790).pack(anchor="w", pady=(0, 14))
    def native(finalize=False, automatic=False):
        if not current_package or not current_package["state"].get("sourcePath"):
            messagebox.showinfo("需要原始切图包", "请打开带源 PSD 记录的原始导出包。组装包的高保真更新应从原始包开始。")
            return
        directory = str(current_package["directory"])
        def work():
            from .photoshop import finalize_job, prepare_job
            if automatic:
                from .photoshop_automation import run_photoshop
                events.put(("exported", run_photoshop(directory, progress=lambda value: events.put(("progress", value)))))
            elif finalize:
                events.put(("exported", finalize_job(directory)))
            else:
                events.put(("native_job", str(prepare_job(directory))))
        start(work, "正在处理 Photoshop 原生任务…")
    for label, command in (("一键 PS 渲染并合并", lambda: native(automatic=True)), ("生成 Photoshop 原生脚本", native), ("合并 Photoshop 导出结果", lambda: native(True))):
        button = ttk.Button(native_tab, text=label, command=command)
        button.pack(anchor="w", pady=(0, 10))
        controls.append(button)

    def open_report(prepared=False):
        package = prepared_package if prepared else current_package
        if package:
            path = Path(package["output"] if prepared else package["directory"]) / "report.html"
            if path.is_file():
                webbrowser.open(path.as_uri())
    footer = ttk.Frame(frame)
    footer.pack(fill="x", pady=(12, 8))
    ttk.Button(footer, text="查看当前包报告", command=open_report).pack(side="left")
    ttk.Button(footer, text="查看组装包报告", command=lambda: open_report(True)).pack(side="left", padx=8)
    def open_folder(prepared=False):
        package = prepared_package if prepared else current_package
        if package:
            os.startfile(str(package["output"] if prepared else package["directory"]))
    ttk.Button(footer, text="打开组装包", command=lambda: open_folder(True)).pack(side="right")
    ttk.Button(footer, text="打开当前包", command=open_folder).pack(side="right", padx=8)
    ttk.Label(frame, textvariable=status, wraplength=850).pack(anchor="w", pady=(0, 8))
    log = tk.Text(frame, height=5, state="disabled", font=("Microsoft YaHei UI", 10))
    log.pack(fill="x")

    def pump():
        nonlocal running, prepared_package
        while not events.empty():
            event, value = events.get_nowait()
            if event == "progress":
                status.set(value)
                log.configure(state="normal")
                log.insert("end", value + "\n")
                log.see("end")
                log.configure(state="disabled")
                continue
            running = False
            for button in controls:
                button.configure(state="normal")
            if event == "error":
                status.set("处理未完成：" + value)
                messagebox.showerror("处理未完成", value)
            elif event == "native_job":
                status.set("原生脚本已生成，请在 Photoshop 中运行。")
                messagebox.showinfo("在 Photoshop 中继续", value + "\n\nPhotoshop → 文件 → 脚本 → 浏览。完成后回这里合并结果。")
            elif event == "exported":
                use_package(value["output"])
                notebook.select(compose_tab)
            elif event == "composed":
                prepared_package = value
                status.set(f"组装包完成：{value['nodeCount']} 个节点、{value.get('buttonCount', 0)} 个按钮、{value['spriteCount']} 张素材。可在 Unity 导入 layout.json。")
        root.after(100, pump)
    def close():
        if not running or messagebox.askyesno("正在处理", "关闭将停止工具处理；Photoshop 中已开始的渲染可能继续运行。确定关闭？"):
            remember()
            root.destroy()
    root.protocol("WM_DELETE_WINDOW", close)
    saved = load_session()
    if saved.get("package"):
        try:
            recipe.set(saved.get("recipe", ""))
            prepared_output.set(saved.get("preparedOutput", ""))
            use_package(saved["package"], restore=True)
            if (Path(prepared_output.get()) / ".auto-ui-compose.json").is_file():
                restored = open_package(prepared_output.get())
                if restored["layout"].get("composition", {}).get("sourceDocumentId") == current_package["layout"]["documentId"]:
                    prepared_package = {"output": str(restored["directory"])}
            notebook.select(compose_tab)
        except (OSError, ValueError):
            status.set("上次导出包已移动，请重新打开。")
    root.after(100, pump)
    root.mainloop()
