"""Crowd silhouettes along the bottom of the frame that bop to the music.

Strips live in lyricviz_app/crowd/<style>_<n>.png (1 = front row, bigger people; 5 = far back, denser).
Each strip is stored as black bodies with white outline lines; it's recoloured per palette at draw time.
The row is cut into vertical slices of roughly one person each, and every slice hops by its own amount
on the beat, so the crowd bops rather than moving as one block. Pure function of time (preview = export).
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


def _weights(n_cols: int, seed: int) -> list[tuple[float, float]]:
    rnd = random.Random(seed)
    return [(rnd.uniform(0.35, 1.0), rnd.uniform(0, math.tau)) for _ in range(n_cols)]


def draw(p: QPainter, size: int, t: float, beat: float, bass: float, settings, palette: dict):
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
        img = _row_image(settings.crowd_style, strip_n, depth, size, h, body, line, haze)
        if img is None:
            continue
        top = size - front_h * LIFT_K[depth] - h
        amp = bop * h * 0.085 * BOP_K[depth]
        n_cols = max(8, int(size / max(h * 0.32, 8)))
        cw = size / n_cols
        drive = beat if depth == 0 else beat * 0.6 + bass * 0.4   # back rows a touch looser
        for c, (wt, ph) in enumerate(_weights(n_cols, 97 + depth)):
            off = amp * (wt * drive + 0.25 * bass + 0.12 * math.sin(t * 4.2 + ph) * (0.3 + bass))
            x0 = c * cw
            src = QRectF(x0, 0, cw + 1, h)
            p.drawImage(QRectF(x0, top - off, cw + 1, h), img, src)
            if depth == 0 and off > 0:   # keep the front row's base glued to the bottom edge
                p.fillRect(QRectF(x0, top - off + h - 2, cw + 1, off + 3), QColor(body))
