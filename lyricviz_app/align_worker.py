"""Whisper forced alignment, run as a separate process so the UI stays responsive.

    python -m lyricviz_app.align_worker job.json result.json
    python -m lyricviz_app.align_worker --probe          # prints one JSON line about the machine

job.json: {"mode": "align" | "transcribe", "audio": path, "lines": [str], "model": "medium", "language": "en",
           "demucs": false, "device": null | "cuda" | "cpu",
           "start": seconds (optional), "end": seconds (optional)}
result.json: {"words": [[word, start, end], ...], "device": "..."}            (align)
             {"segments": [{"words": [[w, s, e], ...]}], "language": "en"}  (transcribe)
             or {"error": "..."}
Progress goes to stdout as lines starting with "STAGE ".
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import traceback


def stage(msg: str) -> None:
    print(f"STAGE {msg}", flush=True)


def _no_window() -> dict:
    return {"creationflags": 0x08000000} if sys.platform == "win32" else {}


def nvidia_info() -> dict:
    """Driver-level info from nvidia-smi (works even when PyTorch has no CUDA)."""
    smi = shutil.which("nvidia-smi")
    if not smi:
        return {}
    try:
        out = subprocess.run([smi], capture_output=True, text=True, timeout=10, **_no_window()).stdout
        q = subprocess.run([smi, "--query-gpu=name,driver_version", "--format=csv,noheader"],
                           capture_output=True, text=True, timeout=10, **_no_window()).stdout.strip()
    except Exception:
        return {}
    m = re.search(r"CUDA Version:\s*([\d.]+)", out)
    name, _, driver = (q.splitlines()[0] if q else "").partition(",")
    return {"gpu": name.strip(), "driver": driver.strip(), "driver_cuda": m.group(1) if m else ""}


def probe() -> dict:
    info = {"nvidia": nvidia_info(), "torch": None, "cuda": False, "cuda_gpu": "", "stable_ts": None,
            "demucs": False}
    try:
        import torch
        info["torch"] = torch.__version__
        info["cuda"] = bool(torch.cuda.is_available())
        if info["cuda"]:
            info["cuda_gpu"] = torch.cuda.get_device_name(0)
    except Exception:
        pass
    try:
        import stable_whisper
        info["stable_ts"] = getattr(stable_whisper, "__version__", "installed")
    except Exception:
        pass
    try:
        import demucs  # noqa: F401
        info["demucs"] = True
    except Exception:
        pass
    return info


# phrases Whisper tends to invent over instrumentals / silence
HALLUCINATIONS = ("thanks for watching", "thank you for watching", "subscribe", "subtitles by", "captions by",
                  "transcribed by", "amara.org", "please like", "see you next time")


def _clean_segments(result) -> list[dict]:
    try:   # lyric-sized lines rather than long run-on segments
        result.split_by_length(max_chars=46)
    except Exception:
        pass
    out = []
    for seg in result.segments:
        words = [[w.word.strip(), float(w.start), float(w.end)] for w in seg.words
                 if w.word.strip().strip("♪♫♬♩.,!?-–—…\"' ")]
        text = " ".join(w[0] for w in words).lower()
        if not words or any(h in text for h in HALLUCINATIONS):
            continue
        out.append({"words": words})
    return out


def _ffmpeg() -> str:
    given = os.environ.get("LYRICVIZ_FFMPEG")
    if given and os.path.isfile(given):
        return given
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def _ffmpeg_on_path() -> None:
    """Whisper runs a program called "ffmpeg". If there's none on PATH, expose LyricViz's own copy under that name."""
    if shutil.which("ffmpeg"):
        return
    src = _ffmpeg()
    if not os.path.isfile(src):
        return
    d = os.path.join(tempfile.gettempdir(), "lyricviz_ffmpeg")
    os.makedirs(d, exist_ok=True)
    dst = os.path.join(d, "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")
    if not os.path.isfile(dst) or os.path.getsize(dst) != os.path.getsize(src):
        try:
            if os.path.exists(dst):
                os.unlink(dst)
            os.link(src, dst)
        except OSError:
            shutil.copy2(src, dst)
        if sys.platform != "win32":
            os.chmod(dst, 0o755)
    os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")


def run(job_path: str, out_path: str) -> int:
    job = json.load(open(job_path, encoding="utf-8"))
    tmp = None
    try:
        _ffmpeg_on_path()
        stage("Loading Whisper (stable-ts)…")
        try:
            import stable_whisper
            import torch
        except ImportError:
            raise RuntimeError("Whisper isn't installed. In a terminal run:\n"
                               "    pip install -U stable-ts\n"
                               "(add 'demucs' too for vocal isolation)")
        want = job.get("device") or None
        if want == "cuda" and not torch.cuda.is_available():
            raise RuntimeError("GPU (CUDA) was selected, but this PyTorch can't see an NVIDIA GPU.\n"
                               "Use 'Enable GPU' in the Sync tab, or set Device to Auto or CPU.")
        device = want or ("cuda" if torch.cuda.is_available() else "cpu")
        where = f"GPU: {torch.cuda.get_device_name(0)} (CUDA)" if device == "cuda" else "CPU"
        stage(f"Loading model '{job['model']}' on {where} (first time downloads it)…")
        model = stable_whisper.load_model(job["model"], device=device)

        audio = job["audio"]
        start, end = float(job.get("start") or 0.0), job.get("end")
        if start > 0 or end:
            stage("Cutting the section to re-align…")
            fd, tmp = tempfile.mkstemp(suffix=".wav", prefix="lyricviz_section_")
            os.close(fd)
            cmd = [_ffmpeg(), "-y", "-v", "error", "-ss", f"{start:.3f}", "-i", audio]
            if end:
                cmd += ["-t", f"{float(end) - start:.3f}"]
            cmd += ["-ac", "1", "-ar", "44100", tmp]
            subprocess.run(cmd, check=True, capture_output=True, **_no_window())
            audio = tmp

        if job.get("mode") == "transcribe":
            kw = dict(language=job.get("language") or None)
            if job.get("demucs"):
                kw["denoiser"] = "demucs"
            stage(f"Listening for lyrics on {where}" + (" (isolating vocals first)" if job.get("demucs") else "")
                  + "… this takes a while")
            result = model.transcribe(audio, **kw)
            segs = _clean_segments(result)
            for sg in segs:
                for w in sg["words"]:
                    w[1] += start
                    w[2] += start
            json.dump({"segments": segs, "language": getattr(result, "language", None) or job.get("language"),
                       "device": where}, open(out_path, "w", encoding="utf-8"))
            stage(f"Done: {len(segs)} lines heard on {where}")
            return 0
        align_kw = dict(language=job.get("language") or "en", original_split=True)
        if job.get("demucs"):
            align_kw["denoiser"] = "demucs"
            stage(f"Isolating vocals with Demucs, then aligning on {where}…")
        else:
            stage(f"Aligning lyrics to the vocals on {where}…")
        result = model.align(audio, "\n".join(job["lines"]), **align_kw)
        words = [[w.word.strip(), float(w.start) + start, float(w.end) + start]
                 for w in result.all_words() if w.word.strip()]
        json.dump({"words": words, "device": where}, open(out_path, "w", encoding="utf-8"))
        stage(f"Done: {len(words)} words timed on {where}")
        return 0
    except Exception as e:
        json.dump({"error": str(e), "trace": traceback.format_exc()}, open(out_path, "w", encoding="utf-8"))
        stage("Failed")
        return 1
    finally:
        if tmp and os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "--probe":
        print("PROBE " + json.dumps(probe()), flush=True)
        sys.exit(0)
    sys.exit(run(sys.argv[1], sys.argv[2]))
