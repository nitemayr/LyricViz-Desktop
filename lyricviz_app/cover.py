"""Cover art floating in the middle of the frame, moving with the music.

Motions: float (a slow drift and tilt), pulse (grows on every beat), shake (jolts with the bass), wobble (rocks
on the beat), still. Outline: spectrum bars growing out of all four edges (top
and bottom mirrored corner to corner, the sides like wings; spectrum.draw_around), a glow in the palette's
highlight colour that pulses with the beat, a thin frame, or none. Rounded corners and a soft shadow. Pure function of time, so preview and export match.
"""
from __future__ import annotations

import math
import random
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen

MOTIONS = [("float", "Float"), ("pulse", "Pulse on the beat"), ("shake", "Shake with the bass"),
           ("wobble", "Wobble on the beat"), ("still", "Still")]
OUTLINES = [("spectrum", "Spectrum bars off its edges"), ("glow", "Pulsing glow"), ("frame", "Thin frame"),
            ("none", "None")]


@lru_cache(maxsize=8)
def _image(path: str, mtime: float, px: int) -> QImage | None:
    img = QImage(path)
    if img.isNull():
        return None
    return img.scaled(px, px, Qt.KeepAspectRatio, Qt.SmoothTransformation)


def available(settings) -> bool:
    f = getattr(settings, "cover_file", "")
    return bool(getattr(settings, "cover", False) and f and Path(f).is_file())


def hides_lyrics(settings) -> bool:
    return available(settings) and bool(getattr(settings, "cover_hide_lyrics", True))


def draw(p: QPainter, W: int, H: int, t: float, settings, palette: dict, analysis=None, beat=0.0, bass=0.0):
    if not available(settings):
        return
    path = settings.cover_file
    U = min(W, H)
    size = float(settings.cover_size)
    if not settings.cover_hide_lyrics:      # lyrics sit above: keep the cover clear of two wrapped rows
        size = min(size, 0.3 if settings.cover_outline == "spectrum" else 0.46)
    side = max(16, int(U * size))
    img = _image(path, Path(path).stat().st_mtime, side)
    if img is None:
        return
    from . import performers                        # the shared beat clock
    B = performers.beat_clock(analysis, t, None) if analysis is not None else t * 2.0
    ph = B - math.floor(B)
    hit = math.exp(-ph * 5.0)
    m = settings.cover_motion
    sc, rot, dx, dy = 1.0, 0.0, 0.0, 0.0
    if m == "float":
        dy = math.sin(t * 0.9) * 0.018 * U
        dx = math.sin(t * 0.55) * 0.010 * U
        rot = math.sin(t * 0.7) * 2.0
        sc = 1.0 + 0.02 * beat
    elif m == "pulse":
        sc = 1.0 + 0.07 * hit + 0.03 * bass
    elif m == "shake":
        rnd = random.Random(int(t * 30))
        k = 0.012 * U * (0.3 * bass + 1.2 * bass * bass)
        dx, dy = rnd.uniform(-1, 1) * k, rnd.uniform(-1, 1) * k
        rot = rnd.uniform(-1, 1) * 2.5 * bass
        sc = 1.0 + 0.03 * hit
    elif m == "wobble":
        rot = 5.0 * math.sin(math.pi * B) * (0.4 + 0.6 * hit)
        sc = 1.0 + 0.03 * hit
    cx = W / 2 + dx
    cy = (H * 0.5 if settings.cover_hide_lyrics else (max(H * 0.5, U * 0.33 + side * 0.9) if settings.cover_outline == "spectrum" else max(H * 0.5, U * 0.42 + side / 2))) + dy
    w, h = img.width(), img.height()
    radius = min(w, h) * 0.035
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.translate(cx, cy)
    p.rotate(rot)
    p.scale(sc, sc)
    rect = QRectF(-w / 2, -h / 2, w, h)
    hl = QColor(palette.get("highlight", "#ff4fc8"))
    if settings.cover_outline == "spectrum":         # rainbow bars growing out of all four edges
        from . import spectrum
        spectrum.draw_around(p, w, h, t, settings, palette, analysis, beat)
    # soft shadow
    for i in range(6):
        g = (6 - i) / 6
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, int(28 * g)))
        grow = U * 0.004 * (i + 1)
        p.drawRoundedRect(rect.translated(U * 0.006, U * 0.012).adjusted(-grow, -grow, grow, grow), radius + grow, radius + grow)
    # glow outline: rings that brighten and widen with the beat
    if settings.cover_outline == "glow":
        strength = 0.35 + 0.65 * hit
        for i in range(7, 0, -1):
            c = QColor(hl)
            c.setAlpha(int(255 * strength * (0.5 / i) ** 1.1))
            pen = QPen(c, U * 0.004 * i * (1.0 + 0.6 * hit))
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(rect, radius, radius)
    clip = QPainterPath()
    clip.addRoundedRect(rect, radius, radius)
    p.setClipPath(clip)
    p.drawImage(rect, img)
    p.setClipping(False)
    if settings.cover_outline == "glow":
        c = QColor(hl).lighter(130)
        p.setPen(QPen(c, max(1.5, U * 0.003)))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(rect, radius, radius)
    elif settings.cover_outline in ("frame", "spectrum"):
        p.setPen(QPen(QColor(palette.get("text", "#ffffff")), max(1.5, U * 0.004)))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(rect, radius, radius)
    p.restore()
