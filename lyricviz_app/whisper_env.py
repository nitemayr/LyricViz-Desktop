"""Whisper for the packaged app.

The download can't carry Whisper (PyTorch alone is 1-3 GB), so the packaged app runs Whisper in a separate Python:
either one it installs into its own data folder (a standalone CPython build plus PyTorch, stable-ts and Demucs),
or one the user already has (for example the .venv made by an earlier source install).
The worker script (align_worker.py) only uses the standard library until it imports Whisper, so any Python works.
"""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import ssl
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

from PySide6.QtCore import QSettings, QThread, Signal

RELEASES_API = "https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest"
# used only if the API can't be reached (rate limit, proxy): a known release
FALLBACK_TAG, FALLBACK_PY = "20251202", "3.12.12"
FALLBACK_URL = ("https://github.com/astral-sh/python-build-standalone/releases/download/{tag}/"
                "cpython-{py}%2B{tag}-{triple}-install_only.tar.gz")
SETTING = "whisper/python"
WORKER = Path(__file__).resolve().parent / "align_worker.py"


def triple() -> str | None:
    m = platform.machine().lower()
    if sys.platform == "win32":
        return "aarch64-pc-windows-msvc" if m in ("arm64", "aarch64") else "x86_64-pc-windows-msvc"
    if sys.platform == "darwin":
        return "aarch64-apple-darwin" if m in ("arm64", "aarch64") else "x86_64-apple-darwin"
    if sys.platform.startswith("linux"):
        return "aarch64-unknown-linux-gnu" if m in ("arm64", "aarch64") else "x86_64-unknown-linux-gnu"
    return None


def env_dir(data_dir: Path) -> Path:
    return data_dir / "whisper"


def managed_python(data_dir: Path) -> Path:
    root = env_dir(data_dir) / "python"
    return root / "python.exe" if sys.platform == "win32" else root / "bin" / "python3"


def chosen_python(data_dir: Path) -> str | None:
    """The Python that runs Whisper for the packaged app, or None if there isn't one yet."""
    custom = QSettings().value(SETTING, "", type=str)
    if custom and Path(custom).is_file():
        return custom
    mp = managed_python(data_dir)
    return str(mp) if mp.is_file() else None


def set_custom_python(path: str) -> None:
    QSettings().setValue(SETTING, path)


def no_window() -> dict:
    return {"creationflags": 0x08000000} if sys.platform == "win32" else {}


def check_python(path: str) -> tuple[bool, str]:
    """(ok, message): ok when this Python can import Whisper (stable-ts)."""
    try:
        r = subprocess.run([path, "-c", "import sys, stable_whisper; print(sys.version.split()[0])"],
                           capture_output=True, text=True, timeout=120, **no_window())
    except Exception as e:  # noqa: BLE001
        return False, f"Couldn't run it: {e}"
    if r.returncode == 0:
        return True, f"Python {r.stdout.strip()} with Whisper"
    if "No module named" in (r.stderr or ""):
        return False, "That Python doesn't have Whisper (stable-ts) installed."
    return False, (r.stderr or r.stdout or "unknown error").strip()[-400:]


def pick_asset(release: dict, trip: str) -> str | None:
    """Download URL of the newest CPython 3.12 (else 3.11, 3.13) install_only archive for this platform."""
    found = {}
    for a in release.get("assets", []):
        m = re.fullmatch(r"cpython-3\.(\d+)\.(\d+)\+\d+-" + re.escape(trip) + r"-install_only\.tar\.gz", a.get("name", ""))
        if m:
            minor, patch = int(m.group(1)), int(m.group(2))
            if minor not in found or patch > found[minor][0]:
                found[minor] = (patch, a.get("browser_download_url"))
    for minor in (12, 11, 13):
        if minor in found:
            return found[minor][1]
    return None


def _ssl_context():
    try:
        import certifi  # noqa: PLC0415
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:  # noqa: BLE001
        return ssl.create_default_context()


class InstallJob(QThread):
    """Downloads a standalone Python into the data folder and installs PyTorch, stable-ts and Demucs into it."""
    progress = Signal(str)
    finished_ok = Signal(bool, str)

    def __init__(self, data_dir: Path, cuda_tag: str | None):
        super().__init__()
        self.data_dir = data_dir
        self.cuda_tag = cuda_tag          # "cu130" / "cu126" for NVIDIA cards, None for CPU builds
        self._stop = False
        self._proc: subprocess.Popen | None = None

    def stop(self):
        self._stop = True
        if self._proc and self._proc.poll() is None:
            self._proc.kill()

    # -- steps --
    def _fetch(self, url: str, dest: Path | None = None, what: str = ""):
        req = urllib.request.Request(url, headers={"User-Agent": "LyricViz", "Accept": "application/octet-stream"
                                                   if dest else "application/vnd.github+json"})
        try:
            resp = urllib.request.urlopen(req, timeout=60, context=_ssl_context())
        except (ssl.SSLError, urllib.error.URLError) as e:
            if dest is None or not shutil.which("curl"):
                raise
            self.progress.emit(f"Downloading {what} with curl ({e.__class__.__name__})…")
            self._run(["curl", "-L", "--fail", "-sS", "-o", str(dest), url], f"Downloading {what}")
            return None
        if dest is None:
            return json.loads(resp.read().decode("utf-8"))
        total = int(resp.headers.get("Content-Length") or 0)
        got = 0
        with open(dest, "wb") as fh:
            while True:
                if self._stop:
                    raise RuntimeError("cancelled")
                chunk = resp.read(1 << 18)
                if not chunk:
                    break
                fh.write(chunk)
                got += len(chunk)
                pct = f" ({100 * got // total}%)" if total else ""
                self.progress.emit(f"Downloading {what}: {got / 1e6:.0f} MB{pct}")
        return None

    def _run(self, args: list[str], label: str):
        if self._stop:
            raise RuntimeError("cancelled")
        self.progress.emit(label + "…")
        env = dict(os.environ, PYTHONUNBUFFERED="1", PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_INPUT="1")
        self._proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                      errors="replace", env=env, **no_window())
        tail = []
        for line in self._proc.stdout:
            line = line.strip()
            if line:
                tail = (tail + [line])[-30:]
                self.progress.emit(f"{label}…  {line[-110:]}")
        code = self._proc.wait()
        if self._stop:
            raise RuntimeError("cancelled")
        if code != 0:
            raise RuntimeError(f"{label} failed (exit {code}):\n" + "\n".join(tail[-12:]))

    def run(self):
        root = env_dir(self.data_dir)
        try:
            trip = triple()
            if not trip:
                raise RuntimeError(f"No standalone Python for this system ({sys.platform}, {platform.machine()}).")
            py = managed_python(self.data_dir)
            if not py.is_file():
                self.progress.emit("Finding the Python download…")
                try:
                    url = pick_asset(self._fetch(RELEASES_API), trip)
                except Exception:  # noqa: BLE001
                    url = None
                url = url or FALLBACK_URL.format(tag=FALLBACK_TAG, py=FALLBACK_PY, triple=trip)
                root.mkdir(parents=True, exist_ok=True)
                arc = root / "python.tar.gz"
                self._fetch(url, arc, "Python (about 30 MB)")
                self.progress.emit("Unpacking Python…")
                if (root / "python").exists():
                    shutil.rmtree(root / "python", ignore_errors=True)
                with tarfile.open(arc) as tf:
                    try:
                        tf.extractall(root, filter="data")
                    except TypeError:  # Python < 3.12
                        tf.extractall(root)
                arc.unlink(missing_ok=True)
                if not py.is_file():
                    raise RuntimeError("The Python download didn't contain " + str(py.relative_to(root)))
            pip = [str(py), "-m", "pip", "install", "--no-warn-script-location"]
            self._run(pip + ["--upgrade", "pip"], "Updating pip")
            if sys.platform == "darwin":
                torch = pip + ["torch", "torchaudio"]
                what = "PyTorch"
            else:
                tag = self.cuda_tag or "cpu"
                torch = pip + ["torch", "torchaudio", "--index-url", f"https://download.pytorch.org/whl/{tag}"]
                what = "PyTorch for your NVIDIA GPU (about 2.5 GB)" if self.cuda_tag else "PyTorch (CPU, about 250 MB)"
            self._run(torch, "Installing " + what)
            self._run(pip + ["stable-ts", "demucs"], "Installing Whisper and Demucs")
            ok, msg = check_python(str(py))
            if not ok:
                raise RuntimeError(msg)
            set_custom_python("")          # use the managed one
            self.finished_ok.emit(True, msg)
        except Exception as e:  # noqa: BLE001
            self.finished_ok.emit(False, "Cancelled." if str(e) == "cancelled" else str(e))
