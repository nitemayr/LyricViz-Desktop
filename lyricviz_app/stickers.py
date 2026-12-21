"""Sticker library (sets cut from the sticker sheets, tagged by genre/era) and sticker animation/drawing.

A placed sticker is a plain dict stored in Settings.stickers:
  {"id": "90s-03-1", "start": 12.0, "end": 16.0, "x": 0.15, "y": 0.7, "size": 0.2, "rot": -8,
   "in": "pop", "motion": "float", "out": "pop", "beat": 1.0}
x/y are the centre as a fraction of the frame; size is the longer side as a fraction of the frame.
Everything is a pure function of time, so preview and export match exactly.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import re
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage, QPainter

DIR = Path(__file__).resolve().parent / "stickers"

IN_STYLES = [("pop", "Pop"), ("fade", "Fade"), ("drop", "Drop & bounce"), ("slide-left", "Slide from left"),
             ("slide-right", "Slide from right"), ("slide-up", "Slide up"), ("spin", "Spin in"), ("none", "Cut")]
OUT_STYLES = [("pop", "Pop"), ("fade", "Fade"), ("slide-left", "Slide out left"), ("slide-right", "Slide out right"),
              ("slide-down", "Slide down"), ("spin", "Spin out"), ("none", "Cut")]
MOTIONS = [("still", "Still"), ("float", "Float"), ("wobble", "Wobble"), ("spin", "Slow spin"),
           ("drift", "Drift across"), ("shake", "Shake")]
IN_DUR, OUT_DUR = 0.45, 0.35

# Places around the edges that keep clear of the lyrics (top-centre band)
SCATTER = [(0.14, 0.64), (0.86, 0.64), (0.13, 0.87), (0.87, 0.87), (0.36, 0.83), (0.64, 0.83), (0.085, 0.085),
           (0.915, 0.085)]
SCATTER_SIZE = [None, None, None, None, None, None, 0.14, 0.14]   # top corners smaller, clear of long lyric lines


@lru_cache(maxsize=1)
def library() -> dict:
    try:
        idx = json.loads((DIR / "index.json").read_text(encoding="utf-8"))
    except Exception:
        idx = {"genres": [], "packs": [], "sets": []}
    idx["by_id"] = {st["id"]: (st, s) for s in idx["sets"] for st in s["stickers"]}
    return idx


def sets_for(genre: str | None = None, era: str | None = None) -> list[dict]:
    """Sets matching a genre (plus the 'works with anything' sets last) and/or era."""
    out, anyset = [], []
    for s in library()["sets"]:
        if era and s["era"] != era:
            continue
        if not genre or genre in s["genres"]:
            out.append(s)
        elif "any" in s["genres"]:
            anyset.append(s)
    return out + anyset


_GENRE_WORDS = [("drum and bass", "drum-and-bass"), ("drum & bass", "drum-and-bass"), ("drum'n'bass", "drum-and-bass"),
                ("dnb", "drum-and-bass"), ("d&b", "drum-and-bass"), ("jungle", "drum-and-bass"),
                ("hip hop", "hip-hop"), ("hip-hop", "hip-hop"), ("rap", "hip-hop"), ("trap", "hip-hop"),
                ("r&b", "rnb"), ("rnb", "rnb"), ("soul", "soul"), ("funk", "funk"), ("disco", "disco"),
                ("synthwave", "synthwave"), ("retrowave", "synthwave"), ("outrun", "synthwave"),
                ("synth-pop", "synthpop"), ("synthpop", "synthpop"), ("new wave", "synthpop"),
                ("dubstep", "dubstep"), ("trance", "trance"), ("techno", "techno"), ("house", "house"),
                ("rave", "rave"), ("edm", "edm"), ("dance", "edm"), ("electronic", "electronic"),
                ("electronica", "electronic"), ("dancehall", "dancehall"), ("reggae", "reggae"), ("dub", "dub"),
                ("country", "country"), ("folk", "folk"), ("acoustic", "folk"), ("blues", "blues"), ("jazz", "jazz"),
                ("nu metal", "nu-metal"), ("nu-metal", "nu-metal"), ("industrial", "industrial"),
                ("hair metal", "hard-rock"), ("glam", "hard-rock"), ("hard rock", "hard-rock"), ("metal", "metal"),
                ("pop punk", "pop-punk"), ("pop-punk", "pop-punk"), ("emo", "emo"), ("ska", "ska"), ("punk", "punk"),
                ("grunge", "grunge"), ("britpop", "britpop"), ("indie", "indie"), ("alternative", "alternative"),
                ("alt-rock", "alternative"), ("rock", "rock"), ("pop", "pop")]


def genre_from_tag(text: str) -> str | None:
    """Best sticker genre for a free-text genre tag ('Liquid Drum & Bass' -> drum-and-bass); longest match wins."""
    t = f" {text.lower().strip()} "
    best = None
    for word, gid in _GENRE_WORDS:
        if re.search(r"(?<![a-z])" + re.escape(word) + r"(?![a-z])", t) and (best is None or len(word) > len(best[0])):
            best = (word, gid)
    return best[1] if best else None


def genre_counts() -> list[tuple[str, str, int]]:
    lib = library()
    return [(g["id"], g["name"], sum(1 for s in lib["sets"] if g["id"] in s["genres"])) for g in lib["genres"]]


def sticker_label(sid: str) -> str:
    hit = library()["by_id"].get(sid)
    if not hit:
        return sid
    st, s = hit
    return f"{s['title']} #{sid.rsplit('-', 1)[-1]}"


@lru_cache(maxsize=512)
def image(sid: str) -> QImage | None:
    hit = library()["by_id"].get(sid)
    if not hit:
        return None
    img = QImage(str(DIR / hit[0]["file"]))
    return None if img.isNull() else img


def new_sticker(sid: str, t: float, x=0.5, y=0.7, length=6.0, **kw) -> dict:
    d = {"id": sid, "start": round(t, 2), "end": round(t + length, 2), "x": x, "y": y, "size": 0.2, "rot": 0.0,
         "in": "pop", "motion": "float", "out": "pop", "beat": 1.0}
    d.update(kw)
    return d


def scatter_set(set_id: str, t: float, length=4.0, stagger=0.18, seed=None) -> list[dict]:
    """A whole set placed around the edges at the playhead, popping in one after another."""
    s = next((x for x in library()["sets"] if x["id"] == set_id), None)
    if not s:
        return []
    rnd = random.Random(seed if seed is not None else f"{set_id}{t:.2f}")
    motions = ["float", "wobble", "float", "shake", "wobble", "float", "spin", "float"]
    out = []
    for i, st in enumerate(s["stickers"][:len(SCATTER)]):
        x, y = SCATTER[i]
        jitter = 0.03 if SCATTER_SIZE[i] is None else 0.008
        out.append(new_sticker(st["id"], t + i * stagger, x + rnd.uniform(-jitter, jitter),
                               y + rnd.uniform(-jitter, jitter), length,
                               size=SCATTER_SIZE[i] or rnd.uniform(0.16, 0.21), rot=rnd.uniform(-14, 14),
                               motion=motions[i % len(motions)]))
    return out


# ───────────────────────────── animation ─────────────────────────────

def _ease_out(k):
    return 1 - (1 - k) ** 3


def _back(k):
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (k - 1) ** 3 + c1 * (k - 1) ** 2


def _bounce(k):
    n, d = 7.5625, 2.75
    if k < 1 / d:
        return n * k * k
    if k < 2 / d:
        k -= 1.5 / d
        return n * k * k + 0.75
    if k < 2.5 / d:
        k -= 2.25 / d
        return n * k * k + 0.9375
    k -= 2.625 / d
    return n * k * k + 0.984375


def _phase(st: dict) -> float:
    h = hashlib.md5(f"{st['id']}{st['start']}".encode()).digest()
    return h[0] / 255 * math.tau


def transform(st: dict, t: float, beat: float, bass: float):
    """(x, y, scale, rotation_deg, alpha) at time t, or None when the sticker isn't on screen."""
    s, e = st["start"], st["end"]
    if t < s or t > e:
        return None
    x, y, sc, rot, a = st["x"], st["y"], 1.0, st.get("rot", 0.0), 1.0
    ph = _phase(st)
    # entrance
    k = min((t - s) / IN_DUR, 1.0)
    kind = st.get("in", "pop")
    if k < 1.0:
        if kind == "pop":
            sc *= max(_back(k), 0.0)
            a = min(k * 3, 1.0)
        elif kind == "fade":
            a = _ease_out(k)
        elif kind == "drop":
            y -= (1 - _bounce(k)) * 0.6
        elif kind == "slide-left":
            x -= (1 - _ease_out(k)) * 0.7
        elif kind == "slide-right":
            x += (1 - _ease_out(k)) * 0.7
        elif kind == "slide-up":
            y += (1 - _ease_out(k)) * 0.7
        elif kind == "spin":
            rot -= (1 - _ease_out(k)) * 360
            sc *= _ease_out(k)
    # exit
    k = min((e - t) / OUT_DUR, 1.0)
    kind = st.get("out", "pop")
    if k < 1.0:
        q = 1 - k
        if kind == "pop":
            sc *= max(_back(k), 0.0)
            a *= min(k * 3, 1.0)
        elif kind == "fade":
            a *= k
        elif kind == "slide-left":
            x -= _ease_out(q) ** 2 * 0.7
        elif kind == "slide-right":
            x += _ease_out(q) ** 2 * 0.7
        elif kind == "slide-down":
            y += _ease_out(q) ** 2 * 0.7
        elif kind == "spin":
            rot += q * q * 360
            sc *= k
    # idle motion
    m = st.get("motion", "still")
    life = t - s
    if m == "float":
        y += math.sin(life * 1.7 + ph) * 0.012
        rot += math.sin(life * 1.1 + ph) * 3
    elif m == "wobble":
        rot += math.sin(life * 5.0 + ph) * 9
    elif m == "spin":
        rot += life * 60
    elif m == "drift":
        p = (t - s) / max(e - s, 0.1)
        x += (p - 0.5) * 0.35
        y += math.sin(life * 1.3 + ph) * 0.01
    elif m == "shake":
        rot += math.sin(life * 31 + ph) * 6 * (0.3 + beat)
    # beat bounce on top of any motion
    amt = st.get("beat", 1.0)
    sc *= 1 + beat * 0.16 * amt + bass * 0.05 * amt
    return x, y, sc, rot, a


def draw(p: QPainter, size: int, t: float, beat: float, bass: float, stickers: list, selected: int = -1):
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    for i, st in enumerate(stickers):
        tr = transform(st, t, beat, bass)
        if not tr:
            continue
        img = image(st["id"])
        if img is None:
            continue
        x, y, sc, rot, a = tr
        if sc <= 0.001 or a <= 0.001:
            continue
        longest = st.get("size", 0.2) * size * sc
        k = longest / max(img.width(), img.height())
        w, h = img.width() * k, img.height() * k
        p.save()
        p.translate(x * size, y * size)
        p.rotate(rot)
        p.setOpacity(a)
        p.drawImage(QRectF(-w / 2, -h / 2, w, h), img)
        p.restore()
