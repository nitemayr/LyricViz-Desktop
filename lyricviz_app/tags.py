"""Read song details (and embedded lyrics) from an audio file's tags.

Uses ffmpeg's metadata dump (MP3/ID3, FLAC, OGG, M4A, WAV), so it needs nothing beyond the bundled ffmpeg
and keeps LyricViz free of GPL Python libraries. Returns plain strings; anything missing is "".
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from .core import _no_window, ffmpeg_exe

FIELDS = ("title", "artist", "featuring", "album", "year", "genre", "writers", "producers", "label", "lyrics")
FEAT_RE = re.compile(r"\s*[\(\[]?\s*\b(?:feat\.?|ft\.?|featuring)\s+([^\)\]]+?)\s*[\)\]]?\s*$", re.I)


def _first(v) -> str:
    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        v = v[0] if v else ""
    return str(v).strip()


def _join(*vals) -> str:
    out = []
    for v in vals:
        for part in re.split(r"\s*[;/]\s*|\s*,\s*(?=[A-Z])", v or ""):
            part = part.strip()
            if part and part.lower() not in (x.lower() for x in out):
                out.append(part)
    return ", ".join(out)


def _with_ffmpeg(path: Path) -> dict:
    try:
        out = subprocess.run([ffmpeg_exe(), "-v", "error", "-i", str(path), "-f", "ffmetadata", "-"],
                             capture_output=True, timeout=30, **_no_window()).stdout.decode("utf-8", "replace")
    except Exception:
        return {}
    meta, key, buf = {}, None, []
    for line in out.splitlines():
        if key is None:
            if not line or line.startswith(";") or line.startswith("[") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            buf = [val]
        else:
            buf.append(line)
        if buf[-1].endswith("\\") and not buf[-1].endswith("\\\\"):
            buf[-1] = buf[-1][:-1]
            continue
        value = "\n".join(buf)
        value = re.sub(r"\\(.)", r"\1", value)
        meta[key.lower()] = value
        key = None
    lyrics = next((v for k, v in meta.items() if k.startswith("lyrics") or k in ("unsyncedlyrics", "uslt")), "")
    return {"title": meta.get("title", ""), "artist": meta.get("artist", ""), "album": meta.get("album", ""),
            "year": meta.get("date", meta.get("year", ""))[:4], "genre": meta.get("genre", ""),
            "writers": _join(meta.get("composer", ""), meta.get("lyricist", ""), meta.get("text", "")),
            "producers": _join(meta.get("producer", "")),
            "label": meta.get("publisher", meta.get("label", meta.get("organization", ""))), "lyrics": lyrics}


def read_tags(path) -> dict:
    path = Path(path)
    d = _with_ffmpeg(path)
    d = {k: (d.get(k) or "").strip() for k in FIELDS}
    # "feat." can hide in the title or the artist
    feats = []
    for k in ("title", "artist"):
        m = FEAT_RE.search(d[k])
        if m:
            feats.append(m.group(1))
            d[k] = d[k][:m.start()].strip()
    d["featuring"] = _join(*feats)
    d["lyrics"] = d["lyrics"].replace("\r\n", "\n").replace("\r", "\n").strip()
    return d


def extract_cover(path, dest) -> bool:
    """Save the file's embedded cover art (the attached picture) as a PNG at dest. True if there was one."""
    dest = Path(dest)
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([ffmpeg_exe(), "-v", "error", "-i", str(path), "-an", "-map", "0:v:0", "-frames:v", "1",
                        "-update", "1", "-y", str(dest)], capture_output=True, timeout=30, **_no_window())
    except Exception:
        return False
    return dest.exists() and dest.stat().st_size > 100
