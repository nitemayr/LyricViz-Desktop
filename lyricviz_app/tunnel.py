"""Branching Tunnel: fly down a glowing tunnel that keeps forking, with flashes ahead on the big hits.

A full-screen shader (no geometry), so it's cheap and works in every frame shape. The tunnel is drawn
the classic demo way: each pixel's distance from the vanishing point gives its depth along the tube, its angle
gives the position around the wall. A fork is a second tube that leaves the main one at the fork's depth and
angles away; a ray still inside it where it leaves the main tube shows the branch's wall further on. As you
reach a fork its opening grows to one side, then slides past as you keep to the main way.

Vehicles are boxes (a body and a cabin) standing on the wall all the way round, in lanes, driving slower than
you, so you pass them; you see their tops and their rear faces with the tail lights.

The wall is panelled around its circumference by frequency band (lows at the sides, highs at top and bottom),
lit by the song's recent spectrum. Big hits (the strongest beats) light a flash deep ahead and send a ring of
light rushing towards you. Everything is a pure function of time, so preview and export match.
"""
from __future__ import annotations

import math

import numpy as np

FORK_EVERY = 36.0        # tunnel units between forks (about 5 s at an average pace)
FORK_ANGLE = 0.36        # the branch's slope away from the main tube

TUNNEL_FS = """#version 330
in vec2 v_uv; out vec4 frag;
uniform sampler2D u_hist;
uniform float u_time, u_travel, u_fa, u_bass, u_beat, u_level, u_high, u_react, u_twist, u_anim;
uniform vec3 c_top, c_horizon, c_low, c_mid, c_high, c_line, c_hl, c_sun;
uniform vec2 u_vp;            // main vanishing point
uniform vec4 u_fork;          // branch direction xy (screen slope), depth of the fork ahead, on (1) / off (0)
uniform vec4 u_fl[4];         // flashes: ring depth, strength, age (s), colour 0..3
uniform float u_cars, u_cspeed;
uniform sampler2D u_path;     // the track's sideways/vertical path over the song (see path_table)
uniform float u_pt, u_pk, u_curve, u_roll;
uniform vec2 u_p0, u_slope;   // vehicles on/off, their speed along the tunnel (slower than you)
const float R = 0.55;
const float NL = 10.0, SP = 3.4, LC = 1.0, HB = 0.12, HC = 0.075, DENS = 0.55;
vec2 axis(float z){            // where the tunnel's centre is at depth z ahead, relative to where you're heading
  vec2 p = texture(u_path, vec2(u_pt + z * u_pk, 0.5)).rg;
  return ((p - u_p0) - u_slope * z) * u_curve;
}
float hh(vec2 p){ return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
float spec(float band, float age){ return texture(u_hist, vec2(clamp(band, 0.0, 1.0), 1.0 - clamp(age, 0.0, 1.0))).r; }
vec3 pick(float i){ return i < 0.5 ? c_hl : (i < 1.5 ? c_mid : (i < 2.5 ? c_line : c_sun)); }
float aline(float x, float w){ float d = abs(fract(x) - 0.5); float fw = fwidth(x) * 1.2 + w; return smoothstep(0.5 - fw, 0.5, d); }
void main(){
  vec2 q = (v_uv - 0.5) * vec2(u_fa, 1.0) / min(u_fa, 1.0);
  float cr = cos(u_roll), sr = sin(u_roll);
  q = mat2(cr, sr, -sr, cr) * q;              // bank into the curves
  // the track climbs, dives and turns with the music: find the depth whose (curved) centre this pixel looks at
  vec2 q0 = q - u_vp, c = vec2(0.0);
  for (int it = 0; it < 4; it++) { float zz = R / max(length(q0 - c), 1e-4); c = axis(zz) / zz; }
  vec2 d1 = q0 - c;
  float r1 = max(length(d1), 1e-4), z = R / r1;
  float ang = atan(d1.y, d1.x);
  bool br = false;
  float r2 = 1e3;
  if (u_fork.w > 0.5) {
    // The branch is a tube of the same radius whose axis leaves the main axis at the fork's depth df and heads
    // off along slope s. Along this pixel's ray the offset from the branch axis at depth z is z*(d1 - s) + s*df.
    // If the ray is still inside the branch where it leaves the main tube, you see the branch wall further on.
    vec2 s = u_fork.xy; float df = u_fork.z;
    vec2 A = d1 - s, B = s * df;
    vec2 L1 = z * A + B;
    if (z > df && dot(L1, L1) < R * R) {
      float aa = dot(A, A), ab = dot(A, B), bb = dot(B, B) - R * R;
      float z2 = (-ab + sqrt(max(ab * ab - aa * bb, 0.0))) / max(aa, 1e-6);
      if (z2 > z) { vec2 L2 = z2 * A + B; z = z2; ang = atan(L2.y, L2.x); br = true; }
    }
    r2 = length(d1 - s);                         // for the light at the branch's far end
  }
  // vehicles: boxes standing on the wall all the way round, in NL lanes, each with a cabin on top.
  // A box of height h shows its top at depth R(1-h)/r and its rear face (towards you) between that and the wall.
  float cz = 1e9; int cface = 0; float cu = 0.0, cv = 0.0, cid = 0.0, cpart = 0.0;
  if (u_cars > 0.5 && !br) {
    float a0 = atan(d1.y, d1.x) / 6.28318;
    for (int part = 0; part < 2; part++) {
      float h = part == 0 ? HB : HB + HC;
      float x0 = part == 0 ? 0.0 : LC * 0.32, x1 = part == 0 ? LC : LC * 0.78;
      float zt = R * (1.0 - h) / r1, zw = R / r1;
      float at = a0 + zt * 0.012 * u_twist + u_time * 0.01 * u_twist * u_anim;
      float lane = floor(at * NL), la = fract(at * NL) - 0.5;
      if (abs(la) > 0.3) continue;
      float off = hh(vec2(lane, 3.7)) * SP, drive = u_time * u_cspeed * (0.85 + 0.3 * hh(vec2(lane, 9.1)));
      float xt = zt + u_travel - drive - off, xw = zw + u_travel - drive - off;
      float k = floor(xt / SP), lx = xt - k * SP;
      if (lx > x0 && lx < x1 && hh(vec2(lane, k)) < DENS && zt < cz) {        // the top
        cz = zt; cface = 1; cu = la / 0.3; cv = (lx - x0) / (x1 - x0); cid = hh(vec2(k, lane)); cpart = float(part);
      }
      float kr = lx < x0 ? k : k + 1.0, rear = kr * SP + x0;
      if (rear <= xw && hh(vec2(lane, kr)) < DENS) {                          // the rear face
        float zr = zt + (rear - xt);
        if (zr < cz) {
          cz = zr; cface = 2; cu = la / 0.3; cid = hh(vec2(kr, lane)); cpart = float(part);
          float lo = part == 0 ? 0.0 : HB;
          cv = ((1.0 - r1 * zr / R) - lo) / (h - lo);                          // 0 at the bottom, 1 at the top
        }
      }
    }
  }
  float w = z + u_travel;                     // position along the tunnel
  float a = ang / 6.28318 + z * 0.012 * u_twist + u_time * 0.01 * u_twist * u_anim;
  float band = abs(fract(a + 0.25) * 2.0 - 1.0);           // mirrored around the wall
  float sect = floor(fract(a) * 32.0);
  float sb = abs(fract((sect + 0.5) / 32.0 + 0.25) * 2.0 - 1.0);
  float e = spec(sb, z / 45.0) * u_react;
  float far = clamp(1.0 - fwidth(w * 0.5) * 1.6, 0.0, 1.0);          // lines fade once they get too dense
  float ring = aline(w * 0.5, 0.02) * far;                  // panel seams
  float seam = aline(fract(a) * 32.0, 0.03) * clamp(1.0 - fwidth(a * 32.0) * 1.6, 0.0, 1.0);
  float rib = aline(w * 0.125, 0.012) * clamp(1.0 - fwidth(w * 0.125) * 1.6, 0.0, 1.0);   // a rib every 8 units
  float panel = 0.55 + 0.45 * fract(sin(dot(vec2(sect, floor(w * 0.5)), vec2(12.9898, 78.233))) * 43758.5453);
  vec3 wall = c_low * (0.25 + 0.3 * panel);
  float tile = hh(vec2(sect, floor(w * 0.5)) + 0.37);
  float on = smoothstep(tile - 0.08, tile + 0.08, e * 1.25);              // tiles light up like an equalizer
  vec3 glow = mix(c_mid, c_hl, sb) * (on * (0.18 + e * 0.3) + e * 0.03) * panel;
  vec3 lines = c_line * (max(ring, seam) * (0.08 + e * 0.6) + rib * (0.25 + u_beat * 0.9 * u_react));
  vec3 col = wall + glow + lines;
  if (cface > 0) {                            // a vehicle is nearer than the wall here
    z = cz;
    vec3 body = pick(floor(cid * 4.0)) * 0.55 + vec3(0.04);
    float lit = 0.5 + e * 0.5 + u_beat * 0.25 * u_react;
    if (cface == 1) {
      col = body * (cpart > 0.5 ? 0.55 : 0.8) * lit;
      col += c_line * aline(cu * 0.5 + 0.5, 0.42) * 0.25;                    // edge trim
      if (cpart > 0.5) col = mix(col, c_top * 0.4 + c_line * 0.15, 0.6);    // glass roof
    } else if (cpart < 0.5) {
      col = body * 0.45 * lit;
      float tl = step(0.55, abs(cu)) * step(abs(cu), 0.92) * step(0.45, cv) * step(cv, 0.78);
      col += vec3(1.0, 0.12, 0.08) * tl * (2.2 + u_bass * 2.0 * u_react);   // tail lights
      col += c_hl * step(abs(cu), 0.25) * step(0.5, cv) * step(cv, 0.72) * 0.35; // plate
    } else {
      col = mix(c_top * 0.3, c_line * 0.4, smoothstep(0.0, 1.0, cv)) + body * 0.15;   // rear window
    }
  }
  float fade = exp(-z * 0.085);
  col *= fade;
  // flashes on big hits: a pulse deep ahead and a ring of light rushing towards you
  for (int i = 0; i < 4; i++) {
    vec4 f = u_fl[i];
    if (f.y <= 0.0) continue;
    vec3 fc = pick(f.w);
    float k = f.y * exp(-f.z * 1.6);
    col += fc * exp(-abs(z - f.x) * 1.3) * k * 2.2 * (0.6 + 0.4 * seam + ring);
    col += fc * exp(-r1 * (5.0 + f.z * 12.0)) * f.y * exp(-f.z * 4.0) * 2.0;
    col += fc * f.y * exp(-f.z * 7.0) * 0.05;
  }
  // the light at the end of the tunnel (and of the branch)
  vec3 core = mix(c_sun, c_hl, 0.35) * (0.15 + u_level * 0.5 * u_react + u_bass * 0.25 * u_react);
  col += core * exp(-r1 * 10.0);
  if (u_fork.w > 0.5) col += core * 0.6 * exp(-r2 * 10.0) * step(0.0, u_fork.z);
  col = mix(col, c_horizon * 0.25, (1.0 - fade) * 0.35);
  frag = vec4(max(col, 0.0), 1.0);
}
"""


def _hash(k: int) -> float:
    return (math.sin(k * 127.1 + 311.7) * 43758.5453) % 1.0


def fork(travel: float, vp: tuple) -> tuple:
    """The fork nearest ahead (or just passed): branch slope on screen, its depth (negative once passed), on."""
    u = (travel / FORK_EVERY) % 1.0
    k = math.floor(travel / FORK_EVERY)
    if u < 0.3:                             # just passed: keep it until it has slid off the screen
        idx, df = k, -FORK_EVERY * u
    else:
        idx, df = k + 1, FORK_EVERY * (1.0 - u)
    th = _hash(idx) * math.tau
    return (math.cos(th) * FORK_ANGLE, math.sin(th) * FORK_ANGLE * 0.8, df, 1.0)


PATH_W = 4096
_PATHS: dict = {}


def _smooth(x: np.ndarray, sec: float, fps: float) -> np.ndarray:
    n = max(1, int(sec * fps))
    k = np.exp(-0.5 * (np.arange(-3 * n, 3 * n + 1) / n) ** 2)
    k /= k.sum()
    return np.convolve(np.pad(x, (3 * n, 3 * n), mode="edge"), k, mode="valid")


def path_table(a) -> np.ndarray:
    """The track over the whole song, (PATH_W, 2): sideways and up/down, in tunnel units.

    It climbs while the music builds and dives when it drops (loudness against its longer-term average), kicks up
    on the bass, and banks left and right with the mids, plus a slow drift so quiet passages still move.
    """
    key = id(a)
    if key in _PATHS:
        return _PATHS[key]
    env = a.env.astype(np.float64)
    fps = float(a.fps)
    lv, bs, md = env[:, 4], env[:, 0], env[:, 2]
    t = np.arange(len(lv)) / fps
    y = 3.0 * (_smooth(lv, 1.6, fps) - _smooth(lv, 7.0, fps)) + 1.1 * (_smooth(bs, 0.3, fps) - _smooth(bs, 1.2, fps))
    y += 0.6 * np.sin(t * math.tau / 13.0)
    x = 2.6 * (_smooth(md, 1.4, fps) - _smooth(md, 6.0, fps)) + 1.0 * np.sin(t * math.tau / 9.0 + 1.0)
    src = np.linspace(0, 1, len(lv))
    dst = np.linspace(0, 1, PATH_W)
    tab = np.stack([np.interp(dst, src, x), np.interp(dst, src, y)], 1).astype(np.float32)
    _PATHS.clear()
    _PATHS[key] = tab
    return tab


def path_view(a, t: float, units_per_s: float) -> dict:
    """Uniforms that place the camera on the track at time t (its position, heading and lean)."""
    tab = path_table(a)
    dur = max(a.duration, 1e-3)
    u = min(max(t / dur, 0.0), 1.0)
    dt = 0.15

    def at(tt):
        v = min(max(tt / dur, 0.0), 1.0) * (PATH_W - 1)
        i = int(v)
        j = min(i + 1, PATH_W - 1)
        return tab[i] * (1 - (v - i)) + tab[j] * (v - i)

    p0 = at(t)
    vel = (at(t + dt) - at(t - dt)) / (2 * dt)           # per second
    acc = (at(t + dt) - 2 * p0 + at(t - dt)) / (dt * dt)
    ups = max(units_per_s, 1e-3)
    return dict(u_pt=u, u_pk=1.0 / (ups * dur), u_p0=tuple(map(float, p0)), u_slope=tuple(map(float, vel / ups)),
                u_roll=float(np.clip(-acc[0] * 0.05, -0.35, 0.35)))


def flashes(a, t: float, strength: float = 1.0) -> np.ndarray:
    """Up to 4 flashes from the song's biggest recent hits: ring depth, strength, age, colour."""
    out = np.zeros((4, 4), np.float32)
    if a is None or strength <= 0:
        return out
    from . import performers
    bt = performers._beat_times(a)
    ranks = performers._hit_ranks(a)
    if len(bt) == 0:
        return out
    i = int(np.searchsorted(bt, t, side="right")) - 1
    n = 0
    while i >= 0 and n < 4 and t - bt[i] < 1.6:
        if ranks[i] >= 0.8:                  # only the big ones (the strongest fifth of the hits)
            age = float(t - bt[i])
            s = (0.55 + 0.45 * (ranks[i] - 0.8) / 0.2) * strength
            out[n] = (34.0 * (1.0 - age / 0.9), s, age, float(int(i) % 4))
            n += 1
        i -= 1
    return out
