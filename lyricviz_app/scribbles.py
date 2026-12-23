"""Scribble layers: "crazy nonsense" behind everything, from the grawlix sheets in scribbles/.

Up to three layers of scribble tiles (scattered, turned and sized at random) at different depths: the far one
faint and slow, the near one stronger and faster. They drift, "boil" like hand-drawn animation (a small jitter
eight times a second), and flash with the music: the far layer with the bass, the middle with the mids, the
near one with the beat. Drawn as chalk (light strokes, for dark looks), as drawn (the original ink), or in the
palette's colours. Pure function of time, so preview and export match.
"""
from __future__ import annotations

import math
import random
from functools import lru_cache
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QTransform

DIR = Path(__file__).resolve().parent / "scribbles"
STYLES = [("chalk", "Chalk (light strokes)"), ("palette", "Palette colours"), ("drawn", "As drawn (dark ink)")]
LAYERS = [  # depth: base opacity, tile size (fraction of the shorter side), drift speed, which band it flashes with
    {"alpha": 0.08, "tile": 0.42, "speed": 0.010, "band": 0, "dir": (1.0, 0.35), "fill": 0.55},
    {"alpha": 0.13, "tile": 0.58, "speed": 0.018, "band": 2, "dir": (-0.8, 0.5), "fill": 0.45},
    {"alpha": 0.20, "tile": 0.78, "speed": 0.030, "band": 5, "dir": (0.6, -0.6), "fill": 0.35},
]


@lru_cache(maxsize=1)
def tiles() -> list[str]:
    return sorted(str(p) for p in DIR.glob("scribble-*.png"))


@lru_cache(maxsize=48)
def _tile(path: str, style: str, c1: str, c2: str, k: int) -> QImage:
    img = QImage(path).convertToFormat(QImage.Format_RGBA8888)
    if style == "drawn":
        return img
    w, h = img.width(), img.height()
    a = np.frombuffer(img.constBits(), np.uint8, img.sizeInBytes()).reshape(h, img.bytesPerLine())[:, :w * 4]
    a = a.reshape(h, w, 4).copy()
    col = QColor(c1 if k % 2 == 0 else c2)
    if style == "chalk":
        col = QColor(240, 236, 228)
    a[..., 0], a[..., 1], a[..., 2] = col.red(), col.green(), col.blue()
    return QImage(a.data, w, h, w * 4, QImage.Format_RGBA8888).copy()


@lru_cache(maxsize=12)
def _layer(i: int, W: int, H: int, style: str, c1: str, c2: str) -> QImage:
    """One layer, drawn once: a field of scattered tiles 1.5x the frame, so it can drift and wrap."""
    L = LAYERS[i]
    U = min(W, H)
    tw = int(U * L["tile"])
    fw, fh = int(W * 1.5), int(H * 1.5)
    img = QImage(fw, fh, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    rnd = random.Random(1000 + i)
    names = tiles()
    if not names:
        p.end()
        return img
    cols, rows = max(2, math.ceil(fw / (tw * 1.15))), max(2, math.ceil(fh / (tw * 1.15)))
    k = 0
    for r in range(rows):
        for c in range(cols):
            if rnd.random() > L["fill"]:              # leave gaps, so each scribble reads on its own
                continue
            name = names[rnd.randrange(len(names))]
            t = _tile(name, style, c1, c2, k)
            k += 1
            s = tw * rnd.uniform(0.75, 1.2) / max(t.width(), t.height())
            cx = (c + rnd.uniform(-0.3, 0.3)) * fw / cols
            cy = (r + rnd.uniform(-0.3, 0.3)) * fh / rows
            for ox in (-fw, 0, fw):          # wrap at the edges, so drifting never shows a seam
                for oy in (-fh, 0, fh):
                    x, y = cx + ox, cy + oy
                    if -tw < x < fw + tw and -tw < y < fh + tw:
                        p.save()
                        p.translate(x, y)
                        p.rotate(rnd.uniform(-25, 25) if (ox, oy) == (0, 0) else 0)
                        p.scale(s, s)
                        p.drawImage(QPointF(-t.width() / 2, -t.height() / 2), t)
                        p.restore()
    p.end()
    return img


def draw(p: QPainter, W: int, H: int, t: float, settings, palette: dict, analysis=None):
    n = int(getattr(settings, "scribble_layers", 3))
    if not getattr(settings, "scribbles", False) or n <= 0:
        return
    style = getattr(settings, "scribble_style", "chalk")
    opacity = float(getattr(settings, "scribble_opacity", 1.0))
    speed = float(getattr(settings, "scribble_speed", 1.0))
    react = float(getattr(settings, "scribble_react", 1.0))
    env = None
    if analysis is not None:
        f = min(max(int(t * analysis.fps), 0), analysis.frames - 1)
        env = analysis.env[f]
    U = min(W, H)
    boil = math.floor(t * 8.0)                               # hand-drawn "boil": a new jitter 8 times a second
    p.save()
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    for i in range(min(n, len(LAYERS))):
        L = LAYERS[i] if n == 3 else LAYERS[[0, 2][i] if n == 2 else 1]
        li = LAYERS.index(L)
        img = _layer(li, W, H, style, palette["line"], palette["highlight"])
        pulse = float(env[L["band"]]) if env is not None else 0.0
        a = L["alpha"] * opacity * (0.75 + 0.9 * pulse * react)
        if a <= 0.003:
            continue
        rnd = random.Random(boil * 31 + li)
        jx, jy = rnd.uniform(-1, 1) * U * 0.004, rnd.uniform(-1, 1) * U * 0.004
        dx, dy = L["dir"]
        travel = t * L["speed"] * speed * U
        ox = (travel * dx + jx) % (W * 1.5)
        oy = (travel * dy + jy) % (H * 1.5)
        p.setOpacity(min(a, 1.0))
        tr = QTransform()
        tr.translate(W / 2, H / 2)
        tr.rotate(rnd.uniform(-0.5, 0.5) + math.sin(t * 0.07 + li) * 2.0)
        tr.translate(-W / 2, -H / 2)
        p.setTransform(tr)
        for gx in (-1, 0):                                   # the wrapped field, tiled twice each way
            for gy in (-1, 0):
                p.drawImage(QPointF(ox + gx * W * 1.5 - W * 0.25, oy + gy * H * 1.5 - H * 0.25), img)
    p.restore()
