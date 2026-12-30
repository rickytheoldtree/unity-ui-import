"""Find the command line program of PhotoCraft, or download just that program into the skill folder."""
from __future__ import annotations

import hashlib
import io
import os
import platform
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from .package_io import ExportError

# PhotoCraft changes quickly, so only the version this tool was tested with is used, never one that happens to be
# installed. When raising it, compare exports with reference.png again, publish a new copy and replace the checksums.
VERSION = "0.25.0"
RELEASE = f"https://github.com/storytold/photocraft/releases/download/v{VERSION}/"
# Our own copy of the same programs, for the case that the release above disappears or changes.
COPY = f"https://github.com/rickytheoldtree/unity-ui-import/releases/download/photocraft-cli-{VERSION}/"
# Archives that hold the program, in the order they are tried, and the checksum of the program itself.
BUILDS = {
    ("Windows", "AMD64"): ((f"{RELEASE}photocraft-{VERSION}-windows-x64-portable.zip", f"{COPY}photocraft-cli-{VERSION}-windows-x64.zip"),
                           "6e37965fd10e42b8fbfb01024fc6d6c61137ec7d09db194525e425d70eba8b53"),
    ("Windows", "ARM64"): ((f"{RELEASE}photocraft-{VERSION}-windows-arm64-portable.zip", f"{COPY}photocraft-cli-{VERSION}-windows-arm64.zip"),
                           "566fad8e232805515dc5061e93777d08c398061eda8ac5b334bee16b97502889"),
    ("Darwin", "arm64"): ((f"{RELEASE}photocraft-cli-{VERSION}-macos-aarch64.zip", f"{COPY}photocraft-cli-{VERSION}-macos-aarch64.zip"),
                          "1acc725eac359aa54415ffbff4f6da407cc6b92589983d8e891b07057635eabf"),
    ("Darwin", "x86_64"): ((f"{RELEASE}photocraft-cli-{VERSION}-macos-x86_64.zip", f"{COPY}photocraft-cli-{VERSION}-macos-x86_64.zip"),
                           "9e891fc4a0cc78b11c2536f40f4b2fd56231b37ba05ff795d03023a7f4906fbd"),
}
PROGRAM = "photocraft-cli.exe" if os.name == "nt" else "photocraft-cli"
DOWNLOADED = Path(__file__).resolve().parents[2] / ".photocraft" / VERSION / PROGRAM


def find_photocraft() -> str | None:
    """The program that was downloaded, or the one chosen by hand."""
    chosen = os.environ.get("UI_IMPORT_PHOTOCRAFT")
    if chosen and not Path(chosen).is_file():
        raise ExportError(f"UI_IMPORT_PHOTOCRAFT points to a file that does not exist: {chosen}")
    return chosen or (str(DOWNLOADED) if DOWNLOADED.is_file() else None)


class _RemoteFile(io.RawIOBase):
    """A file on a web server, of which only the parts that are read get downloaded."""

    def __init__(self, url: str):
        self.url, self.position = url, 0
        self.size = int(self._get(0, 0)[1].rpartition("/")[2])

    def _get(self, first: int, last: int) -> tuple[bytes, str]:
        request = urllib.request.Request(self.url, headers={"Range": f"bytes={first}-{last}"})
        for attempt in range(4):
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    if response.status != 206:
                        raise ExportError("The server does not send parts of a file.")
                    data = response.read()
                    if len(data) == last - first + 1:
                        return data, response.headers["Content-Range"]
                    problem = "the connection was cut"
            except OSError as exc:
                problem = exc
                if isinstance(exc, urllib.error.HTTPError) and exc.code < 500:
                    break
        raise ExportError(f"Could not download {self.url}: {problem}")

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.position

    def seek(self, offset, whence=io.SEEK_SET):
        self.position = offset + {io.SEEK_SET: 0, io.SEEK_CUR: self.position, io.SEEK_END: self.size}[whence]
        return self.position

    def readinto(self, buffer):
        count = min(len(buffer), self.size - self.position)
        if count <= 0:
            return 0
        buffer[:count] = self._get(self.position, self.position + count - 1)[0]
        self.position += count
        return count


def _fetch(url: str, checksum: str, notify):
    """Take the program out of an archive, without the rest of it, and check it before it is put in place."""
    with (zipfile.ZipFile(io.BufferedReader(_RemoteFile(url), 8 << 20)) as package,
          tempfile.TemporaryDirectory(dir=DOWNLOADED.parent) as temp):
        member = next((item for item in package.infolist() if item.filename.rpartition("/")[2] == PROGRAM), None)
        if member is None:
            raise ExportError(f"{url} does not hold {PROGRAM}.")
        partial, digest, done, shown = Path(temp) / PROGRAM, hashlib.sha256(), 0, 0
        notify(f"Downloading PhotoCraft {VERSION}, {member.compress_size / 1e6:.0f} MB…")
        with package.open(member) as source, partial.open("wb") as target:
            while block := source.read(1 << 20):
                target.write(block)
                digest.update(block)
                done += len(block)
                if done * 4 // member.file_size > shown:
                    shown = done * 4 // member.file_size
                    notify(f"{shown * 25}%")
        if digest.hexdigest() != checksum:
            raise ExportError(f"The program from {url} does not match its known checksum and was deleted.")
        partial.chmod(0o755)
        os.replace(partial, DOWNLOADED)


def download_photocraft(progress=None) -> dict:
    """Put the tested version of the program into the skill folder."""
    notify = progress or (lambda message: None)
    result = {"program": str(DOWNLOADED), "version": VERSION}
    if DOWNLOADED.is_file():
        return {**result, "downloaded": False}
    system = platform.system(), platform.machine()
    if system not in BUILDS:
        raise ExportError(f"There is no PhotoCraft command line program to download for {' '.join(system)}. Get PhotoCraft {VERSION} "
                          "from https://github.com/storytold/photocraft/releases and set UI_IMPORT_PHOTOCRAFT to the path of its photocraft-cli.")
    urls, checksum = BUILDS[system]
    DOWNLOADED.parent.mkdir(parents=True, exist_ok=True)
    problems = []
    for url in urls:
        try:
            _fetch(url, checksum, notify)
            return {**result, "downloaded": True}
        except (ExportError, zipfile.BadZipFile) as exc:
            problems.append(str(exc))
            notify(problems[-1])
    raise ExportError(" ".join(problems))
