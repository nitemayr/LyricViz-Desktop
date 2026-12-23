"""Etherwave Storm look: the Synthwave ground under a storm sky.

Clouds roll across, lit from inside by lightning that strikes on the song's biggest beats (the same ranking the
performers' big jumps use, at most one strike every few beats, with a second flicker). Rain gets heavier when the
music is louder. Pure functions of time, so preview and export match.
"""
from __future__ import annotations

import math

import numpy as np

SKY_FS = """#version 330
uniform mat4 u_inv_vp; uniform vec3 u_cam;
uniform vec3 c_top, c_horizon, c_sun, c_mid, c_high;
uniform float u_pulse, u_beat, u_time, u_flash, u_bolt_x, u_seed, u_bolt_on;
in vec2 v_uv; out vec4 frag;
""" + "{NOISE}" + """
void main(){
  vec4 w = u_inv_vp * vec4(v_uv*2.0-1.0, 1.0, 1.0);
  vec3 d = normalize(w.xyz/w.w - u_cam);
  float y = d.y;
  vec3 col = mix(c_horizon, c_top, smoothstep(-0.02, 0.5, y));
  col = mix(col, c_horizon*0.55, smoothstep(0.0, -0.3, y));
  // clouds on a high layer, drifting with the wind
  vec2 cu = d.xz / max(y + 0.12, 0.02);
  vec2 wind = vec2(u_time*0.05, u_time*0.012);
  float c1 = fbm(cu*0.35 + wind);
  float c2 = fbm(cu*0.9 - wind*1.7 + c1*1.3);
  float dens = smoothstep(0.32, 0.78, c1*0.65 + c2*0.5) * smoothstep(-0.03, 0.12, y);
  vec3 cloud = mix(c_top*0.3, mix(c_mid, c_horizon, 0.5)*0.42, c2*c2);
  cloud += c_high*0.10*(u_pulse*0.8 + u_beat*0.4)*c2;                 // the storm glows with the bass
  col = mix(col, cloud, dens*0.92);
  // lightning: the bolt, and the clouds lit around it
  float ax = d.x / max(-d.z, 0.05);
  float yy = clamp(y, 0.0, 0.5);
  float jag = (vnoise(vec2(yy*14.0, u_seed)) - 0.5)*0.11 + (vnoise(vec2(yy*46.0, u_seed+7.0)) - 0.5)*0.035;
  float bx = u_bolt_x + jag + yy*0.25*(fract(u_seed*0.37) - 0.5);
  float near = exp(-abs(ax - u_bolt_x)*2.2);
  float glow = u_flash * (0.08 + 1.1*dens*near + 0.2*near);
  col += c_sun * glow;
  float top = 0.32 + 0.08*fract(u_seed*0.71);
  float on = u_bolt_on * step(0.0, y) * step(y, top);
  float core = exp(-abs(ax - bx)*900.0) + 0.35*exp(-abs(ax - bx)*120.0);
  float branch = exp(-abs(ax - (bx + (top - yy)*0.6*(fract(u_seed*1.3) - 0.5)))*500.0) * step(top*0.45, yy);
  col += mix(c_sun, vec3(1.0), 0.6) * on * (core + branch*0.6) * (1.5 + 3.0*u_flash);
  col += c_horizon * 0.25 * exp(-max(y, 0.0)*18.0);                    // glow along the horizon
  frag = vec4(col, 1.0);
}
"""

RAIN_FS = """#version 330
uniform float u_time, u_rain, u_flash, u_speed, u_fa;
uniform vec3 c_rain;
in vec2 v_uv; out vec4 frag;
float h1(float n){ return fract(sin(n*91.345)*47453.5453); }
void main(){
  vec3 col = vec3(0.0);
  for (int i = 0; i < 3; i++){
    float fi = float(i);
    float cols = 48.0 + fi*38.0;                   // nearer layers: fewer, longer, faster drops
    vec2 uv = vec2(v_uv.x*u_fa + v_uv.y*0.16, v_uv.y);  // slanted by the wind; same drop size in any frame
    float c = floor(uv.x*cols);
    float r1 = h1(c + fi*131.0), r2 = h1(c*1.7 + fi*17.0 + 3.0);
    if (r2 > u_rain) continue;
    float fx = fract(uv.x*cols) - 0.5 - (r1 - 0.5)*0.5;
    float yy = fract(uv.y*(1.2 + fi*0.5) + u_time*(1.9 - fi*0.45)*u_speed + r1*7.0);
    float len = 0.14 - fi*0.035;
    float drop = smoothstep(0.0, len*0.3, yy) * (1.0 - smoothstep(len*0.3, len, yy));
    float line = smoothstep(0.09 + fi*0.03, 0.0, abs(fx));
    col += c_rain * drop * line * (0.55 - fi*0.14);
  }
  frag = vec4(col * (0.35 + 1.4*u_flash), 1.0);
}
"""


def _strikes(a) -> tuple[np.ndarray, np.ndarray]:
    """Beat times and seeds of the strikes: the song's biggest beats, never closer than 4 beats apart."""
    cached = getattr(a, "_storm_strikes", None)
    if cached is not None:
        return cached
    from . import performers
    bt = performers._beat_times(a)
    ranks = performers._hit_ranks(a)
    times, seeds, last = [], [], -99
    for n in range(len(bt)):
        if ranks[n] >= 0.86 and n - last >= 4:
            times.append(bt[n])
            seeds.append(n)
            last = n
    out = (np.array(times), np.array(seeds, np.float64))
    a._storm_strikes = out
    return out


def lightning(a, t: float) -> dict:
    """Flash brightness, bolt position and seed at t."""
    none = {"flash": 0.0, "bolt_x": 0.0, "seed": 0.0, "bolt_on": 0.0}
    if a is None:
        return none
    times, seeds = _strikes(a)
    if not len(times):
        return none
    k = int(np.searchsorted(times, t + 1e-6)) - 1
    if k < 0:
        return none
    dt = t - float(times[k])
    if dt > 0.9:
        return none
    s = float(seeds[k])
    flash = math.exp(-dt * 8.0) + 0.6 * math.exp(-abs(dt - 0.13) * 45.0)      # strike, then a second flicker
    rnd = math.sin(s * 12.9898) * 43758.5453
    rnd -= math.floor(rnd)
    return {"flash": min(flash, 1.4), "bolt_x": (rnd - 0.5) * 1.3, "seed": s,
            "bolt_on": 1.0 if dt < 0.07 or 0.11 < dt < 0.2 else 0.0}
