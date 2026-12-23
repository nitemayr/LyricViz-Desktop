"""Spectrum bars: a rainbow audio visualiser tied to the edges of the frame, over any look.

Layouts:
  corners - bars hang from the top edge (lows at the left) and rise from the bottom edge (lows at the right),
            so the two mirror each other corner to corner
  wings   - top and bottom, mirrored out from the middle like wings (lows in the centre, highs at the sides)
  sides   - the same idea on the left and right edges (bars reach in towards the middle)
  frame   - corners and sides together, all four edges

The bars pulse with the beat and carry small peak caps that fall back slowly. Heights scale with the shorter
side of the frame, positions with each edge's length, so square, wide and tall frames all work. Pure function
of time (the caps look back a fixed half second), so preview and export match.
"""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QPainter

LAYOUTS = [("corners", "Top and bottom, mirrored corner to corner"), ("wings", "Top and bottom, wings from the middle"),
           ("sides", "Left and right, mirrored"), ("frame", "All four edges")]
STYLES = [("bars", "Bars"), ("lines", "Thin lines"), ("blocks", "LED blocks")]
COLOURS = [("rainbow", "Rainbow"), ("cycle", "Rainbow, cycling"), ("palette", "The look's colours"),
           ("fire", "Fire"), ("ice", "Ice"), ("neon", "Neon pink and cyan"), ("white", "White"),
           ("custom", "Custom gradient…")]
GRADIENTS = {"fire": ("#ff2a10", "#ffe24a"), "ice": ("#2f5bff", "#c8f6ff"), "neon": ("#ff3fb4", "#3fe0ff"),
             "white": ("#ffffff", "#ffffff")}
CAP_LOOK = 15            # frames looked back for the peak caps
CAP_FALL = 0.035         # how far a cap falls per frame


def _levels(analysis, t: float, n: int) -> tuple[np.ndarray, np.ndarray]:
    """Bar heights 0..1 and their peak caps for n bars, interpolated between analysis frames."""
    spec = analysis.spec
    f = min(max(t * analysis.fps, 0.0), analysis.frames - 1)
    i0 = int(f)
    i1 = min(i0 + 1, analysis.frames - 1)
    k = f - i0
    cur = spec[i0] * (1 - k) + spec[i1] * k
    lo = max(0, i0 - CAP_LOOK)
    past = spec[lo:i0 + 1] - CAP_FALL * np.arange(i0 - lo, -1, -1)[:, None]
    cap = np.maximum(past.max(axis=0), cur)
    src = np.linspace(0, 1, len(cur))
    dst = np.linspace(0, 1, n)
    # the top octaves are quiet in most mixes: lift them a little so the far end of the rainbow moves too
    tilt = 1.0 + 0.6 * dst
    return (np.clip(np.interp(dst, src, cur) * tilt, 0, 1), np.clip(np.interp(dst, src, cap) * tilt, 0, 1))


def _colour(i: int, n: int, t: float, mode: str, palette, alpha: float, settings=None) -> QColor:
    x = i / max(1, n - 1)
    if mode in ("palette", "custom") or mode in GRADIENTS:
        if mode == "palette":
            a, b = QColor(palette["mid"]), QColor(palette["high"])
        elif mode == "custom":
            a, b = QColor(settings.spectrum_c1), QColor(settings.spectrum_c2)
        else:
            a, b = (QColor(c) for c in GRADIENTS[mode])
        c = QColor.fromRgbF(a.redF() + (b.redF() - a.redF()) * x, a.greenF() + (b.greenF() - a.greenF()) * x,
                            a.blueF() + (b.blueF() - a.blueF()) * x)
    else:
        hue = x * 0.83 + (t * 0.06 if mode == "cycle" else 0.0)
        c = QColor.fromHsvF(hue % 1.0, 0.85, 1.0)
    c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c


def _edge(p: QPainter, length: float, depth: float, lv: np.ndarray, cap: np.ndarray, settings, palette, t: float,
          pulse: float, order: np.ndarray, glow: bool):
    """One row of bars along an edge, drawn in local coordinates: x along the edge, y into the frame (down)."""
    n = len(order)
    style = settings.spectrum_style
    slot = length / n
    w = slot * (0.28 if style == "lines" else 0.6)
    op = float(settings.spectrum_opacity)
    block = max(2.0, depth * 0.07)
    for j in range(n):
        i = order[j]
        h = depth * (0.04 + 0.96 * lv[i]) * pulse
        x = j * slot + (slot - w) / 2
        col = _colour(i, len(lv), t, settings.spectrum_colors, palette, op, settings)
        if glow:
            g = QColor(col)
            g.setAlphaF(op * 0.22 * (0.4 + lv[i]))
            p.fillRect(QRectF(x - w * 0.6, 0, w * 2.2, h * 1.08), g)
        if style == "blocks":
            y = 0.0
            while y + block * 0.7 <= h:
                p.fillRect(QRectF(x, y, w, block * 0.7), col)
                y += block
        else:
            p.fillRect(QRectF(x, 0, w, h), col)
        if style != "lines":
            c = depth * (0.04 + 0.96 * cap[i]) * pulse
            cc = QColor(col).lighter(150)
            cc.setAlphaF(op)
            p.fillRect(QRectF(x, c + depth * 0.012, w, max(1.5, depth * 0.022)), cc)


def draw_around(p: QPainter, w: float, h: float, t: float, settings, palette, analysis, beat: float):
    """Bars growing out of the cover's edges, in the cover's own (centred, already moved) coordinates.

    The top row grows up with the lows at its left corner, the bottom row grows down with the lows at its right
    corner (the two mirror each other corner to corner), and the sides spread out left and right like wings.
    """
    if analysis is None:
        return
    side = min(w, h)
    n = max(12, min(64, int(settings.spectrum_bars) // 2))
    depth = side * 0.34
    pulse = 1.0 + 0.18 * beat * float(settings.spectrum_react)
    lv, cap = _levels(analysis, t, n)
    order = np.arange(n)
    gap = side * 0.018
    p.save()
    p.setRenderHint(QPainter.Antialiasing, False)
    for ox, oy, rot, sx, sy, length in ((-w / 2, -h / 2 - gap, 0, 1, -1, w),     # top: up, lows at the left
                                        (w / 2, h / 2 + gap, 0, -1, 1, w),       # bottom: down, lows at the right
                                        (-w / 2 - gap, h / 2, -90, 1, -1, h),    # left wing, lows at the bottom
                                        (w / 2 + gap, -h / 2, 90, 1, -1, h)):    # right wing, lows at the top
        p.save()
        p.translate(ox, oy)
        p.rotate(rot)
        p.scale(sx, sy)
        _edge(p, length, depth, lv, cap, settings, palette, t, pulse, order, bool(settings.spectrum_glow))
        p.restore()
    p.restore()


def top_reach(settings, U: float) -> float:
    """How far bars on the top edge can reach down at their peak (the lyrics start below this)."""
    if not settings.spectrum or settings.spectrum_layout == "sides":
        return 0.0
    return U * float(settings.spectrum_height) * (1.0 + 0.18 * float(settings.spectrum_react)) * 1.04


def draw(p: QPainter, W: int, H: int, t: float, settings, palette, analysis, beat: float):
    if not settings.spectrum or analysis is None:
        return
    U = min(W, H)
    n = int(settings.spectrum_bars)
    layout = settings.spectrum_layout
    depth = U * float(settings.spectrum_height)
    pulse = 1.0 + 0.18 * beat * float(settings.spectrum_react)
    glow = bool(settings.spectrum_glow)
    p.save()
    p.setRenderHint(QPainter.Antialiasing, False)
    edges = []      # (origin x, origin y, rotation, edge length, bar order)
    if layout in ("corners", "frame", "wings"):
        if layout == "wings":
            half = n // 2
            lv, cap = _levels(analysis, t, half)
            order = np.concatenate([np.arange(half)[::-1], np.arange(half)])     # lows meet in the middle
        else:
            lv, cap = _levels(analysis, t, n)
            order = np.arange(n)
        edges.append((0, 0, 0, W, order, lv, cap, 1.0))                  # top edge, hanging down, lows at the left
        edges.append((W, H, 180, W, order, lv, cap, 1.0))                # bottom edge, rising, lows at the right
    if layout in ("sides", "frame"):
        m = max(8, int(round(n * H / max(W, 1)))) if layout == "frame" else n
        lv, cap = _levels(analysis, t, m)
        order = np.arange(m)
        edges.append((0, H, -90, H, order, lv, cap, 0.7 if layout == "frame" else 1.0))                # left edge, reaching right, lows at the bottom
        edges.append((W, 0, 90, H, order, lv, cap, 0.7 if layout == "frame" else 1.0))                 # right edge, reaching left, lows at the top
    for ox, oy, rot, length, order, lv, cap, reach in edges:
        p.save()
        p.translate(ox, oy)
        p.rotate(rot)
        _edge(p, length, depth * reach, lv, cap, settings, palette, t, pulse, order, glow)
        p.restore()
    p.restore()
