from __future__ import annotations

import queue
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .exporter import export_psd, read_json


def launch():
    root = tk.Tk()
    root.title("Auto UI · PSD 跨引擎导出")
    root.geometry("820x660")
    root.minsize(760, 600)
    frame = ttk.Frame(root, padding=24)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="PSD → 切图与布局", font=("Microsoft YaHei UI", 20, "bold")).pack(anchor="w")
    ttk.Label(frame, text="一次导出，供 Unity、Cocos、Godot 等引擎组装。原 PSD 与图层名字保持不变。").pack(anchor="w", pady=(8, 16))
    source, output, config = tk.StringVar(), tk.StringVar(), tk.StringVar()
    smart_depth = tk.StringVar(value="1")
    events = queue.Queue()
    running = False
    report_path = None

    def source_browse():
        selected = filedialog.askopenfilename(filetypes=[("Photoshop", "*.psd *.psb")])
        if selected:
            source.set(selected)
            if not output.get():
                output.set(str(Path(selected).with_name(Path(selected).stem + "_autoui")))

    def field(title, variable, browse):
        ttk.Label(frame, text=title).pack(anchor="w")
        row = ttk.Frame(frame)
        row.pack(fill="x", pady=(4, 12))
        ttk.Entry(row, textvariable=variable).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="选择…", command=browse).pack(side="right", padx=(8, 0))

    field("分层源文件", source, source_browse)
    field("独立导出目录", output, lambda: output.set(filedialog.askdirectory() or output.get()))
    field("节点配置 JSON（可选，指定按钮、文字、合并分组）", config,
          lambda: config.set(filedialog.askopenfilename(filetypes=[("JSON", "*.json")]) or config.get()))
    depth_row = ttk.Frame(frame)
    depth_row.pack(fill="x", pady=(0, 8))
    ttk.Label(depth_row, text="智能对象展开层数（0 保留整图，配置文件可覆盖）").pack(side="left")
    ttk.Spinbox(depth_row, from_=0, to=4, textvariable=smart_depth, width=4).pack(side="right")
    status = tk.StringVar(value="准备就绪。节点按稳定 ID 追踪，相同像素的图片自动复用。")
    ttk.Label(frame, textvariable=status, wraplength=700).pack(anchor="w", pady=(6, 8))
    log = tk.Text(frame, height=8, state="disabled", font=("Microsoft YaHei UI", 10))
    log.pack(fill="both", expand=True)
    actions = ttk.Frame(frame)
    actions.pack(fill="x", pady=(16, 0))

    def run():
        nonlocal running
        if not source.get() or not output.get():
            messagebox.showerror("缺少输入", "请选择 PSD/PSB 和导出目录。")
            return
        inputs = (source.get(), output.get(), config.get(), smart_depth.get())
        running = True
        export_button.configure(state="disabled")
        report_button.configure(state="disabled")

        def work():
            try:
                options = read_json(Path(inputs[2])) if inputs[2] else {}
                options.setdefault("smartDepth", int(inputs[3]))
                result = export_psd(inputs[0], inputs[1], options,
                                    progress=lambda message: events.put(("progress", message)))
                events.put(("done", result))
            except Exception as exc:
                events.put(("error", str(exc)))
        threading.Thread(target=work, daemon=True).start()

    export_button = ttk.Button(actions, text="第一步：导出切图与信息", command=run)
    export_button.pack(side="left")
    report_button = ttk.Button(actions, text="查看效果报告", state="disabled",
                              command=lambda: webbrowser.open(report_path.as_uri()))
    report_button.pack(side="right")

    def native_action(finalize=False):
        nonlocal running
        if running:
            return
        destination = output.get()
        if not (Path(destination) / "layout.json").is_file():
            messagebox.showerror("需要导出包", "请先完成第一步导出。")
            return
        running = True
        export_button.configure(state="disabled")
        status.set("正在检查原生导出任务…")

        def work():
            try:
                from .photoshop import finalize_job, prepare_job
                if finalize:
                    events.put(("done", finalize_job(destination)))
                else:
                    events.put(("native_job", str(prepare_job(destination))))
            except Exception as exc:
                events.put(("error", str(exc)))
        threading.Thread(target=work, daemon=True).start()

    native_actions = ttk.Frame(frame)
    native_actions.pack(fill="x", pady=(10, 0))
    ttk.Button(native_actions, text="生成 Photoshop 原生脚本", command=native_action).pack(side="left")
    ttk.Button(native_actions, text="合并 Photoshop 导出结果", command=lambda: native_action(True)).pack(side="right")

    def pump():
        nonlocal running, report_path
        while not events.empty():
            event, value = events.get_nowait()
            if event == "progress":
                status.set(value)
                log.configure(state="normal")
                log.insert("end", value + "\n")
                log.see("end")
                log.configure(state="disabled")
            else:
                running = False
                export_button.configure(state="normal")
                if event == "native_job":
                    status.set("原生脚本已生成。在 Photoshop 中选择 文件 → 脚本 → 浏览，运行该脚本。")
                    messagebox.showinfo("Photoshop 原生脚本", value + "\n\n在 Photoshop 中运行脚本后，点击“合并 Photoshop 导出结果”。")
                elif event == "error":
                    status.set("导出失败。")
                    messagebox.showerror("导出失败", value)
                else:
                    report_path = Path(value["output"]) / "report.html"
                    report_button.configure(state="normal")
                    status.set(f"{value.get('imageNodeCount', value['spriteCount'])} 个图片节点，共用 {value['spriteCount']} 张图，节省 {value.get('reusedImageCount', 0)} 次重复。" + ("请检查效果报告。" if value["reviewRequired"] else "自动检查通过。"))
        root.after(100, pump)

    def close():
        if not running or messagebox.askyesno("正在导出", "关闭将中断本次导出，确定关闭？"):
            root.destroy()
    root.protocol("WM_DELETE_WINDOW", close)
    root.after(100, pump)
    root.mainloop()
