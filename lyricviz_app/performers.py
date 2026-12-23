"""Performers on the Stage and Speaker Stacks looks.

Each performer is a line drawing (lyricviz_app/performers/<id>.png, white fill and dark lines on transparent) placed
on the stage: x (0 = left edge, 1 = right edge, where their feet are), depth (0 = back of the stage, 1 = front),
size, mirror, a move and an energy. Moves run on a beat clock: by default the song's own beats (found in the
analysis, with gaps filled at the song's typical beat length so moves keep flowing through breakdowns), or a
fixed BPM. Everything is a pure function of time, so the preview and the export match.
"""
from __future__ import annotations

import json
import math
import random
from functools import lru_cache
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QRadialGradient, QTransform

DIR = Path(__file__).resolve().parent / "performers"
SCENES = ("stage", "speakers", "stacks3d")   # looks that have performers

MOVES = [  # key, label, who it suits (stand = moves around, kit = behind drums/decks/stands)
    ("bounce", "Bounce on the beat", "both"),
    ("sway", "Sway", "both"),
    ("step", "Step side to side", "stand"),
    ("pace", "Pace the stage", "stand"),
    ("rock", "Rock out", "both"),
    ("jump", "Jump on big hits", "stand"),
    ("play", "Play along (small)", "both"),
    ("still", "Stand still", "both"),
]
MOVE_KEYS = [m[0] for m in MOVES]
STYLES = [("drawn", "As drawn (white with ink lines)"), ("neon", "Neon lines (palette colours)"),
          ("silhouette", "Dark silhouette")]
DEFAULT_MOVE = {"stand": "bounce", "kit": "play"}


@lru_cache(maxsize=1)
def library() -> dict:
    """{'performers': [...], 'groups': [(group, [performer, ...]), ...], 'by_id': {...}}"""
    try:
        data = json.loads((DIR / "index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {"performers": []}
    perf = data["performers"]
    groups: dict[str, list] = {}
    for p in perf:
        groups.setdefault(p["group"], []).append(p)
    # sizes: every group's standing figures are scaled to the same height, so bands drawn smaller match
    for g, members in groups.items():
        hs = sorted(m["h"] for m in members if m["kind"] == "stand") or sorted(m["h"] for m in members)
        ref = hs[len(hs) // 2]
        for m in members:
            m["scale"] = 380.0 / ref
    return {"performers": perf, "groups": list(groups.items()), "by_id": {p["id"]: p for p in perf}}


def moves_for(kind: str) -> list[tuple[str, str]]:
    return [(k, lbl) for k, lbl, who in MOVES if who == "both" or who == kind]


def new_performer(pid: str, x: float = 0.5, depth: float = 0.6) -> dict:
    p = library()["by_id"].get(pid, {"kind": "stand"})
    return {"id": pid, "x": round(x, 3), "depth": round(depth, 3), "size": 1.0, "flip": False,
            "move": DEFAULT_MOVE.get(p["kind"], "bounce"), "energy": 1.0, "offset": 0.0}


def lineup(group: str) -> list[dict]:
    """A whole band spread across the stage: kit players at the back, everyone else in front."""
    members = dict(library()["groups"]).get(group, [])
    stand = [m for m in members if m["kind"] == "stand"]
    kit = [m for m in members if m["kind"] != "stand"]
    out = []
    for i, m in enumerate(kit):
        x = 0.5 if len(kit) == 1 else 0.3 + 0.4 * i / (len(kit) - 1)
        out.append(new_performer(m["id"], x, 0.22))
    for i, m in enumerate(stand):
        x = 0.5 if len(stand) == 1 else 0.2 + 0.6 * i / (len(stand) - 1)
        out.append(new_performer(m["id"], x, 0.7 if len(stand) < 4 else 0.62 + 0.12 * (i % 2)))
    rnd = random.Random(group)
    for p in out:    # small personal timing offsets so nobody is in exact lockstep
        p["offset"] = round(rnd.uniform(-0.05, 0.05), 3)
    return out


# ── beat clock ────────────────────────────────────────────────────────────────

def _beat_times(a) -> np.ndarray:
    cached = getattr(a, "_perf_beats", None)
    if cached is not None:
        return cached
    env = a.env[:, 5]
    fps = a.fps
    gap = max(1, int(0.28 * fps))
    peaks = [i for i in range(1, len(env) - 1)
             if env[i] > 0.45 and env[i] >= env[i - 1] and env[i] > env[i + 1]]
    keep = []
    for i in peaks:
        if keep and i - keep[-1] < gap:
            if env[i] > env[keep[-1]]:
                keep[-1] = i
        else:
            keep.append(i)
    t = np.array(keep, np.float64) / fps
    if len(t) < 4:                      # no usable beat: a steady 120 BPM
        t = np.arange(0.0, a.duration + 1, 0.5)
    else:
        iv = np.diff(t)
        m = float(np.median(iv))
        filled = [t[0]]
        for b in t[1:]:
            g = b - filled[-1]
            if g > 1.6 * m:             # breakdown: keep the pulse going at the usual beat length
                n = max(1, round(g / m))
                filled += [filled[-1] + g * k / n for k in range(1, n)]
            filled.append(b)
        t = np.array(filled)
        head = np.arange(t[0] - m, -m, -m)[::-1]
        tail = np.arange(t[-1] + m, a.duration + 2 * m, m)
        t = np.concatenate([head, t, tail])
    a._perf_beats = t
    return t


def beat_clock(a, t: float, settings) -> float:
    """Beats elapsed at time t (fractional): the song's beats, or a fixed BPM."""
    if getattr(settings, "perf_timing", "music") == "bpm" or a is None:
        return t * float(getattr(settings, "perf_bpm", 120.0)) / 60.0
    bt = _beat_times(a)
    return float(np.interp(t, bt, np.arange(len(bt), dtype=np.float64)))


def _hit_ranks(a) -> np.ndarray:
    """Per beat: how it ranks against the song's other beats (0 = weakest, 1 = strongest), by beat strength x
    loudness where it lands. Ranking makes "big hits" the song's own biggest moments, loud master or not."""
    cached = getattr(a, "_perf_hits", None)
    if cached is not None:
        return cached
    bt = _beat_times(a)
    raw = np.zeros(len(bt))
    for n, b in enumerate(bt):
        f0 = int(b * a.fps)
        seg = a.env[max(f0 - 1, 0):min(f0 + int(0.12 * a.fps) + 1, a.frames)]
        if len(seg):
            raw[n] = seg[:, 5].max() * (0.4 + 0.6 * seg[:, 4].max())
    order = raw.argsort().argsort()
    ranks = order / max(len(raw) - 1, 1)
    ranks[raw < 0.3] = 0.0                       # silence or filled-in beats never count as big
    a._perf_hits = ranks
    return ranks


def hit_strength(a, settings, n: int) -> float:
    """How big beat number n is (0..1). With a fixed tempo, the first beat of every bar of four is the big one."""
    if getattr(settings, "perf_timing", "music") == "bpm" or a is None:
        return 1.0 if n % 4 == 0 else 0.0
    ranks = _hit_ranks(a)
    return float(ranks[n]) if 0 <= n < len(ranks) else 0.0


def _env(a, t: float, col: int) -> float:
    if a is None:
        return 0.5
    f = min(max(int(t * a.fps), 0), a.frames - 1)
    return float(a.env[f, col])


def _smooth(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def pose(move: str, B: float, energy: float, level: float, hit: float) -> dict:
    """Transform for one frame. dx: fraction of the frame width; dy: fraction of the figure height (up);
    rot: degrees about the feet; sx, sy: squash; face: -1 to turn the other way (for pacing)."""
    ph = B - math.floor(B)
    n = math.floor(B)
    e = energy
    out = {"dx": 0.0, "dy": 0.0, "rot": 0.0, "sx": 1.0, "sy": 1.0, "face": 1}
    if move == "bounce":
        up = 0.5 - 0.5 * math.cos(math.tau * ph)                      # knees bend on the beat, up between
        out["dy"] = 0.045 * e * up
        out["sy"] = 1.0 - 0.035 * e * (1 - up)
        out["sx"] = 1.0 + 0.02 * e * (1 - up)
    elif move == "sway":
        out["rot"] = 4.5 * e * math.sin(math.pi * B)                   # one way per beat
        out["dx"] = 0.006 * e * math.sin(math.pi * B)
        out["dy"] = 0.008 * e * abs(math.cos(math.pi * B))
    elif move == "step":
        side = lambda k: -1.0 if k % 2 == 0 else 1.0
        s = side(n - 1) + (side(n) - side(n - 1)) * _smooth(ph / 0.45)
        out["dx"] = 0.022 * e * s
        out["dy"] = 0.03 * e * math.sin(math.pi * min(ph / 0.45, 1.0))
        out["rot"] = -2.0 * e * s
    elif move == "pace":
        span = 8.0                                                     # 8 beats across, 8 back
        u = (B / span) % 2.0
        pos = u if u < 1.0 else 2.0 - u
        out["dx"] = 0.16 * e * (_smooth(pos) - 0.5) * 2.0
        out["face"] = 1 if u < 1.0 else -1
        out["dy"] = 0.022 * e * abs(math.sin(math.pi * B))            # a step each beat
        out["rot"] = 1.5 * e * math.sin(math.pi * B)
    elif move == "rock":
        hit = math.exp(-ph * 5.0)
        out["rot"] = -7.0 * e * hit + 1.5 * e * math.sin(math.pi * B * 0.5)
        out["dy"] = 0.02 * e * (1 - hit)
        out["sy"] = 1.0 - 0.03 * e * hit
    elif move == "jump":
        big = _smooth((hit - 0.72) / 0.23)                                # the song's strongest ~quarter of beats
        out["dy"] = 0.16 * e * big * math.sin(math.pi * min(ph * 1.6, 1.0)) + 0.012 * e * (0.5 - 0.5 * math.cos(math.tau * ph))
        out["sy"] = 1.0 - 0.04 * e * big * math.exp(-ph * 8.0)
    elif move == "play":
        hit = math.exp(-ph * 7.0)
        out["dy"] = 0.008 * e * (1 - hit)
        out["sy"] = 1.0 - 0.018 * e * hit
        out["rot"] = 0.8 * e * math.sin(math.pi * B)
    else:  # still: breathing
        out["sy"] = 1.0 + 0.006 * math.sin(B * 0.25 * math.pi)
    return out


# ── drawing ───────────────────────────────────────────────────────────────────

def stage_place(scene: str, depth: float) -> tuple[float, float]:
    """(feet y as a fraction of the frame, scale) for a depth on the stage."""
    d = min(max(depth, 0.0), 1.0)
    if scene == "stage":
        return 0.64 + (0.975 - 0.64) * d, 0.55 + 0.45 * d
    return 0.86 + (0.975 - 0.86) * d, 0.75 + 0.25 * d


@lru_cache(maxsize=96)
def _image(pid: str, style: str, body: str, line: str, height: int) -> QImage | None:
    p = DIR / f"{pid}.png"
    if not p.exists() or height < 4:
        return None
    img = QImage(str(p)).convertToFormat(QImage.Format_RGBA8888)
    w, h = img.width(), img.height()
    arr = np.frombuffer(img.constBits(), np.uint8, img.sizeInBytes()).reshape(h, img.bytesPerLine())[:, :w * 4]
    arr = arr.reshape(h, w, 4).astype(np.float32)
    if style != "drawn":
        lum = (arr[..., :3] @ np.array([0.299, 0.587, 0.114], np.float32))[..., None] / 255.0
        b, l = QColor(body), QColor(line)
        bc = np.array([b.red(), b.green(), b.blue()], np.float32)
        lc = np.array([l.red(), l.green(), l.blue()], np.float32)
        if style == "silhouette":
            lc = bc * 0.45 + lc * 0.25
        ink = np.clip((1.0 - lum) * 1.25, 0, 1)
        arr[..., :3] = bc * (1 - ink) + lc * ink
    out = np.ascontiguousarray(arr.clip(0, 255).astype(np.uint8))
    src = QImage(out.data, w, h, w * 4, QImage.Format_RGBA8888).copy()
    sw = max(1, round(w * height / h))
    return src.scaled(sw, height, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


def colours(style: str, palette: dict) -> tuple[str, str]:
    if style == "neon":
        return QColor(palette["low"]).darker(115).name(), palette["line"]
    if style == "silhouette":
        return QColor(palette["sky_top"]).darker(160).name(), palette["line"]
    return "#ffffff", "#111111"


def figure_height(pid: str, size: int, depth: float, scale: float, scene: str) -> float:
    meta = library()["by_id"].get(pid)
    if not meta:
        return 0.0
    _, persp = stage_place(scene, depth)
    return size * 0.40 * persp * scale * meta["h"] * meta.get("scale", 1.0) / 380.0


def frame_y(feet: float, fh: float) -> float:
    """A stage line (0..1 in the design square) as a fraction of the frame height. The stage sits on the bottom
    edge, so in a vertical frame (fh = height / shorter side > 1) the extra room is above it."""
    return 1.0 - (1.0 - feet) / fh


def stage_y(y: float, fh: float) -> float:
    """Inverse of frame_y."""
    return 1.0 - (1.0 - y) * fh


def draw(p: QPainter, size: int, t: float, settings, palette: dict, analysis=None, selected: int = -1,
         width: int | None = None, height: int | None = None):
    """size: the frame's shorter side (figures scale with it); width/height: the frame.
    x positions are fractions of the width; the stage stands on the bottom edge."""
    W = width or size
    H = height or size
    perf = getattr(settings, "performers", None)
    if not perf or settings.scene not in SCENES:
        return
    lib = library()["by_id"]
    style = getattr(settings, "perf_style", "drawn")
    body, line = colours(style, palette)
    B0 = beat_clock(analysis, t, settings)
    music = getattr(settings, "perf_timing", "music") != "bpm"
    level = _env(analysis, t, 4) if music else 0.7
    loud = 0.45 + 0.55 * level if music else 1.0            # calmer in quiet passages
    order = sorted(range(len(perf)), key=lambda i: perf[i].get("depth", 0.5))
    p.save()
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    for i in order:
        pf = perf[i]
        meta = lib.get(pf.get("id"))
        if not meta:
            continue
        depth = float(pf.get("depth", 0.6))
        feet_y, _ = stage_place(settings.scene, depth)
        h = figure_height(pf["id"], size, depth, float(pf.get("size", 1.0)), settings.scene)
        img = _image(pf["id"], style, body, line, max(4, int(round(h))))
        if img is None:
            continue
        B = B0 + float(pf.get("offset", 0.0))
        hit = hit_strength(analysis, settings, math.floor(B)) if pf.get("move") == "jump" else 0.0
        ps = pose(pf.get("move", "bounce"), B, float(pf.get("energy", 1.0)) * loud, level, hit)
        fx = (float(pf.get("x", 0.5)) + ps["dx"]) * W
        fy = frame_y(feet_y, H / size) * H
        flip = bool(pf.get("flip")) != (ps["face"] < 0)
        # contact shadow on the floor
        sw = img.width() * 0.55
        g = QRadialGradient(QPointF(fx, fy), sw * 0.5)
        g.setColorAt(0, QColor(0, 0, 0, 120))
        g.setColorAt(1, QColor(0, 0, 0, 0))
        p.save()
        p.translate(fx, fy)
        p.scale(1.0, 0.18)
        p.translate(-fx, -fy)
        p.setBrush(g)
        p.setPen(Qt.NoPen)
        shadow = 1.0 - min(ps["dy"] * 4.0, 0.6)
        p.setOpacity(shadow)
        p.drawEllipse(QPointF(fx, fy), sw * 0.5, sw * 0.5)
        p.restore()
        p.save()
        tr = QTransform()
        tr.translate(fx, fy - ps["dy"] * h)
        tr.rotate(ps["rot"] * (-1 if flip else 1))
        tr.scale(ps["sx"] * (-1 if flip else 1), ps["sy"])
        p.setTransform(tr, True)
        p.drawImage(QRectF(-img.width() / 2, -img.height(), img.width(), img.height()), img)
        if i == selected:
            pen = p.pen()
            pen.setColor(QColor(255, 255, 255, 200))
            pen.setWidthF(2.0)
            pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawRect(QRectF(-img.width() / 2 - 4, -img.height() - 4, img.width() + 8, img.height() + 8))
        p.restore()
    p.restore()


def hit_test(size: int, x: float, y: float, settings, fw: float = 1.0, fh: float = 1.0) -> int:
    """Index of the performer under (x, y) in 0..1 frame coordinates (front-most first), or -1.
    fw, fh: frame width and height over its shorter side (1, 1 for square)."""
    y = stage_y(y, fh)
    aspect = fw
    perf = getattr(settings, "performers", None) or []
    order = sorted(range(len(perf)), key=lambda i: -perf[i].get("depth", 0.5))
    for i in order:
        pf = perf[i]
        meta = library()["by_id"].get(pf.get("id"))
        if not meta:
            continue
        feet_y, _ = stage_place(settings.scene, float(pf.get("depth", 0.6)))
        h = figure_height(pf["id"], 1, float(pf.get("depth", 0.6)), float(pf.get("size", 1.0)), settings.scene)
        w = h * meta["w"] / meta["h"] / aspect
        if abs(x - float(pf.get("x", 0.5))) < w * 0.45 and feet_y - h < y < feet_y + 0.01:
            return i
    return -1


def depth_from_y(scene: str, y: float, fh: float = 1.0) -> float:
    """Inverse of stage_place: the depth whose feet line is at y (a fraction of the frame height)."""
    y = stage_y(y, fh)
    lo, hi = (0.64, 0.975) if scene == "stage" else (0.86, 0.975)
    return min(max((y - lo) / (hi - lo), 0.0), 1.0)
