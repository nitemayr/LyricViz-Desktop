"""Tunnel: race down a tube that bumps and bristles with the music, with flashes ahead on the big hits.

A full-screen shader (no geometry), so it works in every frame shape. Each pixel's line of sight is stepped out
to where it meets the wall: a tube whose radius rises and falls with the song, like the landscape looks but all
the way round you. Lows and mids raise smooth ridges in frequency bands around the tube, highs make spikes
bristle. New sound enters deep ahead and rolls towards you at the speed you travel, so the bumps, the panels
and the vehicles all stream past together.

The track itself is read from the whole song ahead (path_table): it climbs as the music builds, dives when it
drops, kicks on the bass and banks with the mids. Vehicles are boxes (a body and a cabin) driving in grooves
between the ridges, slower than you, so you pass them. The biggest hits light a flash deep ahead and send a ring
of light rushing towards you. Everything is a pure function of time, so preview and export match.
"""
from __future__ import annotations

import math

import numpy as np

HIST_SECONDS = 6.0       # the spectrum history the renderer keeps (HIST frames at 30 fps)
ZF = 24.0                # depth where new sound enters the tunnel (matches the shader)

TUNNEL_FS = """#version 330
in vec2 v_uv; out vec4 frag;
uniform sampler2D u_hist;
uniform float u_time, u_travel, u_fa, u_bass, u_beat, u_level, u_high, u_react, u_twist, u_anim;
uniform vec3 c_top, c_horizon, c_low, c_mid, c_high, c_line, c_hl, c_sun;
uniform vec2 u_vp;            // where you're looking (sway)
uniform vec4 u_fl[4];         // flashes: ring depth, strength, age (s), colour 0..3
uniform float u_cars, u_cspeed;   // vehicles on/off, their speed along the tunnel (slower than you)
uniform float u_bumps, u_hk, u_zoom;  // bumps on/off; history used per unit of depth; beat zoom
uniform sampler2D u_path;     // the track's sideways/vertical path over the song (see path_table)
uniform float u_pt, u_pk, u_curve, u_roll;
uniform vec2 u_p0, u_slope;
const float R = 0.55, ZF = 24.0;          // tube radius; depth where new sound enters
const float NL = 10.0, SP = 3.4, LC = 1.0, HB = 0.12, HC = 0.075, DENS = 0.55;
float hh(vec2 p){ return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
float spec(float band, float age){ return texture(u_hist, vec2(clamp(band, 0.0, 1.0), 1.0 - clamp(age, 0.0, 1.0))).r; }
vec3 pick(float i){ return i < 0.5 ? c_hl : (i < 1.5 ? c_mid : (i < 2.5 ? c_line : c_sun)); }
float aline(float x, float w){ float d = abs(fract(x) - 0.5); float fw = fwidth(x) * 1.2 + w; return smoothstep(0.5 - fw, 0.5, d); }
vec2 axis(float z){            // where the tunnel's centre is at depth z ahead, relative to where you're heading
  vec2 p = texture(u_path, vec2(u_pt + z * u_pk, 0.5)).rg;
  return ((p - u_p0) - u_slope * z) * u_curve;
}
float twist(float z){ return z * 0.012 * u_twist + u_time * 0.01 * u_twist * u_anim; }
// How far the wall stands in from the tube's radius at angle a (turns) and depth z: smooth ridges from the lows
// and mids, bristling spikes from the highs, in frequency bands around the tube. Sound enters at ZF and rolls in.
float disp(float a, float z){
  float age = clamp((ZF - z) * u_hk, 0.0, 1.0);
  float band = abs(fract(a + 0.25) * 2.0 - 1.0);
  float e = spec(band * 0.75, age) * u_react;
  float w = z + u_travel;
  vec2 g = vec2(fract(a) * 20.0, w * 2.6);
  vec2 id = floor(g), f = fract(g) - 0.5;
  float cone = max(0.0, 1.0 - length(f) * 2.2);
  float spike = pow(cone, 1.3) * step(0.3, hh(id)) * (0.35 + spec(0.25 + 0.5 * hh(id + 3.1), age) * 1.6) * u_react;
  float d = 0.22 * e * e + 0.06 * e + 0.2 * spike * spike * (0.4 + e) + 0.03 * sin(w * 0.9 + fract(a) * 37.7) * u_level;
  if (u_cars > 0.5) {                                     // keep the lanes flat-ish: the vehicles drive in grooves
    float la = abs(fract(a * NL) - 0.5);
    d *= mix(0.12, 1.0, smoothstep(0.24, 0.36, la));
  }
  return clamp(d, 0.0, 0.55) * u_bumps;
}
void main(){
  vec2 q = (v_uv - 0.5) * vec2(u_fa, 1.0) / min(u_fa, 1.0) / u_zoom;
  float cr = cos(u_roll), sr = sin(u_roll);
  q = mat2(cr, sr, -sr, cr) * q;              // bank into the curves
  vec2 q0 = q - u_vp, c = vec2(0.0);
  for (int it = 0; it < 4; it++) { float zz = R / max(length(q0 - c), 1e-4); c = axis(zz) / zz; }
  float z0 = R / max(length(q0 - c), 1e-4);  // where the plain tube's wall would be
  // step along the line of sight from where the tallest bump could start to the plain wall, then refine
  float lo = z0 * 0.42, hi = z0 * 1.02, z = hi;
  float a = 0.0, rr = 0.0;
  if (u_bumps > 0.0) {
    float prev = lo;
    bool hit = false;
    for (int i = 1; i <= 14; i++) {
      float zz = mix(lo, hi, float(i) / 14.0);
      vec2 d = q0 - axis(zz) / zz;
      float aa = atan(d.y, d.x) / 6.28318 + twist(zz);
      if (length(d) * zz >= R * (1.0 - disp(aa, zz))) { lo = prev; hi = zz; hit = true; break; }
      prev = zz;
    }
    if (hit) {
      for (int i = 0; i < 5; i++) {
        float zm = 0.5 * (lo + hi);
        vec2 d = q0 - axis(zm) / zm;
        float aa = atan(d.y, d.x) / 6.28318 + twist(zm);
        if (length(d) * zm >= R * (1.0 - disp(aa, zm))) hi = zm; else lo = zm;
      }
    }
    z = hi;
  }
  vec2 d1 = q0 - axis(z) / z;
  float r1 = max(length(d1), 1e-4);
  a = atan(d1.y, d1.x) / 6.28318 + twist(z);
  float h = disp(a, z);
  // vehicles: boxes standing in the lanes, a body with a cabin; you see their tops and their rear faces
  float cz = 1e9; int cface = 0; float cu = 0.0, cv = 0.0, cid = 0.0, cpart = 0.0;
  if (u_cars > 0.5) {
    float a0 = atan(d1.y, d1.x) / 6.28318;
    for (int part = 0; part < 2; part++) {
      float hb = part == 0 ? HB : HB + HC;
      float x0 = part == 0 ? 0.0 : LC * 0.32, x1 = part == 0 ? LC : LC * 0.78;
      float zt = R * (1.0 - hb) / r1, zw = R / r1;
      float at = a0 + twist(zt);
      float lane = floor(at * NL), la = fract(at * NL) - 0.5;
      if (abs(la) > 0.3) continue;
      float off = hh(vec2(lane, 3.7)) * SP, drive = u_time * u_cspeed * (0.85 + 0.3 * hh(vec2(lane, 9.1)));
      float xt = zt + u_travel - drive - off, xw = zw + u_travel - drive - off;
      float k = floor(xt / SP), lx = xt - k * SP;
      if (lx > x0 && lx < x1 && hh(vec2(lane, k)) < DENS && zt < cz) {
        cz = zt; cface = 1; cu = la / 0.3; cv = (lx - x0) / (x1 - x0); cid = hh(vec2(k, lane)); cpart = float(part);
      }
      float kr = lx < x0 ? k : k + 1.0, rear = kr * SP + x0;
      if (rear <= xw && hh(vec2(lane, kr)) < DENS) {
        float zr = zt + (rear - xt);
        if (zr < cz) {
          cz = zr; cface = 2; cu = la / 0.3; cid = hh(vec2(kr, lane)); cpart = float(part);
          float lo2 = part == 0 ? 0.0 : HB;
          cv = ((1.0 - r1 * zr / R) - lo2) / (hb - lo2);
        }
      }
    }
    if (cz > z) cface = 0;                    // hidden behind a bump
  }
  float w = z + u_travel;
  float sect = floor(fract(a) * 32.0);
  float sb = abs(fract((sect + 0.5) / 32.0 + 0.25) * 2.0 - 1.0);
  float e = spec(sb * 0.75, clamp((ZF - z) * u_hk, 0.0, 1.0)) * u_react;
  float far = clamp(1.0 - fwidth(w) * 1.6, 0.0, 1.0);
  float ring = aline(w, 0.03) * far;
  float seam = aline(fract(a) * 32.0, 0.03) * clamp(1.0 - fwidth(a * 32.0) * 1.6, 0.0, 1.0);
  float rib = aline(w * 0.25, 0.015) * clamp(1.0 - fwidth(w * 0.25) * 1.6, 0.0, 1.0);
  // light: surfaces facing you (the fronts of ridges and spikes) catch it, the backs fall into shadow
  float slope = (disp(a, z + 0.12) - disp(a, z - 0.12)) / 0.24;
  float side = (disp(a + 0.004, z) - disp(a - 0.004, z)) / 0.008;
  float shade = clamp(0.55 + slope * 6.0 + side * 0.02, 0.12, 1.6);
  float hn = h / 0.4;
  vec3 col = mix(c_low * 0.5, c_mid * 0.8, smoothstep(0.0, 0.6, hn)) * shade;
  col = mix(col, c_hl * 1.1, smoothstep(0.55, 1.0, hn));                    // glowing tips
  col += c_line * (max(ring, seam) * (0.06 + e * 0.3) * (1.0 - smoothstep(0.1, 0.4, hn))
                   + rib * (0.2 + u_beat * 0.8 * u_react));
  if (cface > 0) {
    z = cz;
    vec3 body = pick(floor(cid * 4.0)) * 0.55 + vec3(0.04);
    float lit = 0.5 + e * 0.5 + u_beat * 0.25 * u_react;
    if (cface == 1) {
      col = body * (cpart > 0.5 ? 0.55 : 0.8) * lit;
      col += c_line * aline(cu * 0.5 + 0.5, 0.42) * 0.25;
      if (cpart > 0.5) col = mix(col, c_top * 0.4 + c_line * 0.15, 0.6);
    } else if (cpart < 0.5) {
      col = body * 0.45 * lit;
      float tl = step(0.55, abs(cu)) * step(abs(cu), 0.92) * step(0.45, cv) * step(cv, 0.78);
      col += vec3(1.0, 0.12, 0.08) * tl * (2.2 + u_bass * 2.0 * u_react);
      col += c_hl * step(abs(cu), 0.25) * step(0.5, cv) * step(cv, 0.72) * 0.35;
    } else {
      col = mix(c_top * 0.3, c_line * 0.4, smoothstep(0.0, 1.0, cv)) + body * 0.15;
    }
  }
  float fade = exp(-z * 0.085);
  col *= fade;
  for (int i = 0; i < 4; i++) {                 // flashes on big hits
    vec4 f = u_fl[i];
    if (f.y <= 0.0) continue;
    vec3 fc = pick(f.w);
    float k = f.y * exp(-f.z * 1.6);
    col += fc * exp(-abs(z - f.x) * 1.3) * k * 2.2 * (0.5 + 0.5 * hn + ring);
    col += fc * exp(-r1 * (5.0 + f.z * 12.0)) * f.y * exp(-f.z * 4.0) * 2.0;
    col += fc * f.y * exp(-f.z * 7.0) * 0.05;
  }
  vec3 core = mix(c_sun, c_hl, 0.35) * (0.15 + u_level * 0.5 * u_react + u_bass * 0.25 * u_react);
  col += core * exp(-length(q0 - axis(60.0) / 60.0) * 10.0);
  col = mix(col, c_horizon * 0.25, (1.0 - fade) * 0.35);
  frag = vec4(max(col, 0.0), 1.0);
}
"""


def _hash(k: int) -> float:
    return (math.sin(k * 127.1 + 311.7) * 43758.5453) % 1.0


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
