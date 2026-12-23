"""Background video export: render every frame offscreen and pipe it to ffmpeg."""
from __future__ import annotations

import copy
import shutil
import subprocess
import time
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from .core import analyze, ffmpeg_exe, _no_window
from .renderer import FrameRenderer

QUALITY_CRF = {"High": 17, "Standard": 20, "Small file": 24}

# codec id -> (label, ffmpeg encoder, quality values for High/Standard/Small, extra args)
CODECS = {
    "x264":  ("H.264 · CPU (x264), most compatible", "libx264", (17, 20, 24),
              ["-preset", "medium", "-profile:v", "high"]),
    "h264_nvenc": ("H.264 · NVIDIA GPU (NVENC)", "h264_nvenc", (19, 23, 28),
                   ["-preset", "p5", "-tune", "hq", "-rc", "vbr", "-b:v", "0", "-profile:v", "high"]),
    "hevc_nvenc": ("H.265 / HEVC · NVIDIA GPU (NVENC)", "hevc_nvenc", (21, 25, 30),
                   ["-preset", "p5", "-tune", "hq", "-rc", "vbr", "-b:v", "0", "-profile:v", "main", "-tag:v", "hvc1"]),
    "x265":  ("H.265 / HEVC · CPU (x265)", "libx265", (20, 24, 28),
              ["-preset", "medium", "-tag:v", "hvc1", "-x265-params", "log-level=error"]),
}
QUALITY_INDEX = {"High": 0, "Standard": 1, "Small file": 2}


def _ffmpeg_candidates() -> list[str]:
    out = []
    for c in (ffmpeg_exe(), shutil.which("ffmpeg")):
        if c and c not in out:
            out.append(c)
    return out


def probe_encoders() -> dict:
    """For each codec: the ffmpeg binary that can really encode with it on this machine, or a reason why not."""
    result = {}
    for cid, (_, enc, _, extra) in CODECS.items():
        reason = "not in this ffmpeg build"
        for ff in _ffmpeg_candidates():
            try:
                lst = subprocess.run([ff, "-hide_banner", "-encoders"], capture_output=True, text=True,
                                     timeout=15, **_no_window()).stdout
            except Exception:
                continue
            if f" {enc} " not in lst:
                continue
            # a real 0.2 s test encode: NVENC is listed even when there's no NVIDIA GPU or driver
            t = subprocess.run([ff, "-hide_banner", "-v", "error", "-f", "lavfi", "-i",
                                "color=c=black:s=256x256:r=30:d=0.2", "-c:v", enc, "-pix_fmt", "yuv420p",
                                "-f", "null", "-"], capture_output=True, text=True, timeout=30, **_no_window())
            if t.returncode == 0:
                result[cid] = {"ok": True, "ffmpeg": ff}
                break
            err = (t.stderr.strip().splitlines() or ["test encode failed"])[-1]
            reason = "no usable NVIDIA GPU/driver" if "nvenc" in enc else err[:120]
        result.setdefault(cid, {"ok": False, "reason": reason})
    return result


class ExportJob(QThread):
    progress = Signal(float, str)
    done = Signal(str)
    failed = Signal(str)

    def __init__(self, audio_path: str, samples, settings, lines, out_path: str,
                 size=1080, fps=30, start=0.0, end=None, quality="Standard", duration=0.0,
                 codec="x264", ffmpeg=None):
        super().__init__()
        self.audio_path, self.samples = audio_path, samples
        self.settings, self.lines = copy.deepcopy(settings), copy.deepcopy(lines)
        self.out_path, self.fps = out_path, fps
        self.size = (size, size) if isinstance(size, int) else (int(size[0]), int(size[1]))   # (width, height)
        self.start_t = max(0.0, start)
        self.end_t = min(end or duration, duration)
        self.codec = codec if codec in CODECS else "x264"
        self.quality = QUALITY_INDEX.get(quality, 1)
        self.ffmpeg = ffmpeg or ffmpeg_exe()
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def _video_args(self) -> list[str]:
        _, enc, qs, extra = CODECS[self.codec]
        q = str(qs[self.quality])
        rate = ["-cq", q] if "nvenc" in enc else ["-crf", q]
        return ["-c:v", enc, *extra, *rate, "-pix_fmt", "yuv420p"]

    def run(self):
        proc = None
        renderer = None
        try:
            self.progress.emit(0.0, "Analysing audio…")
            a = analyze(self.samples, self.fps)
            clip = self.end_t - self.start_t
            n = int(clip * self.fps)
            if n < 1:
                raise RuntimeError("The clip is empty: check the start and end times.")
            clip = n / self.fps
            renderer = FrameRenderer(self.size)
            fade = min(0.6, clip / 4)
            fo = max(0.0, clip - fade)
            tmp_out = str(Path(self.out_path).with_suffix(".partial.mp4"))
            cmd = [self.ffmpeg, "-y", "-v", "error",
                   "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{self.size[0]}x{self.size[1]}",
                   "-r", str(self.fps), "-i", "-",
                   "-ss", f"{self.start_t:.3f}", "-t", f"{clip:.3f}", "-i", self.audio_path,
                   "-map", "0:v:0", "-map", "1:a:0", "-t", f"{clip:.3f}",
                   "-vf", f"fade=t=in:st=0:d={fade:.3f},fade=t=out:st={fo:.3f}:d={fade:.3f}",
                   "-af", f"afade=t=in:st=0:d={fade:.3f},afade=t=out:st={fo:.3f}:d={fade:.3f}",
                   *self._video_args(),
                   "-c:a", "aac", "-b:a", "256k", "-ar", "48000",
                   "-movflags", "+faststart", tmp_out]
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, **_no_window())
            t_begin = time.time()
            for i in range(n):
                if self._cancel:
                    raise InterruptedError
                t = self.start_t + i / self.fps
                _, buf = renderer.render(a, t, self.settings, self.lines, self.start_t, clip)
                proc.stdin.write(buf)
                if i % 5 == 0 or i == n - 1:
                    el = time.time() - t_begin
                    rate = (i + 1) / max(el, 1e-6)
                    eta = (n - i - 1) / rate
                    self.progress.emit((i + 1) / n, f"Frame {i + 1}/{n}  ·  {rate:.1f} fps  ·  {eta:.0f}s left"
                                                    f"  ·  {CODECS[self.codec][0].split(',')[0]}")
            proc.stdin.close()
            err = proc.stderr.read().decode(errors="replace")
            if proc.wait() != 0:
                raise RuntimeError("ffmpeg failed:\n" + err[-1500:])
            Path(tmp_out).replace(self.out_path)
            self.done.emit(self.out_path)
        except InterruptedError:
            self.failed.emit("Export cancelled.")
        except Exception as e:
            self.failed.emit(str(e))
        finally:
            if proc and proc.poll() is None:
                try:
                    proc.stdin.close()
                except Exception:
                    pass
                proc.kill()
            if renderer:
                renderer.release()
            partial = Path(self.out_path).with_suffix(".partial.mp4")
            if partial.exists():
                try:
                    partial.unlink()
                except OSError:
                    pass
