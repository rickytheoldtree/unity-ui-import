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
        raise ExportError("Rendering with Photoshop only works on Windows.")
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
    raise ExportError("No usable Photoshop automation interface was found; make sure the desktop version of Photoshop is installed.")


def run_photoshop(output: str | Path, progress=None, timeout: int = 1800, all_nodes: bool = False) -> dict:
    installation = detect_photoshop()
    import msvcrt
    from .photoshop import finalize_job, prepare_job
    notify = progress or (lambda message: None)
    # OS releases the byte lock even if the EXE exits unexpectedly.
    with (Path(tempfile.gettempdir()) / "ui-import-photoshop.lock").open("a+b") as lock:
        if lock.tell() == 0:
            lock.write(b"0")
            lock.flush()
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise ExportError("Another Photoshop render is still running; wait for it to finish.") from exc
        try:
            notify("Preparing the Photoshop job…")
            script = prepare_job(output, automatic=True, all_nodes=all_nodes)
            status = script.parent / "native-render" / ("automation-" + uuid.uuid4().hex + ".json")
            notify(f"Connecting to Photoshop ({installation['bitness']} bit); it starts by itself if needed and its window may appear.")
            args = [installation["host"], "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                    "-File", str(Path(__file__).with_name("photoshop_runner.ps1")),
                    "-ScriptPath", str(script), "-StatusPath", str(status)]
            try:
                process = subprocess.run(args, capture_output=True, timeout=timeout,
                                         creationflags=subprocess.CREATE_NO_WINDOW)
            except subprocess.TimeoutExpired as exc:
                raise ExportError("Timed out waiting for Photoshop; no result was merged. It may still be working, so check it before trying again.") from exc
            data = json.loads(status.read_text(encoding="utf-8-sig")) if status.is_file() else {}
            if process.returncode or not data.get("ok"):
                detail = data.get("error") or process.stderr.decode("utf-8", errors="replace").strip()
                if "80080005" in detail:
                    detail = "Photoshop itself did not start. Make sure it opens normally and fix any installation or first-start problem.\n" + detail
                raise ExportError("The Photoshop render did not finish: " + (detail or "it returned no result; check the Photoshop window."))
            notify("Photoshop finished; checking and merging the images…")
            result = finalize_job(output)
            result["photoshop"] = {"version": data.get("version"), "bitness": installation["bitness"]}
            notify("The Photoshop result was merged.")
            return result
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
