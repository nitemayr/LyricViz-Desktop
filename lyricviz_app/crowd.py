"""Crowd silhouettes along the bottom of the frame that bop to the music.

Strips live in lyricviz_app/crowd/<style>_<n>.png (1 = front row, bigger people; 5 = far back, denser).
Each strip is stored as black bodies with white outline lines; it's recoloured per palette at draw time.
The row is cut into vertical slices of roughly one person each. Every person has fixed traits (seeded), so the
crowd reads as people rather than a block moving with the background:
- a reaction delay (about 60-170 ms with their inertia), varying smoothly along the row so neighbours are close but not identical and the
  timing ripples across the crowd; rows further back are a touch later and looser
- body inertia: snappy people bounce sharply, heavier ones rise and settle slowly
- a style: most bounce on every beat, some nod with the bass, a few jump bigger
- an idle sway with its own speed, for quiet passages
Pure function of time (preview = export): the delayed, smoothed envelopes are read from the analysis.
"""
from __future__ import annotations

import math
import random
from functools import lru_cache
from pathlib import Path

import numpy as np
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter

DIR = Path(__file__).resolve().parent / "crowd"
STYLES = [("rave", "Rave crowd"), ("concert", "Concert crowd")]
COLOURS = [("black", "Black with white outlines"), ("palette", "Palette shade with neon outlines")]
# rows -> list of (strip number, depth); drawn back to front
ROW_SETS = {1: [(1, 0)], 2: [(3, 1), (1, 0)], 3: [(5, 2), (3, 1), (1, 0)]}
HEIGHT_K = [1.0, 0.72, 0.55]     # row height relative to the front row
LIFT_K = [0.0, 0.5, 0.8]         # how far up the row's base sits (it's hidden behind the row in front)
HAZE_K = [0.0, 0.28, 0.45]       # fade toward the horizon colour with distance
BOP_K = [1.0, 0.7, 0.5]


@lru_cache(maxsize=16)
def _strip(style: str, n: int) -> np.ndarray | None:
    p = DIR / f"{style}_{n}.png"
    if not p.exists():
        return None
    img = QImage(str(p)).convertToFormat(QImage.Format_RGBA8888)
    w, h = img.width(), img.height()
    arr = np.frombuffer(img.constBits(), np.uint8, img.sizeInBytes()).reshape(h, img.bytesPerLine())[:, :w * 4]
    return arr.reshape(h, w, 4).copy()


def _rgb(c: QColor) -> np.ndarray:
    return np.array([c.red(), c.green(), c.blue()], np.float32)


@lru_cache(maxsize=24)
def _row_image(style: str, n: int, depth: int, width: int, height: int, body: str, line: str, haze: str) -> QImage | None:
    """The strip recoloured, scaled to `height` and tiled/cropped to `width`, as a QImage (cached)."""
    arr = _strip(style, n)
    if arr is None or height < 2:
        return None
    k = HAZE_K[depth]
    body_c = _rgb(QColor(body)) * (1 - k) + _rgb(QColor(haze)) * k
    line_c = _rgb(QColor(line)) * (1 - k * 0.8) + _rgb(QColor(haze)) * k * 0.8
    lm = arr[:, :, 0:1].astype(np.float32) / 255.0
    rgb = body_c * (1 - lm) + line_c * lm
    out = np.dstack([rgb.clip(0, 255).astype(np.uint8), arr[:, :, 3]])
    src = QImage(out.data, out.shape[1], out.shape[0], out.shape[1] * 4, QImage.Format_RGBA8888).copy()
    sw = max(1, round(src.width() * height / src.height()))
    scaled = src.scaled(sw, height, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    # tile (mirrored every other copy) and crop, offset per depth so rows don't line up
    res = QImage(width, height, QImage.Format_RGBA8888_Premultiplied)
    res.fill(Qt.transparent)
    p = QPainter(res)
    x = -int(sw * (0.17 + 0.29 * depth)) % sw - sw
    flip = False
    while x < width:
        img = scaled.mirrored(True, False) if flip else scaled
        p.drawImage(x, 0, img)
        x += sw
        flip = not flip
    p.end()
    return res


@lru_cache(maxsize=32)
def _people(n_cols: int, depth: int, fps: int) -> dict:
    """Per-person traits for one row (deterministic)."""
    rnd = random.Random(97 + depth * 31 + n_cols)
    # smooth noise along the row: neighbours share timing, groups drift apart
    knots = [rnd.random() for _ in range(n_cols // 4 + 3)]
    def smooth(c):
        x = c / 4.0
        i, f = int(x), x - int(x)
        f = f * f * (3 - 2 * f)
        return knots[i] * (1 - f) + knots[i + 1] * f
    lag = np.array([0.02 + 0.07 * smooth(c) + rnd.uniform(0.0, 0.025) + 0.015 * depth for c in range(n_cols)])
    style = np.array([0 if r < 0.72 else (1 if r < 0.9 else 2) for r in (rnd.random() for _ in range(n_cols))])
    tau = np.array([rnd.uniform(0.04, 0.08) if s == 2 else
                    rnd.uniform(0.2, 0.32) if s == 1 else rnd.uniform(0.045, 0.13) for s in style])
    tau += 0.015 * depth
    amp = np.array([rnd.uniform(0.35, 1.0) * (1.35 if s == 2 else 0.8 if s == 1 else 1.0) for s in style])
    sway_f = np.array([rnd.uniform(0.45, 1.25) for _ in range(n_cols)]) * math.tau
    sway_ph = np.array([rnd.uniform(0, math.tau) for _ in range(n_cols)])
    # causal smoothing kernel per person: k frames back from (t - lag), weight exp(-k/fps/tau)
    K = int(math.ceil(4 * tau.max() * fps)) + 1
    k = np.arange(K, dtype=np.float64)
    w = np.exp(-k[None, :] / fps / tau[:, None])
    w /= w.sum(1, keepdims=True)
    return dict(lag=lag, style=style, amp=amp, sway_f=sway_f, sway_ph=sway_ph, k=k, w=w)


def _delayed(env: np.ndarray, fps: int, t: float, people: dict) -> np.ndarray:
    """Each person's view of a 1-D envelope: delayed by their lag and smoothed by their inertia (linear interp)."""
    pos = t * fps - people["lag"][:, None] * fps - people["k"][None, :]
    pos = np.clip(pos, 0, len(env) - 1)
    i0 = np.floor(pos).astype(np.int64)
    i1 = np.minimum(i0 + 1, len(env) - 1)
    fr = pos - i0
    v = env[i0] * (1 - fr) + env[i1] * fr
    return (v * people["w"]).sum(1)


def draw(p: QPainter, size: int, t: float, beat: float, bass: float, settings, palette: dict, analysis=None,
         width: int | None = None, height: int | None = None):
    """size: the frame's shorter side (the crowd scales with it); width/height: the frame (default square).
    The crowd stands on the bottom edge and fills the width."""
    W = width or size
    H = height or size
    rows = ROW_SETS.get(int(settings.crowd_rows), ROW_SETS[2])
    front_h = settings.crowd_height * size
    if settings.crowd_color == "palette":
        body = QColor(palette["sky_top"]).darker(170).name()
        line = palette["line"]
    else:
        body, line = "#060608", "#e6e6e6"
    haze = QColor(palette["sky_horizon"]).darker(140).name()
    bop = settings.crowd_bop
    for strip_n, depth in rows:
        h = int(front_h * HEIGHT_K[depth])
        img = _row_image(settings.crowd_style, strip_n, depth, W, h, body, line, haze)
        if img is None:
            continue
        top = H - front_h * LIFT_K[depth] - h
        amp = bop * h * 0.085 * BOP_K[depth]
        n_cols = max(8, int(W / max(h * 0.32, 8)))
        cw = W / n_cols
        ppl = _people(n_cols, depth, analysis.fps if analysis is not None else 30)
        if analysis is not None:
            b_beat = _delayed(analysis.env[:, 5], analysis.fps, t, ppl)
            b_bass = _delayed(analysis.env[:, 0], analysis.fps, t, ppl)
            b_level = _delayed(analysis.env[:, 4], analysis.fps, t, ppl)
        else:   # no analysis (shouldn't happen): fall back to the shared values
            b_beat = np.full(n_cols, beat); b_bass = np.full(n_cols, bass); b_level = np.full(n_cols, bass)
        drive = np.where(ppl["style"] == 1, b_bass * 0.9 + b_beat * 0.2,           # nodders follow the bass
                         np.where(ppl["style"] == 2, np.sqrt(np.clip(b_beat, 0, 1)), b_beat))   # jumpers: big hops
        if depth > 0:
            drive = drive * 0.7 + b_bass * 0.3                                       # back rows a touch looser
        sway = 0.12 * np.sin(t * ppl["sway_f"] + ppl["sway_ph"]) * (0.25 + b_level)
        offs = amp * (ppl["amp"] * drive + 0.1 * b_bass + sway)
        for c in range(n_cols):
            off = float(offs[c])
            x0 = c * cw
            src = QRectF(x0, 0, cw + 1, h)
            p.drawImage(QRectF(x0, top - off, cw + 1, h), img, src)
            if depth == 0 and off > 0:   # keep the front row's base glued to the bottom edge
                p.fillRect(QRectF(x0, top - off + h - 2, cw + 1, off + 3), QColor(body))
