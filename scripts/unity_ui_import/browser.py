"""Drive an installed Chrome or Edge through its debugging port, with the standard library only."""
from __future__ import annotations

import base64
import contextlib
import json
import os
import secrets
import shutil
import socket
import struct
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

from .package_io import ExportError


def find_browser() -> str:
    chosen = os.environ.get("UI_IMPORT_BROWSER")
    if chosen:
        if not Path(chosen).is_file():
            raise ExportError(f"UI_IMPORT_BROWSER points to a file that does not exist: {chosen}")
        return chosen
    roots = [os.environ.get(name) for name in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
    for relative in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe"):
        for root in roots:
            if root and (Path(root) / relative).is_file():
                return str(Path(root) / relative)
    for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
        if shutil.which(name):
            return shutil.which(name)
    mac = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    if mac.is_file():
        return str(mac)
    raise ExportError("H5 needs an installed Chrome or Edge. If it is in an unusual place, set the environment variable UI_IMPORT_BROWSER.")


class _Socket:
    """Just enough of a WebSocket client for one local, trusted server."""

    def __init__(self, url: str, timeout: float):
        host, _, path = url.removeprefix("ws://").partition("/")
        name, _, port = host.partition(":")
        self.socket = socket.create_connection((name, int(port)), timeout)
        self.buffer = bytearray()
        key = base64.b64encode(secrets.token_bytes(16)).decode()
        self.socket.sendall((f"GET /{path} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                             f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        while b"\r\n\r\n" not in self.buffer:
            self._fill()
        head = self._take(self.buffer.index(b"\r\n\r\n") + 4)
        if b" 101 " not in head.split(b"\r\n")[0]:
            raise ExportError("Could not connect to the debugging port of the browser.")

    def _fill(self):
        data = self.socket.recv(1 << 20)
        if not data:
            raise ExportError("The browser closed unexpectedly.")
        self.buffer += data

    def _take(self, count: int) -> bytes:
        while len(self.buffer) < count:
            self._fill()
        data = bytes(self.buffer[:count])
        del self.buffer[:count]
        return data

    def send(self, text: str, opcode: int = 1):
        data, mask = text.encode(), secrets.token_bytes(4)
        size = len(data)
        head = bytes([0x80 | opcode]) + (bytes([0x80 | size]) if size < 126 else
                                         b"\xfe" + struct.pack(">H", size) if size < 65536 else b"\xff" + struct.pack(">Q", size))
        masked = (int.from_bytes(data, "big") ^ int.from_bytes((mask * (size // 4 + 1))[:size], "big")).to_bytes(size, "big") if size else b""
        self.socket.sendall(head + mask + masked)

    def receive(self) -> str:
        parts = []
        while True:
            first, second = self._take(2)
            size = second & 0x7F
            if size >= 126:
                size = int.from_bytes(self._take(2 if size == 126 else 8), "big")
            data, opcode = self._take(size), first & 0x0F
            if opcode == 8:
                raise ExportError("The browser closed the connection.")
            if opcode == 9:
                self.send(data.decode("latin-1"), 10)
                continue
            if opcode in (0, 1, 2):
                parts.append(data)
                if first & 0x80:
                    return b"".join(parts).decode("utf-8")


class Page:
    """One page of a private, headless browser. Every document in it runs the given script first."""

    def __init__(self, socket_: _Socket):
        self.socket, self.number = socket_, 0
        self.contexts: dict[int, dict] = {}
        self.errors: list[str] = []

    def call(self, method: str, **params):
        self.number += 1
        number = self.number
        self.socket.send(json.dumps({"id": number, "method": method, "params": params}))
        while True:
            message = json.loads(self.socket.receive())
            if message.get("id") == number:
                if "error" in message:
                    raise ExportError(f"The browser refused {method}: {message['error'].get('message')}")
                return message["result"]
            self._event(message)

    def _event(self, message: dict):
        method, params = message.get("method"), message.get("params", {})
        if method == "Runtime.executionContextCreated" and params["context"].get("auxData", {}).get("isDefault"):
            self.contexts[params["context"]["id"]] = params["context"]
        elif method == "Runtime.executionContextDestroyed":
            self.contexts.pop(params["executionContextId"], None)
        elif method == "Runtime.executionContextsCleared":
            self.contexts.clear()
        elif method == "Runtime.exceptionThrown":
            details = params["exceptionDetails"]
            self.errors.append((details.get("exception", {}).get("description") or details.get("text", ""))[:300])
        elif method == "Page.javascriptDialogOpening":
            # alert() would block the page for good.
            self.number += 1
            self.socket.send(json.dumps({"id": self.number, "method": "Page.handleJavaScriptDialog", "params": {"accept": True}}))

    def evaluate(self, expression: str, context: int | None = None):
        params = {"contextId": context} if context else {}
        result = self.call("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True, **params)
        if "exceptionDetails" in result:
            details = result["exceptionDetails"]
            raise ExportError("Error in the page script: " + (details.get("exception", {}).get("description") or details.get("text", ""))[:300])
        return result["result"].get("value")

    def screenshot(self) -> bytes:
        return base64.b64decode(self.call("Page.captureScreenshot", format="png")["data"])


@contextlib.contextmanager
def open_page(script: str, size: tuple[int, int]):
    with tempfile.TemporaryDirectory(prefix="ui-import-browser-", ignore_cleanup_errors=True) as profile:
        # Sandboxed iframes would otherwise run in processes of their own, out of this page's reach.
        process = subprocess.Popen(
            [find_browser(), "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={profile}",
             f"--window-size={size[0]},{size[1]}", "--no-first-run", "--no-default-browser-check", "--mute-audio", "--hide-scrollbars",
             "--disable-extensions", "--disable-sync", "--disable-background-networking", "--force-color-profile=srgb",
             "--disable-site-isolation-trials", "--disable-features=IsolateSandboxedIframes,IsolateOrigins,site-per-process", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        page = None
        try:
            page = Page(_Socket(_page_url(Path(profile), process), 60))
            for method in ("Page.enable", "Runtime.enable", "Animation.enable"):
                page.call(method)
            page.call("Page.setBypassCSP", enabled=True)
            page.call("Emulation.setDeviceMetricsOverride", width=size[0], height=size[1], deviceScaleFactor=1, mobile=False)
            page.call("Page.addScriptToEvaluateOnNewDocument", source=script)
            # CSS animations wait for the script's clock instead of running while the page loads.
            page.call("Animation.setPlaybackRate", playbackRate=0)
            yield page
        finally:
            if page:
                with contextlib.suppress(Exception):
                    page.call("Browser.close")
                page.socket.socket.close()
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(5)
            if process.poll() is None:
                process.kill()
                process.wait(5)


def _page_url(profile: Path, process: subprocess.Popen) -> str:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise ExportError(f"The browser failed to start (exit code {process.returncode}).")
        try:
            port = (profile / "DevToolsActivePort").read_text().splitlines()[0]
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=5) as answer:
                for target in json.load(answer):
                    if target["type"] == "page":
                        return target["webSocketDebuggerUrl"]
        except (OSError, IndexError, ValueError):
            pass
        time.sleep(0.1)
    raise ExportError("Timed out waiting for the browser to start.")
