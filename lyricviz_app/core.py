"""Audio analysis + lyric timing model (no UI, no GL)."""
from __future__ import annotations

import difflib
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

SR = 44100
BANDS = 64
FMIN, FMAX = 30.0, 16000.0
ENV_CHANNELS = ["bass", "lowmid", "mid", "high", "level", "beat"]


def ffmpeg_exe() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def _no_window() -> dict:
    """Keep ffmpeg from flashing a console window on Windows."""
    import sys
    if sys.platform == "win32":
        return {"creationflags": 0x08000000}
    return {}


def decode_mono(path: Path, sr: int = SR) -> np.ndarray:
    cmd = [ffmpeg_exe(), "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"]
    raw = subprocess.run(cmd, check=True, capture_output=True, **_no_window()).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


# ───────────────────────────── analysis ─────────────────────────────

@dataclass
class Analysis:
    fps: int
    duration: float
    frames: int
    spec: np.ndarray          # (frames, BANDS) float32 0..1
    env: np.ndarray           # (frames, 6) float32 0..1
    travel: np.ndarray        # (frames+1,) cumulative terrain flight distance
    beats: int = 0


def _norm_robust(x, lo_pct=5.0, hi_pct=99.0):
    lo, hi = np.percentile(x, lo_pct), np.percentile(x, hi_pct)
    return np.clip((x - lo) / max(hi - lo, 1e-6), 0.0, 1.0)


def _attack_release(x, attack, release):
    out = np.empty_like(x)
    prev = x[0]
    for i in range(len(x)):
        cur = x[i]
        k = np.where(cur > prev, attack, release)
        prev = prev + (cur - prev) * k
        out[i] = prev
    return out


def analyze(y: np.ndarray, fps: int = 30, progress=None) -> Analysis:
    duration = len(y) / SR
    frames = max(1, int(np.floor(duration * fps)))
    hop = SR / fps
    n_fft = 4096
    win = np.hanning(n_fft).astype(np.float32)
    pad = np.concatenate([np.zeros(n_fft, np.float32), y, np.zeros(n_fft, np.float32)])
    freqs = np.fft.rfftfreq(n_fft, 1.0 / SR)
    edges = np.geomspace(FMIN, FMAX, BANDS + 1)
    band_bins = []
    for b in range(BANDS):
        idx = np.where((freqs >= edges[b]) & (freqs < edges[b + 1]))[0]
        if len(idx) == 0:
            idx = np.array([np.argmin(np.abs(freqs - np.sqrt(edges[b] * edges[b + 1])))])
        band_bins.append(idx)
    groups = {"bass": (20, 150), "lowmid": (150, 500), "mid": (500, 2000), "high": (2000, 12000)}
    masks = {k: (freqs >= lo) & (freqs < hi) for k, (lo, hi) in groups.items()}

    spec_db = np.zeros((frames, BANDS), np.float32)
    group_db = {k: np.zeros(frames, np.float32) for k in groups}
    rms_db = np.zeros(frames, np.float32)
    flux = np.zeros(frames, np.float32)
    prev_mag = None
    chunk = 256
    for c0 in range(0, frames, chunk):
        c1 = min(frames, c0 + chunk)
        centers = (np.arange(c0, c1) * hop).astype(np.int64) + n_fft
        starts = centers - n_fft // 2
        block = np.stack([pad[s:s + n_fft] for s in starts]) * win
        mag = np.abs(np.fft.rfft(block, axis=1)).astype(np.float32) + 1e-9
        power = mag ** 2
        for b, idx in enumerate(band_bins):
            spec_db[c0:c1, b] = 10 * np.log10(power[:, idx].mean(axis=1))
        for k, m in masks.items():
            group_db[k][c0:c1] = 10 * np.log10(power[:, m].sum(axis=1) + 1e-9)
        rms_db[c0:c1] = 10 * np.log10((block ** 2).mean(axis=1) + 1e-12)
        logmag = np.log1p(mag[:, :1024] * 10)
        stacked = logmag if prev_mag is None else np.vstack([prev_mag[None], logmag])
        f = np.maximum(np.diff(stacked, axis=0), 0).sum(axis=1)
        if prev_mag is None:
            f = np.concatenate([[0.0], f])
        flux[c0:c1] = f
        prev_mag = logmag[-1]
        if progress:
            progress(c1 / frames)

    rng = 48.0
    top = np.percentile(spec_db, 99, axis=0)
    spec = np.clip((spec_db - (top - rng)) / rng, 0, 1)
    spec = (_attack_release(spec, 0.85, 0.22) ** 1.8).astype(np.float32)

    env = {k: _attack_release(_norm_robust(group_db[k], 8, 99.5), 0.7, 0.18) for k in groups}
    env["level"] = _attack_release(_norm_robust(rms_db, 8, 99.5), 0.5, 0.08)

    fl = flux / (np.percentile(flux, 99) + 1e-9)
    w = max(3, int(fps * 0.5))
    local = np.convolve(fl, np.ones(w) / w, mode="same")
    peaks = (fl > local * 1.5 + 0.08) & (fl >= np.roll(fl, 1)) & (fl >= np.roll(fl, -1))
    min_gap = int(fps * 0.18)
    pulse = np.zeros(frames, np.float32)
    last, p, n_beats = -min_gap, 0.0, 0
    decay = np.exp(-1.0 / (fps * 0.16))
    for i in range(frames):
        p *= decay
        if peaks[i] and i - last >= min_gap:
            p = max(p, min(1.0, 0.55 + fl[i] * 0.6))
            last = i
            n_beats += 1
        pulse[i] = p
    env["beat"] = pulse
    env_arr = np.stack([env[k] for k in ENV_CHANNELS], axis=1).astype(np.float32)

    speed = (3.0 + env_arr[:, 4] * 7.0 + env_arr[:, 5] * 3.0) / fps
    travel = np.concatenate([[0.0], np.cumsum(speed)]).astype(np.float32)
    return Analysis(fps, duration, frames, spec, env_arr, travel, n_beats)


# ───────────────────────────── lyrics ─────────────────────────────

SECTION_RE = re.compile(r"^\s*[\[\(]\s*(verse|chorus|bridge|intro|outro|hook|pre[- ]?chorus|refrain|"
                        r"instrumental|interlude|solo|breakdown|drop)[^\]\)]*[\]\)]\s*$", re.I)
LRC_LINE_RE = re.compile(r"^\s*((?:\[\d+:\d+(?:[.:]\d+)?\])+)(.*)$")
LRC_TS_RE = re.compile(r"\[(\d+):(\d+(?:[.:]\d+)?)\]")
LRC_WORD_RE = re.compile(r"<(\d+):(\d+(?:\.\d+)?)>")
LRC_TAG_RE = re.compile(r"^\s*\[(ti|ar):(.*)\]\s*$", re.I)


def sheet_lines(text: str) -> list[str]:
    out = []
    for raw in text.splitlines():
        s = raw.strip()
        if s and not SECTION_RE.match(s) and not LRC_TAG_RE.match(s):
            out.append(s)
    return out


def norm_word(w: str) -> str:
    return re.sub(r"[^\w']", "", w.lower()).replace("'", "")


def finalize_lines(lines: list[dict], hold: float = 0.6) -> list[dict]:
    """Make every line have words with t0/t1, plus end and hold_until."""
    lines = [l for l in lines if l.get("text", "").strip()]
    lines.sort(key=lambda l: l["start"])
    for i, ln in enumerate(lines):
        nxt = lines[i + 1]["start"] if i + 1 < len(lines) else ln["start"] + 6.0
        toks = ln["text"].split()
        words = ln.get("words") or []
        if [w["w"] for w in words] != toks:  # text edited -> fresh words
            words = [{"w": t, "t0": None, "t1": None} for t in toks]
        ln["words"] = words
        if words[0]["t0"] is None:
            words[0]["t0"] = ln["start"]
        known = [j for j, w in enumerate(words) if w["t0"] is not None]
        end_guess = min(nxt, ln["start"] + max(1.2, 0.33 * len(words)))
        if ln.get("end") and ln["end"] > ln["start"]:
            end_guess = min(nxt, ln["end"])
        anchors = known + [len(words)]
        times = [words[j]["t0"] for j in known] + [max(end_guess, words[known[-1]]["t0"] + 0.1)]
        for a in range(len(anchors) - 1):
            j0, j1, t0, t1 = anchors[a], anchors[a + 1], times[a], times[a + 1]
            span = words[j0:j1]
            wts = np.cumsum([0] + [len(w["w"]) + 1 for w in span])
            for k, w in enumerate(span):
                if w["t0"] is None:
                    w["t0"] = t0 + (t1 - t0) * wts[k] / wts[-1]
        for j, w in enumerate(words):
            if w["t1"] is None or (j + 1 < len(words) and w["t1"] > words[j + 1]["t0"] + 0.5):
                w["t1"] = words[j + 1]["t0"] if j + 1 < len(words) else max(w["t0"] + 0.25, end_guess)
            w["t1"] = max(w["t1"], w["t0"] + 0.05)
            w["t0"], w["t1"] = float(w["t0"]), float(w["t1"])
        ln["start"] = float(words[0]["t0"])
        ln["end"] = float(min(max(words[-1]["t1"], ln["start"] + 0.5), nxt))
        ln["hold_until"] = float(min(nxt, ln["end"] + hold))
    return lines


def shift_line(ln: dict, new_start: float) -> None:
    d = new_start - ln["start"]
    ln["start"] = new_start
    ln["end"] = (ln.get("end") or ln["start"] - d) + d
    for w in ln.get("words", []):
        w["t0"] += d
        w["t1"] += d


def spread_lines(sheet: list[str], duration: float) -> list[dict]:
    t0, t1 = duration * 0.06, duration * 0.94
    step = (t1 - t0) / max(1, len(sheet))
    return finalize_lines([{"start": t0 + i * step, "end": t0 + (i + 0.85) * step, "text": l, "words": []}
                           for i, l in enumerate(sheet)])


def _ts(m) -> float:
    return int(m.group(1)) * 60 + float(m.group(2).replace(":", "."))


def parse_lrc(text: str) -> tuple[list[dict], dict]:
    entries, tags = [], {}
    for raw in text.splitlines():
        tm = LRC_TAG_RE.match(raw)
        if tm:
            tags[tm.group(1).lower()] = tm.group(2).strip()
            continue
        m = LRC_LINE_RE.match(raw)
        if not m:
            continue
        stamps = [_ts(t) for t in LRC_TS_RE.finditer(m.group(1))]
        body = m.group(2).strip()
        words = []
        if LRC_WORD_RE.search(body):
            parts = LRC_WORD_RE.split(body)
            for i in range(1, len(parts) - 2, 3):
                t = int(parts[i]) * 60 + float(parts[i + 1])
                for tok in parts[i + 2].split():
                    words.append({"w": tok, "t0": t, "t1": None})
            body = re.sub(r"\s+", " ", LRC_WORD_RE.sub("", body)).strip()
        for st in stamps:
            if body:
                entries.append({"start": st, "text": body, "words": [dict(x) for x in words]})
    return finalize_lines(entries), tags


def to_lrc(lines: list[dict], title: str = "", artist: str = "") -> str:
    def ts(t):
        t = max(0.0, t)
        return f"{int(t // 60):02d}:{t % 60:05.2f}"
    out = []
    if title:
        out.append(f"[ti:{title}]")
    if artist:
        out.append(f"[ar:{artist}]")
    for ln in lines:
        out.append(f"[{ts(ln['start'])}]" + " ".join(f"<{ts(w['t0'])}>{w['w']}" for w in ln["words"]))
    return "\n".join(out) + "\n"


def map_alignment(sheet: list[str], aligned: list[tuple[str, float, float]]) -> tuple[list[dict], int, int]:
    """Map recognised/aligned word timings back onto the exact words of the lyric sheet."""
    sheet_words = [(li, tok) for li, line in enumerate(sheet) for tok in line.split()]
    a_norm = [norm_word(w) for w, _, _ in aligned]
    s_norm = [norm_word(t) for _, t in sheet_words]
    timing: list = [None] * len(sheet_words)
    sm = difflib.SequenceMatcher(a=s_norm, b=a_norm, autojunk=False)
    for tag, i0, i1, j0, j1 in sm.get_opcodes():
        if tag == "equal" or (tag == "replace" and i1 - i0 == j1 - j0):
            for k in range(i1 - i0):
                timing[i0 + k] = aligned[j0 + k][1:]
        elif tag == "replace" and j1 > j0:
            st, en = aligned[j0][1], aligned[j1 - 1][2]
            n = i1 - i0
            for k in range(n):
                timing[i0 + k] = (st + (en - st) * k / n, st + (en - st) * (k + 1) / n)
    matched = sum(t is not None for t in timing)
    lines = [{"text": l, "words": []} for l in sheet]
    for (li, tok), t in zip(sheet_words, timing):
        lines[li]["words"].append({"w": tok, "t0": t[0] if t else None, "t1": t[1] if t else None})
    prev_end = 0.0
    for ln in lines:
        known = [w["t0"] for w in ln["words"] if w["t0"] is not None]
        ln["start"] = known[0] if known else prev_end + 0.3
        if ln["words"][0]["t0"] is None:
            ln["words"][0]["t0"] = ln["start"]
        ends = [w["t1"] for w in ln["words"] if w["t1"] is not None]
        prev_end = max(ends) if ends else ln["start"] + 2.0
    return finalize_lines(lines), matched, len(sheet_words)


# ───────────────────────────── palettes ─────────────────────────────

PALETTES = {
    "Neon":   {"sky_top": "#05010f", "sky_horizon": "#3a0a5e", "sun": "#ff3d9a", "low": "#1b0b3a",
               "mid": "#00e5ff", "high": "#ff2bd6", "line": "#7af6ff", "text": "#ffffff", "highlight": "#ff5ad8"},
    "Sunset": {"sky_top": "#140428", "sky_horizon": "#c2405a", "sun": "#ffb347", "low": "#2a0a2e",
               "mid": "#ff6f3c", "high": "#ffd23f", "line": "#ffc078", "text": "#fff7ec", "highlight": "#ffd23f"},
    "Ice":    {"sky_top": "#020814", "sky_horizon": "#0d3b5c", "sun": "#bfefff", "low": "#06162a",
               "mid": "#3fa9ff", "high": "#e8fbff", "line": "#9fdcff", "text": "#ffffff", "highlight": "#7fd8ff"},
    "Toxic":  {"sky_top": "#020a04", "sky_horizon": "#0f3d1c", "sun": "#c6ff3d", "low": "#06140a",
               "mid": "#2dff8a", "high": "#e6ff5a", "line": "#9dffb8", "text": "#ffffff", "highlight": "#c6ff3d"},
    "Deep Space":  {"sky_top": "#01020a", "sky_horizon": "#0a0f2e", "sun": "#8fb8ff", "low": "#000000",
                    "mid": "#2f5bff", "high": "#ff4fd8", "line": "#d6e6ff", "text": "#ffffff", "highlight": "#8fd3ff"},
    "Supernova":   {"sky_top": "#0a0204", "sky_horizon": "#2a0a10", "sun": "#ffd27a", "low": "#000000",
                    "mid": "#d8401c", "high": "#e0a020", "line": "#fff1d6", "text": "#ffffff", "highlight": "#ffb347"},
    "Moonlight":   {"sky_top": "#03050c", "sky_horizon": "#1b2638", "sun": "#e8ecf5", "low": "#1a2620",
                    "mid": "#8c96a2", "high": "#3b4a34", "line": "#8fa3b8", "text": "#f2f4f8", "highlight": "#b8d4ff"},
    "Blood Moon":  {"sky_top": "#070203", "sky_horizon": "#2a0b0e", "sun": "#ff5a3c", "low": "#261212",
                    "mid": "#857a7e", "high": "#3d2020", "line": "#7a3a3a", "text": "#fff2ee", "highlight": "#ff6a4a"},
    "Witching Hour": {"sky_top": "#020604", "sky_horizon": "#0f2a1f", "sun": "#d8ffcf", "low": "#12241a",
                    "mid": "#84968b", "high": "#2c4a36", "line": "#5fbf8a", "text": "#f0fff4", "highlight": "#7dffb0"},
    "Bioluminescent": {"sky_top": "#02040a", "sky_horizon": "#0b1d2a", "sun": "#cfe8ff", "low": "#0d1c16",
                    "mid": "#19e6c8", "high": "#22402f", "line": "#63ffd8", "text": "#f2fffb", "highlight": "#ff4fd8"},
    "Fairy Ring":  {"sky_top": "#07031a", "sky_horizon": "#2a1450", "sun": "#ffe6a8", "low": "#16101f",
                    "mid": "#b06cff", "high": "#2f2645", "line": "#ffd36a", "text": "#fff8ee", "highlight": "#ffb347"},
    "Toadstool":   {"sky_top": "#060308", "sky_horizon": "#2a1a24", "sun": "#ffe9c7", "low": "#18130e",
                    "mid": "#ff3b2f", "high": "#33301f", "line": "#ffd27a", "text": "#fff6ea", "highlight": "#ff8a3d"},
    "Spring Meadow": {"sky_top": "#3d7fd6", "sky_horizon": "#cfe6f5", "sun": "#fff2c4", "low": "#1f4a1c",
                    "mid": "#ff6fa8", "high": "#6fbf3a", "line": "#e8f4ff", "text": "#ffffff", "highlight": "#ffd23f"},
    "Golden Hour": {"sky_top": "#3a2a6a", "sky_horizon": "#ffb47a", "sun": "#ffd9a0", "low": "#3a3a18",
                    "mid": "#ff5a4a", "high": "#b5a040", "line": "#ffcf9a", "text": "#fff8ee", "highlight": "#ffe27a"},
    "Moonflowers": {"sky_top": "#03050f", "sky_horizon": "#14203a", "sun": "#e8eeff", "low": "#0f1d16",
                    "mid": "#dfe8ff", "high": "#2a4a33", "line": "#8fa8d8", "text": "#f4f7ff", "highlight": "#b9a6ff"},
    "Outrun":      {"sky_top": "#0b0124", "sky_horizon": "#7a1a6e", "sun": "#ffb347", "low": "#0d0221",
                    "mid": "#ff2fd0", "high": "#ff2fd0", "line": "#ff3df0", "text": "#ffffff", "highlight": "#2de2ff"},
    "Etherwave":   {"sky_top": "#0a0620", "sky_horizon": "#5b3f9e", "sun": "#ffd1f5", "low": "#120b2a",
                    "mid": "#8fa0ff", "high": "#c8a6ff", "line": "#9ad8ff", "text": "#ffffff", "highlight": "#ffc6f0"},
    "Nightdrive":  {"sky_top": "#050208", "sky_horizon": "#3a0a12", "sun": "#ff6a3d", "low": "#0c0606",
                    "mid": "#ff3b2f", "high": "#ff8a3d", "line": "#ff2a2a", "text": "#fff2ec", "highlight": "#ffd27a"},
    "Etherwave Storm": {"sky_top": "#07051a", "sky_horizon": "#4a2f86", "sun": "#ffd6fa", "low": "#0d0a26",
                        "mid": "#3d3f8f", "high": "#6c55b0", "line": "#8fd3ff", "text": "#ffffff", "highlight": "#ffb8ee"},
    "Thunderhead":  {"sky_top": "#05070c", "sky_horizon": "#2c3a52", "sun": "#e8f2ff", "low": "#080b12",
                     "mid": "#2f405c", "high": "#56708f", "line": "#bcd6ff", "text": "#ffffff", "highlight": "#ffffff"},
    "Violet Rain":  {"sky_top": "#0b0414", "sky_horizon": "#5e1f6e", "sun": "#ffe1a8", "low": "#12061c",
                     "mid": "#6e2378", "high": "#a5418f", "line": "#ff9be6", "text": "#ffffff", "highlight": "#ffd27a"},
    "Club Night":   {"sky_top": "#04020a", "sky_horizon": "#1a0b30", "sun": "#b05cff", "low": "#0d0818",
                     "mid": "#ff3fb4", "high": "#3fe0ff", "line": "#7ff0ff", "text": "#ffffff", "highlight": "#ff4fc8"},
    "Sound System": {"sky_top": "#070403", "sky_horizon": "#2a1206", "sun": "#ffb238", "low": "#120a05",
                     "mid": "#ff7a1f", "high": "#ffd24a", "line": "#ffc860", "text": "#fff6e6", "highlight": "#ffcf4a"},
    "Ink Poster":   {"sky_top": "#efe8d8", "sky_horizon": "#d8ccb2", "sun": "#8a7a5c", "low": "#f6f1e6",
                     "mid": "#2a2a2a", "high": "#c0392b", "line": "#151515", "text": "#ffffff", "highlight": "#e0453a"},
    "Midnight Gold": {"sky_top": "#02030c", "sky_horizon": "#141a3a", "sun": "#ffe9b0", "low": "#0a0c18", "mid": "#ff3fb4", "high": "#cfd8ef", "line": "#ffe08a", "text": "#ffffff", "highlight": "#3fe0ff"},
    "Champagne": {"sky_top": "#0a0612", "sky_horizon": "#3a2440", "sun": "#fff0d0", "low": "#120c14", "mid": "#ffd27a", "high": "#e8dcd0", "line": "#fff3c8", "text": "#ffffff", "highlight": "#ff7ac0"},
    "Valentine": {"sky_top": "#5a1a5a", "sky_horizon": "#f07aa0", "sun": "#ffe0ea", "low": "#3a0c22", "mid": "#ff3f7a", "high": "#8a2a52", "line": "#ffc0d8", "text": "#ffffff", "highlight": "#ff0a54"},
    "Rose Night": {"sky_top": "#0c0208", "sky_horizon": "#3a0a22", "sun": "#ffd0e0", "low": "#1c0610", "mid": "#ff2a5f", "high": "#4a1028", "line": "#ff8fb0", "text": "#ffffff", "highlight": "#ff5a8a"},
    "Easter Pastel": {"sky_top": "#5aa0f0", "sky_horizon": "#cfe4fa", "sun": "#fff6d8", "low": "#2e6a2a", "mid": "#c9a7ff", "high": "#7cc858", "line": "#ffd6ec", "text": "#ffffff", "highlight": "#fff07a"},
    "Easter Morning": {"sky_top": "#6a8fd8", "sky_horizon": "#ffd8b0", "sun": "#fff0c0", "low": "#4a6a28", "mid": "#8fe0d0", "high": "#a8c858", "line": "#ffb0c8", "text": "#ffffff", "highlight": "#ffd84a"},
    "Cherry Blossom": {"sky_top": "#4a90e0", "sky_horizon": "#cddff0", "sun": "#fff4e0", "low": "#24501f", "mid": "#ff8fb8", "high": "#6ab040", "line": "#ffc8dc", "text": "#ffffff", "highlight": "#ffffff"},
    "April Showers": {"sky_top": "#6a7a8a", "sky_horizon": "#c8d0d8", "sun": "#e8eef0", "low": "#2a4a2a", "mid": "#b08fff", "high": "#5f9a48", "line": "#f0b8d8", "text": "#ffffff", "highlight": "#ffe27a"},
    "High Summer": {"sky_top": "#2f7fe0", "sky_horizon": "#a8d8ff", "sun": "#fff6cc", "low": "#3a6a1c", "mid": "#ff6a3d", "high": "#8cc030", "line": "#ffe9a0", "text": "#ffffff", "highlight": "#3f9a2a"},
    "Summer Dusk": {"sky_top": "#060818", "sky_horizon": "#3a2a5a", "sun": "#ffd8a0", "low": "#0e1a10", "mid": "#ff8a3d", "high": "#2a4a24", "line": "#e8ff8a", "text": "#ffffff", "highlight": "#3f7a2a"},
    "Autumn Gold": {"sky_top": "#4a7ac8", "sky_horizon": "#f0d0a0", "sun": "#ffe0a8", "low": "#4a2a12", "mid": "#e8682a", "high": "#8a5a2a", "line": "#c8281a", "text": "#ffffff", "highlight": "#ffc21a"},
    "Harvest Moon": {"sky_top": "#050308", "sky_horizon": "#2a1408", "sun": "#ffb050", "low": "#1a0e06", "mid": "#e0602a", "high": "#3a240e", "line": "#b0281a", "text": "#ffffff", "highlight": "#ffb82a"},
    "Winter Night": {"sky_top": "#020612", "sky_horizon": "#12243e", "sun": "#e8f2ff", "low": "#0e1a2a", "mid": "#3fe0a0", "high": "#d8e6f5", "line": "#e8f4ff", "text": "#ffffff", "highlight": "#9f7aff"},
    "Frost Morning": {"sky_top": "#5a8ac8", "sky_horizon": "#c4d6ea", "sun": "#fff6e8", "low": "#2a3a4a", "mid": "#7fb0e0", "high": "#dfe8f2", "line": "#ffffff", "text": "#ffffff", "highlight": "#b8d8ff"},
    "Christmas Eve": {"sky_top": "#02040c", "sky_horizon": "#101c34", "sun": "#ffe9a8", "low": "#0c1420", "mid": "#ff2a2a", "high": "#dfe8f5", "line": "#e8f0ff", "text": "#ffffff", "highlight": "#2aff6a"},
    "Candy Cane": {"sky_top": "#10040a", "sky_horizon": "#3a1020", "sun": "#fff0e8", "low": "#1a0a10", "mid": "#ff3a4a", "high": "#f4e8ec", "line": "#ffffff", "text": "#ffffff", "highlight": "#ffd24a"},
    "Kush": {"sky_top": "#020804", "sky_horizon": "#0f2a14", "sun": "#d8ffb0", "low": "#0a1a0a", "mid": "#b05cff", "high": "#3faa38", "line": "#8aff6a", "text": "#ffffff", "highlight": "#e6ff5a"},
    "Purple Haze": {"sky_top": "#0a0414", "sky_horizon": "#3a1a5a", "sun": "#ffd8ff", "low": "#120a1a", "mid": "#ff6ad8", "high": "#4aba3a", "line": "#c89aff", "text": "#ffffff", "highlight": "#a8ff5a"},
    "Rasta": {"sky_top": "#050403", "sky_horizon": "#2a1a06", "sun": "#ffd23f", "low": "#0c140a", "mid": "#ff3a2a", "high": "#3a9a2a", "line": "#ffd23f", "text": "#ffffff", "highlight": "#3aff5a"},
    "Vice Sunset": {"sky_top": "#1a0a3a", "sky_horizon": "#ff6a8a", "sun": "#ffd27a", "low": "#0a3a4a", "mid": "#ff3fb4", "high": "#e8c89a", "line": "#3fe0ff", "text": "#ffffff", "highlight": "#ff9a3f"},
    "Ocean Drive": {"sky_top": "#04020e", "sky_horizon": "#3a0a4a", "sun": "#ff3fb4", "low": "#041a2a", "mid": "#3fe0ff", "high": "#6a5a7a", "line": "#ff3fb4", "text": "#ffffff", "highlight": "#3fe0ff"},
    "South Beach": {"sky_top": "#3a8ae0", "sky_horizon": "#ffd0c0", "sun": "#fff0b0", "low": "#0a6a8a", "mid": "#ff5aa0", "high": "#f4dcb0", "line": "#7ff6ff", "text": "#ffffff", "highlight": "#ffcf4a"},
    "Hyperdrive": {"sky_top": "#04060f", "sky_horizon": "#1a2a5a", "sun": "#e8f4ff", "low": "#141c34", "mid": "#3f6aff", "high": "#8ab4ff", "line": "#3fe0ff", "text": "#ffffff", "highlight": "#ff3fb4"},
    "Wormhole": {"sky_top": "#08030c", "sky_horizon": "#3a1240", "sun": "#ffd8a0", "low": "#22102a", "mid": "#a03fff", "high": "#ff8a3d", "line": "#ff6a2a", "text": "#ffffff", "highlight": "#ffd23f"},
    "Mainframe": {"sky_top": "#010402", "sky_horizon": "#0a2a12", "sun": "#d8ffd8", "low": "#0a1a0e", "mid": "#1aff6a", "high": "#7aff9a", "line": "#2aff5a", "text": "#e8ffe8", "highlight": "#c8ff3a"},
    "Mono":   {"sky_top": "#000000", "sky_horizon": "#1c1c1c", "sun": "#ffffff", "low": "#0a0a0a",
               "mid": "#9a9a9a", "high": "#ffffff", "line": "#ffffff", "text": "#ffffff", "highlight": "#ffffff"},
}


SCENES = {  # scene -> (label, palettes that suit it; first is the default)
    "synthwave": ("Synthwave", ["Neon", "Sunset", "Ice", "Toxic", "Mono"]),
    "starfield": ("Starfield", ["Deep Space", "Supernova", "Ice", "Mono"]),
    "graveyard": ("Graveyard", ["Moonlight", "Blood Moon", "Witching Hour", "Mono"]),
    "mushrooms": ("Mushrooms", ["Bioluminescent", "Fairy Ring", "Toadstool"]),
    "flowers": ("Flowers", ["Spring Meadow", "Golden Hour", "Moonflowers"]),
    "road": ("Endless Road", ["Outrun", "Etherwave", "Nightdrive"]),
    "speakers": ("Speaker Stacks", ["Club Night", "Sound System", "Ink Poster"]),
    "stacks3d": ("3D Speaker Stacks", ["Club Night", "Sound System", "Violet Rain"]),
    "stage": ("Stage", ["Club Night", "Sound System", "Ink Poster"]),
    "storm": ("Etherwave Storm", ["Etherwave Storm", "Thunderhead", "Violet Rain"]),
    "seasonal": ("Seasonal", ["Cherry Blossom", "April Showers"]),     # the palettes follow the season
    "weed": ("Weed Style", ["Kush", "Purple Haze", "Rasta"]),
    "miami": ("Palm Trees Miami", ["Vice Sunset", "Ocean Drive", "South Beach"]),
    "tunnel": ("Branching Tunnel", ["Hyperdrive", "Wormhole", "Mainframe"]),
}

SEASON_PALETTES = {  # Seasonal look: season -> palettes that suit it (first is the default)
    "newyear": ["Midnight Gold", "Champagne"], "valentines": ["Valentine", "Rose Night"],
    "easter": ["Easter Pastel", "Easter Morning"], "spring": ["Cherry Blossom", "April Showers"],
    "summer": ["High Summer", "Summer Dusk"], "fall": ["Autumn Gold", "Harvest Moon"],
    "winter": ["Winter Night", "Frost Morning"], "christmas": ["Christmas Eve", "Candy Cane"],
}


def scene_palettes(scene: str, season: str = "spring") -> list:
    """The palettes that suit a look (for Seasonal, the chosen season's)."""
    if scene == "seasonal":
        return SEASON_PALETTES.get(season, SEASON_PALETTES["spring"])
    return SCENES.get(scene, SCENES["synthwave"])[1]


@dataclass
class Settings:
    scene: str = "synthwave"           # synthwave | starfield | graveyard
    mode: str = "waterfall"            # synthwave plane: waterfall | terrain
    switch_at: list = field(default_factory=list)
    palette: str = "Neon"
    title: str = ""
    artist: str = ""
    featuring: str = ""                # song details (from the file's tags, editable)
    album: str = ""
    year: str = ""
    genre: str = ""
    writers: str = ""
    producers: str = ""
    label: str = ""
    font_path: str = ""
    text_scale: float = 1.0
    progress_bar: bool = True
    title_card: bool = True
    lyric_offset: float = 0.0
    height_scale: float = 1.0
    camera_motion: float = 1.0
    bloom: float = 1.0
    reactivity: float = 1.0            # starfield/graveyard: how much the scene reacts (0 = still)
    speed: float = 1.0                 # starfield/graveyard travel speed
    vehicles: bool = True              # Branching Tunnel: cars on the tunnel floor all the way round
    tunnel_curve: float = 1.0          # Branching Tunnel: how hard the track climbs, dives and banks with the music
    tunnel_twist: float = 1.0          # Branching Tunnel: how much the tunnel spirals
    season: str = "spring"             # Seasonal look: newyear | valentines | easter | spring | summer | fall | winter | christmas
    headstones: bool = True            # graveyard props
    wisps: bool = True                 # graveyard will-o'-wisps
    bg_react: float = 1.0              # sky/sun/moon/nebula response to the music (0 = ignores it)
    bg_anim: bool = True               # clouds drift, stars twinkle, sun stripes scroll
    cam_kick: float = 1.0              # camera zoom punch / bump on beats (separate from drift)
    text_pulse: bool = True            # lyric line breathes on the beat
    underline_word: bool = False       # bar grows under the word being sung (not colour-dependent)
    stickers: list = field(default_factory=list)   # placed stickers, see stickers.py
    stacks_3d: bool = False            # Stage look: the 3D stacks instead of the line drawings
    frame: str = "square"              # square (1:1) | wide (16:9): the export size picks it, the preview follows
    export_size: list = field(default_factory=lambda: [1080, 1080])
    performers: list = field(default_factory=list)  # Stage / Speaker Stacks performers, see performers.py
    perf_style: str = "drawn"          # drawn | neon | silhouette
    perf_timing: str = "music"         # music (the song's beats) | bpm (fixed tempo)
    perf_bpm: float = 120.0
    cover: bool = False                # show the cover art in the middle of the frame (cover.py)
    cover_file: str = ""               # the image: extracted from the MP3, or one the user picked
    cover_from_mp3: bool = False       # cover_file came from the song's tags (re-extracted when the song loads)
    cover_hide_lyrics: bool = True     # the cover instead of the lyrics
    cover_motion: str = "float"        # float | pulse | shake | wobble | still
    cover_outline: str = "spectrum"    # spectrum | glow | frame | none
    cover_size: float = 0.5            # fraction of the frame's shorter side
    spectrum: bool = False             # rainbow spectrum bars on the frame's edges (spectrum.py)
    spectrum_layout: str = "corners"   # corners | wings | sides | frame
    spectrum_style: str = "bars"       # bars | lines | blocks
    spectrum_colors: str = "rainbow"   # rainbow | cycle | palette
    spectrum_c1: str = "#ff3fb4"       # custom gradient, lows to highs
    spectrum_c2: str = "#3fe0ff"
    spectrum_bars: int = 48
    spectrum_height: float = 0.15      # how far the bars reach in, fraction of the shorter side
    spectrum_opacity: float = 0.7 
    spectrum_react: float = 1.0        # beat pulse
    spectrum_glow: bool = True
    scribbles: bool = False            # "crazy nonsense" scribble layers behind everything (scribbles.py)
    scribble_style: str = "chalk"      # chalk | palette | drawn
    scribble_layers: int = 3
    scribble_opacity: float = 1.0
    scribble_speed: float = 1.0
    scribble_react: float = 1.0
    crowd: bool = False                # silhouette crowd along the bottom, bopping to the music
    crowd_style: str = "rave"          # rave | concert
    crowd_rows: int = 2                # 1-3 rows for depth
    crowd_height: float = 0.26         # front row height, fraction of the frame
    crowd_bop: float = 1.0             # how much they bop (0 = still)
    crowd_color: str = "black"         # black | palette
    credits: bool = False              # credits roll over the last seconds of the video
    credits_text: str = ""
    credits_secs: float = 10.0
    credits_dim: float = 0.6           # how much the scene darkens behind the credits
    fx_grain: float = 0.0              # output filters, applied to the finished frame
    fx_vignette: float = 0.0
    fx_glow: float = 0.0
    fx_aberration: float = 0.0
    fx_vhs: float = 0.0
    fx_flash: float = 0.0
    fx_grade: str = "none"             # none | warm | cool | bw | sepia | faded | punchy
    fx_grade_amt: float = 1.0


GRADES = [("none", "None"), ("warm", "Warm"), ("cool", "Cool"), ("bw", "Black & white"), ("sepia", "Sepia"),
          ("faded", "Faded film"), ("punchy", "Punchy")]
FX_KEYS = ("fx_grain", "fx_vignette", "fx_glow", "fx_aberration", "fx_vhs", "fx_flash")
FX_PRESETS = {  # name -> values (anything not listed goes to 0 / none)
    "Film": dict(fx_grain=0.45, fx_vignette=0.45, fx_grade="faded", fx_grade_amt=0.6, fx_glow=0.15),
    "VHS": dict(fx_vhs=0.7, fx_aberration=0.35, fx_grain=0.3, fx_grade="warm", fx_grade_amt=0.4),
    "Dreamy": dict(fx_glow=0.7, fx_vignette=0.3, fx_grade="faded", fx_grade_amt=0.5),
    "Club": dict(fx_flash=0.6, fx_aberration=0.5, fx_grade="punchy", fx_grade_amt=0.8, fx_vignette=0.25),
    "Noir": dict(fx_grade="bw", fx_grade_amt=1.0, fx_grain=0.5, fx_vignette=0.6),
}


def fx_active(st: Settings) -> bool:
    return any(getattr(st, k) > 0.001 for k in FX_KEYS) or (st.fx_grade != "none" and st.fx_grade_amt > 0.001)


def artist_line(st) -> str:
    return st.artist + (f" feat. {st.featuring}" if st.featuring and st.artist else st.featuring if st.featuring else "")


def default_credits(st) -> str:
    """Credits template filled from the song details; empty roles are skipped when the roll is drawn."""
    album = " · ".join(x for x in (st.album, st.year) if x)
    return (f"# {st.title or 'Thanks for listening'}\n\nPerformed by: {st.artist}\n"
            f"Featuring: {st.featuring}\nWritten by: {st.writers}\nProduced by: {st.producers}\n"
            f"Mixed by: \nFrom: {album}\nLabel: {st.label}\nVideo by: \n\nThanks for watching")


def mode_at(t: float, settings: Settings, xfade: float = 1.2) -> float:
    m = 1.0 if settings.mode == "terrain" else 0.0
    for ts in sorted(settings.switch_at):
        if t < ts:
            break
        target = 1.0 - round(m)
        x = min(max((t - ts) / xfade, 0.0), 1.0)
        m = m + (target - m) * (x * x * (3 - 2 * x))
    return m


FRAMES = {"square": 1.0, "wide": 16 / 9, "tall": 9 / 16}


def frame_aspect(settings) -> float:
    """Width / height of the frame."""
    return FRAMES.get(getattr(settings, "frame", "square"), 1.0)


def frame_dims(short: int, frame: str) -> tuple[int, int]:
    """(width, height) in pixels for a frame whose shorter side is `short`; rounded to even numbers for encoders."""
    a = FRAMES.get(frame, 1.0)
    w, h = (short * a, short) if a >= 1 else (short, short / a)
    return int(round(w / 2) * 2), int(round(h / 2) * 2)


# looks that don't suit a frame shape: (look, frame) -> (level, message). "warn" shows ⚠, "info" shows ℹ.
FRAME_NOTES = {
    ("speakers", "tall"): ("warn", "Speaker Stacks is cramped in a vertical frame: the two stacks nearly meet in the "
                                   "middle and performers overlap them. Lower Stack size on the Look tab to about "
                                   "0.75, or use the Stage look, which fits vertical video better."),
    ("stacks3d", "tall"): ("warn", "3D Speaker Stacks is cramped in a vertical frame: the two stacks nearly meet in "
                                   "the middle and performers overlap them. Lower Stack size on the Look tab to about "
                                   "0.75, or use the Stage look, which fits vertical video better."),
    ("stage", "tall"): ("info", "In a vertical frame about three performers fit side by side; with a whole band, "
                                "drag a few of them further back on the Performers tab."),
}


def frame_note(scene: str, frame: str):
    """(level, message) when this look doesn't suit this frame shape, else None."""
    return FRAME_NOTES.get((scene, frame))
