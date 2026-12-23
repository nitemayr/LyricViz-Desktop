"""Sticker library (sets cut from the sticker sheets, tagged by genre/era) and sticker animation/drawing.

A placed sticker is a plain dict stored in Settings.stickers:
  {"id": "90s-03-1", "start": 12.0, "end": 16.0, "x": 0.15, "y": 0.7, "size": 0.2, "rot": -8,
   "in": "pop", "motion": "float", "out": "pop", "beat": 1.0, "dir": "right"}
x/y are the centre as a fraction of the frame; size is the longer side as a fraction of the frame.
Animated stickers (sets with "animated": true) have frames: walk (and for some, run, air and land). Their motions
walk, run and hop cross the screen once while the sticker is on screen (dir: right or left); dance stays put.
Steps and hops follow the song's beat clock (see performers.beat_clock).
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
           ("drift", "Drift across"), ("shake", "Shake"), ("walk", "Walk across"), ("run", "Run across"),
           ("hop", "Hop across to the beat"), ("dance", "Dance in place"),
           ("act", "Act it out (in place, on the beat)")]
CROSSING = ("walk", "run", "hop")          # these go from one edge of the screen to the other
DIRECTIONS = [("right", "Left to right →"), ("left", "← Right to left")]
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


def is_animated(sid: str) -> bool:
    hit = library()["by_id"].get(sid)
    return bool(hit and hit[0].get("frames"))


def sets_for(genre: str | None = None, era: str | None = None) -> list[dict]:
    """Sets matching a genre (plus the 'works with anything' sets last) and/or era."""
    out, anyset = [], []
    for s in library()["sets"]:
        if era and s["era"] != era and s["era"] != "Any era":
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
    if st.get("name"):
        return f"{st['name']} (animated)" if st.get("frames") else st["name"]
    return f"{s['title']} #{sid.rsplit('-', 1)[-1]}"


@lru_cache(maxsize=512)
def image(sid: str) -> QImage | None:
    hit = library()["by_id"].get(sid)
    if not hit:
        return None
    img = QImage(str(DIR / hit[0]["file"]))
    return None if img.isNull() else img


@lru_cache(maxsize=256)
def frame_image(rel: str) -> QImage | None:
    img = QImage(str(DIR / rel))
    return None if img.isNull() else img


def new_sticker(sid: str, t: float, x=0.5, y=None, length=6.0, **kw) -> dict:
    """y left out: 0.7, or the walking line along the bottom (0.86) for animated characters."""
    anim = is_animated(sid)
    if y is None:
        y = 0.86 if anim else 0.7
    d = {"id": sid, "start": round(t, 2), "end": round(t + length, 2), "x": x, "y": y, "size": 0.2, "rot": 0.0,
         "in": "pop", "motion": "float", "out": "pop", "beat": 1.0, "dir": "right"}
    if anim:                 # animated characters walk (or run) across by default
        meta = library()["by_id"][sid][0]
        d.update({"motion": meta.get("default_motion", "walk"), "in": "none", "out": "none", "size": 0.2})
    d.update(kw)
    return d


def scatter_set(set_id: str, t: float, length=4.0, stagger=0.18, seed=None) -> list[dict]:
    """A whole set placed around the edges at the playhead, popping in one after another."""
    s = next((x for x in library()["sets"] if x["id"] == set_id), None)
    if not s:
        return []
    rnd = random.Random(seed if seed is not None else f"{set_id}{t:.2f}")
    if s.get("animated"):    # a parade: one after another along the bottom, all the same way
        return [new_sticker(st["id"], t + i * 1.6, 0.5, 0.86, max(length, 9.0), size=0.19 - 0.01 * (i % 2))
                for i, st in enumerate(s["stickers"])]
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


def _clock(analysis, t: float) -> float:
    from . import performers           # the same beat clock the performers use
    return performers.beat_clock(analysis, t, None) if analysis is not None else t * 2.0


def _hit(analysis, n: int) -> float:
    from . import performers
    return performers.hit_strength(analysis, None, n) if analysis is not None else (1.0 if n % 4 == 0 else 0.0)


def _sprite(st: dict) -> tuple[dict | None, float, float]:
    """(index entry, width, height as fractions of the frame) for an animated sticker."""
    hit = library()["by_id"].get(st["id"])
    meta = hit[0] if hit else None
    if not meta or not meta.get("frames"):
        return None, 0.0, 0.0
    k = st.get("size", 0.2) / max(meta["w"], meta["h"])
    return meta, meta["w"] * k, meta["h"] * k


def _cycle(frames: list, cycles: float) -> str:
    return frames[int(math.floor((cycles % 1.0) * len(frames))) % len(frames)]


def animate(st: dict, t: float, analysis=None, aspect: float = 1.0) -> dict | None:
    """Walk / run / hop / dance state at t: x, y offset (dy, up), frame, mirror, squash; None for other motions."""
    m = st.get("motion")
    if m not in ("walk", "run", "hop", "dance", "act"):
        return None
    meta, w, h = _sprite(st)
    frames = (meta or {}).get("frames", {})
    walk = frames.get("walk") or frames.get("act") or [None]
    run = frames.get("run") or walk
    s, e = st["start"], st["end"]
    left = st.get("dir", "right") == "left"
    amt = st.get("beat", 1.0)
    w = (w or st.get("size", 0.2)) / aspect          # as a fraction of the frame width
    h = h or st.get("size", 0.2)
    out = {"x": st["x"], "dy": 0.0, "frame": walk[0], "mirror": left, "sx": 1.0, "sy": 1.0}
    B = _clock(analysis, t)
    if m in CROSSING:
        x0, x1 = -w / 2 - 0.01, 1 + w / 2 + 0.01
        if left:
            x0, x1 = x1, x0
    if m in ("walk", "run"):
        p = (t - s) / max(e - s, 0.1)
        out["x"] = x0 + (x1 - x0) * p
        speed = abs(x1 - x0) / max(e - s, 0.1)                       # frame widths per second
        stride = (meta or {}).get("stride", 0.5) * w * (1.4 if m == "run" else 1.0)
        cps = speed / max(stride, 1e-4)                                # gait cycles per second that don't slide
        if analysis is not None and amt > 0:                           # lock the steps to the beat
            bps = max(_clock(analysis, t + 0.5) - _clock(analysis, t - 0.5), 0.5)
            want = bps / max(cps, 1e-3)                                # beats per cycle
            bpc = min((0.5, 1.0, 2.0, 4.0, 8.0), key=lambda c: abs(math.log(c / want)))
            cyc = (B - _clock(analysis, s)) / bpc
        else:
            cyc = (t - s) * cps
        out["frame"] = _cycle(run if m == "run" else walk, cyc)
        if meta is None:                                               # a plain sticker: bob along
            out["dy"] = abs(math.sin(cyc * math.pi * 2)) * 0.15 * h
    elif m == "hop":
        b0, b1 = _clock(analysis, s), _clock(analysis, e)
        n_hops = max(1, int(math.floor(b1 - b0)))
        rel = min(max(B - b0, 0.0), n_hops)
        n, ph = int(math.floor(rel)), rel - math.floor(rel)
        if n >= n_hops:
            n, ph = n_hops - 1, 1.0
        lift = 0.18                                                    # on the ground: squash, then take off
        q = 0.0 if ph < lift else (ph - lift) / (1 - lift)
        prog = (n + q * q * (3 - 2 * q)) / n_hops
        out["x"] = x0 + (x1 - x0) * prog
        big = _hit(analysis, int(math.floor(B)))
        height = h * (0.35 + 0.35 * big) * amt
        out["dy"] = height * math.sin(math.pi * q)
        if ph < lift:
            k = 1 - ph / lift
            out["sy"], out["sx"] = 1 - 0.14 * k * amt, 1 + 0.08 * k * amt
            out["frame"] = frames.get("land", [None])[0] or walk[n % len(walk)]
        else:
            out["frame"] = frames.get("air", [None])[0] or walk[(n + 1) % len(walk)]
    elif m == "act":  # act it out: step through the frames on the beat, facing one way; one-shots hold the end
        act = frames.get("act") or walk
        rate = float((meta or {}).get("rate", 2))
        if (meta or {}).get("once"):
            k = int(math.floor(max(B - _clock(analysis, s), 0.0) * rate))
            out["frame"] = act[min(k, len(act) - 1)]
        else:
            out["frame"] = act[int(math.floor(B * rate)) % len(act)]
        ph = B - math.floor(B)
        hitk = math.exp(-ph * 6.0)
        out["sy"], out["sx"] = 1 - 0.035 * hitk * amt, 1 + 0.02 * hitk * amt
    else:  # dance in place: face the other way every beat, bop, a new pose each beat, jump on big hits
        n, ph = int(math.floor(B)), B - math.floor(B)
        out["mirror"] = left != (n % 2 == 1)
        hitk = math.exp(-ph * 6.0)
        out["sy"], out["sx"] = 1 - 0.09 * hitk * amt, 1 + 0.05 * hitk * amt
        out["dy"] = 0.08 * h * amt * math.sin(math.pi * min(ph * 1.4, 1.0))
        out["frame"] = walk[n % len(walk)]
        if _hit(analysis, n) > 0.85 and frames.get("air"):
            out["frame"] = frames["air"][0]
            out["dy"] = 0.3 * h * amt * math.sin(math.pi * min(ph * 1.3, 1.0))
    return out


def transform(st: dict, t: float, beat: float, bass: float, analysis=None, aspect: float = 1.0, fh: float = 1.0):
    """aspect: frame width / shorter side; fh: frame height / shorter side (1, 1 for square)."""
    """(x, y, scale, rotation_deg, alpha) at time t, or None when the sticker isn't on screen."""
    s, e = st["start"], st["end"]
    if t < s or t > e:
        return None
    x, y, sc, rot, a = st["x"], st["y"], 1.0, st.get("rot", 0.0), 1.0
    an = animate(st, t, analysis, aspect)
    if an is not None:
        x = an["x"]
        y -= an["dy"] / fh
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
    # beat bounce on top of any motion (walkers, hoppers and dancers move to the beat already)
    amt = st.get("beat", 1.0)
    if an is None:
        sc *= 1 + beat * 0.16 * amt + bass * 0.05 * amt
    return x, y, sc, rot, a


def draw(p: QPainter, size: int, t: float, beat: float, bass: float, stickers: list, selected: int = -1,
         analysis=None, width: int | None = None, height: int | None = None):
    """size: the frame's shorter side (sticker sizes are fractions of it); width/height: the frame
    (x is a fraction of the width, y of the height)."""
    W = width or size
    H = height or size
    aspect = W / size
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    for i, st in enumerate(stickers):
        tr = transform(st, t, beat, bass, analysis, aspect, H / size)
        if not tr:
            continue
        an = animate(st, t, analysis, aspect)
        img = frame_image(an["frame"]) if an and an.get("frame") else image(st["id"])
        if img is None:
            continue
        x, y, sc, rot, a = tr
        if sc <= 0.001 or a <= 0.001:
            continue
        longest = st.get("size", 0.2) * size * sc
        k = longest / max(img.width(), img.height())
        w, h = img.width() * k, img.height() * k
        p.save()
        p.setOpacity(a)
        if an:
            meta = library()["by_id"].get(st["id"], ({},))[0]
            feet = meta.get("feet", 1.0) if meta.get("frames") else 0.5
            # squash and mirror about the feet, so landings press into the ground
            p.translate(x * W, y * H + (feet - 0.5) * h)
            p.rotate(rot)
            p.scale(an["sx"] * (-1 if an["mirror"] else 1), an["sy"])
            p.drawImage(QRectF(-w / 2, -feet * h, w, h), img)
        else:
            p.translate(x * W, y * H)
            p.rotate(rot)
            p.drawImage(QRectF(-w / 2, -h / 2, w, h), img)
        p.restore()
