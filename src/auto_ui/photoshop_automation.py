"""Drive the installed Windows Photoshop COM server without extra Python packages."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import uuid
from pathlib import Path

from .package_io import ExportError


def detect_photoshop() -> dict:
    if os.name != "nt":
        raise ExportError("一键 Photoshop 调用目前支持 Windows。")
    import winreg
    windows = Path(os.environ.get("WINDIR", r"C:\Windows"))
    for view, bitness in ((winreg.KEY_WOW64_64KEY, 64), (winreg.KEY_WOW64_32KEY, 32)):
        try:
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"Photoshop.Application\CLSID", 0, winreg.KEY_READ | view) as key:
                clsid = winreg.QueryValue(key, None)
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "CLSID\\" + clsid + r"\LocalServer32", 0, winreg.KEY_READ | view) as key:
                server = winreg.QueryValue(key, None)
            end = server.lower().find(".exe")
            executable = Path(server[:end + 4].strip('" ')) if end >= 0 else None
            if not executable or not executable.is_file():
                continue
            system = "SysWOW64" if bitness == 32 and (windows / "SysWOW64").is_dir() else "System32"
            host = windows / system / "WindowsPowerShell/v1.0/powershell.exe"
            if host.is_file():
                return {"executable": str(executable), "bitness": bitness, "host": str(host)}
        except OSError:
            continue
    raise ExportError("未找到可用的 Photoshop 自动化接口，请确认桌面版 Photoshop 已正确安装。")


def run_photoshop(output: str | Path, progress=None, timeout: int = 1800, all_nodes: bool = False) -> dict:
    installation = detect_photoshop()
    import msvcrt
    from .photoshop import finalize_job, prepare_job
    notify = progress or (lambda message: None)
    # OS releases the byte lock even if the EXE exits unexpectedly.
    with (Path(tempfile.gettempdir()) / "auto-ui-photoshop.lock").open("a+b") as lock:
        if lock.tell() == 0:
            lock.write(b"0")
            lock.flush()
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise ExportError("另一项 Photoshop 自动导出仍在运行，请等待完成。") from exc
        try:
            notify("正在准备 Photoshop 原生任务…")
            script = prepare_job(output, automatic=True, all_nodes=all_nodes)
            status = script.parent / "native-render" / ("automation-" + uuid.uuid4().hex + ".json")
            notify(f"正在连接 Photoshop（{installation['bitness']} 位）；未运行时会自动启动，窗口可能显示。")
            args = [installation["host"], "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                    "-File", str(Path(__file__).with_name("photoshop_runner.ps1")),
                    "-ScriptPath", str(script), "-StatusPath", str(status)]
            try:
                process = subprocess.run(args, capture_output=True, timeout=timeout,
                                         creationflags=subprocess.CREATE_NO_WINDOW)
            except subprocess.TimeoutExpired as exc:
                raise ExportError("等待 Photoshop 超时，未合并结果。PS 可能仍在执行，请检查它的状态后再重试。") from exc
            data = json.loads(status.read_text(encoding="utf-8-sig")) if status.is_file() else {}
            if process.returncode or not data.get("ok"):
                detail = data.get("error") or process.stderr.decode("utf-8", errors="replace").strip()
                if "80080005" in detail:
                    detail = "Photoshop 本身未能启动。请先确认已安装的 PS 能正常打开，并修复安装或首次启动问题。\n" + detail
                raise ExportError("Photoshop 自动导出未完成：" + (detail or "未返回运行结果，请检查 PS 的启动窗口。"))
            notify("Photoshop 渲染完成，正在校验并回填素材…")
            result = finalize_job(output)
            result["photoshop"] = {"version": data.get("version"), "bitness": installation["bitness"]}
            notify("PS 原生结果已合并，可查看报告并重新生成组装包。")
            return result
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
