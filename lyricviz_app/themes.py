"""Themed ground looks: Seasonal (eight seasons and holidays), Weed Style and Palm Trees Miami.

Built like the Mushrooms and Flowers worlds (worlds.py): a scrolling ground, instanced scenery and particles, lit
by the shared night()/day lighting. One engine, configured per theme by THEMES below; programs compile the first
time a theme is shown. Everything is a pure function of time, so preview and export match.

Scenery meshes are built here from simple solids: pines, round trees, bare trees, palms, eggs, puffy hearts,
snowmen, presents, city blocks and fan-leaf plants. Particles: snow, petals, leaves, fireflies, rising hearts,
smoke, confetti; New Year's adds fireworks that burst on the song's biggest beats.
"""
from __future__ import annotations

import math

import moderngl
import numpy as np

KINDS = ("seasonal", "weed", "miami")

# season key -> label, in calendar order
SEASONS = {"newyear": "New Year's", "valentines": "Valentine's Day", "easter": "Easter", "spring": "Spring",
           "summer": "Summer", "fall": "Fall", "winter": "Winter", "christmas": "Christmas"}

# mesh kinds (shader branches)
PINE, ROUND, BARE, PALM, EGG, HEART, SNOWMAN, GIFT, BLOCK, PLANT = range(10)
# particle modes and sprite shapes
SNOW, PETALS, LEAVES, FIREFLIES, HEARTS_UP, SMOKE, CONFETTI = range(7)
SHAPE = {SNOW: 0, PETALS: 1, LEAVES: 2, FIREFLIES: 0, HEARTS_UP: 3, SMOKE: 4, CONFETTI: 5}
# ground surfaces
GRASS, SNOWY, LITTER, BEACH, PINK, LUSH = range(6)

# theme -> settings.  props: (mesh kind, count, x placement, scale range, colour weights)
#   x placement: ("both", min |x|, spread) scattered either side of the path; ("far", min, max) wide; ("left", ...)
THEMES = {
    "newyear": dict(ground=SNOWY, amp=2.5, path=3.0, dots=0.0, pace=0.25, fog=0.012, mist=0.2, sky=(1, 0.05, 1, 0),
                    props=[(BLOCK, 70, ("far", 13.0, 34.0), (1.4, 2.4), (1, 1, 1, 0)),
                           (GIFT, 40, ("both", 3.0, 4.0), (0.45, 0.8), (1, 1, 1, 1)),
                           (PINE, 50, ("both", 5.0, 6.0), (0.9, 1.6), (1, 0, 0, 0))],
                    particles=CONFETTI, fireworks=True, lights=0.6, snow_on=0.0),
    "valentines": dict(ground=PINK, amp=3.0, path=2.6, dots=0.6, pace=0.2, fog=0.014, mist=0.35, sky=(1, 0.065, 0, 0),
                       props=[(HEART, 90, ("both", 2.6, 7.0), (0.5, 1.3), (1, 1, 0.5, 0)),
                              (ROUND, 60, ("both", 7.0, 9.0), (0.9, 1.5), (0, 1, 1, 0))],
                       particles=HEARTS_UP, snow_on=0.0),
    "easter": dict(ground=GRASS, amp=4.0, path=2.2, dots=1.0, pace=0.22, fog=0.011, mist=0.25, sky=(0, 0.09, 0, 0),
                   props=[(EGG, 140, ("both", 2.2, 6.0), (0.45, 1.25), (1, 1, 1, 1)),
                          (ROUND, 45, ("both", 8.0, 10.0), (1.0, 1.7), (0, 0, 1, 1))],
                   particles=PETALS, snow_on=0.0),
    "spring": dict(ground=GRASS, amp=4.5, path=2.4, dots=0.8, pace=0.2, fog=0.011, mist=0.3, sky=(0, 0.09, 0, 0),
                   props=[(ROUND, 110, ("both", 3.4, 9.0), (0.9, 1.7), (0, 0, 1, 1))],
                   particles=PETALS, blossom=1.0, snow_on=0.0),
    "summer": dict(ground=GRASS, amp=5.0, path=2.4, dots=0.35, pace=0.22, fog=0.009, mist=0.15, sky=(0, 0.1, 0, 0),
                   props=[(ROUND, 95, ("both", 3.6, 10.0), (1.0, 1.9), (0, 1, 0, 0))],
                   particles=FIREFLIES, snow_on=0.0),
    "fall": dict(ground=LITTER, amp=4.5, path=2.4, dots=0.0, pace=0.2, fog=0.013, mist=0.4, sky=(0, 0.085, 0, 0),
                 props=[(ROUND, 110, ("both", 3.4, 9.0), (0.9, 1.7), (1, 1, 0, 1)),
                        (BARE, 18, ("both", 4.0, 9.0), (0.9, 1.4), (1, 0, 0, 0))],
                 particles=LEAVES, snow_on=0.0),
    "winter": dict(ground=SNOWY, amp=4.0, path=2.6, dots=0.0, pace=0.18, fog=0.016, mist=0.55, sky=(1, 0.07, 1, 1),
                   props=[(BARE, 60, ("both", 3.4, 9.0), (0.9, 1.6), (1, 0, 0, 0)),
                          (PINE, 80, ("both", 5.0, 10.0), (0.9, 1.8), (1, 0, 0, 0))],
                   particles=SNOW, snow_on=1.0),
    "christmas": dict(ground=SNOWY, amp=3.5, path=2.6, dots=0.0, pace=0.18, fog=0.014, mist=0.3, sky=(1, 0.06, 1, 0),
                      props=[(PINE, 120, ("both", 3.4, 8.0), (0.8, 1.7), (1, 0, 0, 0)),
                             (GIFT, 60, ("both", 2.4, 3.0), (0.4, 0.8), (1, 1, 1, 1)),
                             (SNOWMAN, 14, ("both", 3.2, 4.0), (0.8, 1.1), (1, 0, 0, 0))],
                      particles=SNOW, lights=1.0, snow_on=1.0),
    "weed": dict(ground=LUSH, amp=3.5, path=2.0, dots=0.0, pace=0.2, fog=0.02, mist=0.7, sky=(1, 0.07, 1, 1),
                 props=[(PLANT, 210, ("both", 2.2, 7.0), (0.9, 1.7), (1, 1, 0, 0))],
                 particles=SMOKE, snow_on=0.0),
    "miami": dict(ground=BEACH, amp=1.4, path=1.6, dots=0.0, pace=0.3, fog=0.012, mist=0.25, sky=None, water=5.5,
                  props=[(PALM, 60, ("left", 2.2, 9.0), (1.0, 1.6), (1, 0, 0, 0))],
                  particles=None, silhouette=1.0, snow_on=0.0),
}


def theme_key(settings) -> str:
    if settings.scene == "seasonal":
        return settings.season if settings.season in SEASONS else "spring"
    return settings.scene if settings.scene in THEMES else "spring"


# ───────────────────────────── shaders ─────────────────────────────

HEAD = """
uniform sampler2D u_hist;
uniform float u_scroll, u_react, u_bass, u_beat, u_level, u_high, u_mid, u_time;
uniform float u_amp, u_path, u_water;
const float WF_FRONT = 44.0, WF_SPAN = 70.0;
%NOISE%
float spec(float band, float age){ return texture(u_hist, vec2(clamp(band,0.0,1.0), 1.0-clamp(age,0.0,1.0))).r; }
float roll_at(float py, float band){
  float age = (WF_FRONT - py) / WF_SPAN;
  return spec(band, age) * (1.0 - smoothstep(0.75, 1.0, age));
}
float world_h(vec2 p){
  vec2 w = vec2(p.x, p.y - u_scroll);
  float h = fbm(w*0.025)*u_amp - u_amp*0.45 + fbm(w*0.09 + 5.0)*0.45;
  h = mix(h*0.25, h, smoothstep(u_path, u_path + 9.0, abs(p.x)));
  h += u_react * roll_at(p.y, 0.08) * 0.6;
  if (u_water > 0.0) {
    float wm = smoothstep(u_water - 1.2, u_water + 1.0, p.x);
    float sea = -0.45 + 0.06*sin(w.y*0.8 + u_time*1.3 + p.x*0.35) + u_react*roll_at(p.y, 0.3)*0.2;
    h = mix(max(h, -0.1), sea, wm);
  }
  return h;
}
"""

GROUND_VS = """#version 330
%HEAD%
uniform mat4 u_vp; uniform float u_zoff;
in vec2 in_xz;
out vec2 v_xz; out vec3 v_n; out vec3 v_wp; out vec2 v_p;
void main(){
  vec2 p = in_xz;
  float h = world_h(p), e = 0.3;
  v_n = normalize(vec3(h - world_h(p+vec2(e,0.0)), e, h - world_h(p+vec2(0.0,e))));
  v_xz = vec2(p.x, p.y - u_scroll);
  v_p = p;
  v_wp = vec3(p.x, h, p.y + u_zoff);
  gl_Position = u_vp * vec4(v_wp, 1.0);
}
"""

FS_HEAD = """#version 330
%LIGHT%
uniform vec3 c_highlight;
uniform float u_beat, u_high, u_react, u_scroll, u_time, u_water, u_snow, u_dots, u_path;
uniform int u_surface;
float fogk(vec3 wp){ return exp(-u_fog*length(wp - u_cam)); }
float heart_d(vec2 q){            // < 0 inside a heart of size ~1 centred on 0
  q.y = -q.y*1.1 + 0.25; q.x = abs(q.x);
  if (q.y + q.x > 1.0) return length(q - vec2(0.25, 0.75)) - 0.3536;
  return min(length(q - vec2(0.0, 1.0)), length(q - 0.5*max(q.x + q.y, 0.0))) * sign(q.x - q.y);
}
"""

GROUND_FS = """
in vec2 v_xz; in vec3 v_n; in vec3 v_wp; in vec2 v_p; out vec4 frag;
void main(){
  vec3 n = normalize(v_n);
  float v = n2(v_xz*0.45)*0.6 + n2(v_xz*3.1)*0.4;
  float path = 1.0 - smoothstep(u_path*0.55, u_path*0.55 + 1.2, abs(v_p.x + (n2(vec2(v_xz.y*0.2, 3.0)) - 0.5)*0.8));
  vec3 base; vec3 em = vec3(0.0);
  if (u_surface == 1) {                                   // snow
    base = mix(c_high*0.82, c_high, v);
    base = mix(base, base*0.78 + c_low*0.15, path*0.7);
    vec2 g = v_xz*6.0; float r = h2(floor(g));
    float gl = step(0.985, r) * smoothstep(0.25, 0.0, length(fract(g) - 0.5));
    em += c_line * gl * (0.4 + u_high*2.0*u_react) * 1.5;
  } else if (u_surface == 2) {                            // leaf litter
    base = mix(c_low, c_high, v);
    vec2 g = v_xz*3.3; float r = h2(floor(g));
    vec2 q = fract(g) - 0.5; float a = r*6.28; q = mat2(cos(a), -sin(a), sin(a), cos(a))*q;
    float leaf = step(0.35, r) * (1.0 - smoothstep(0.0, 0.05, length(q*vec2(1.0, 2.2)) - 0.26));
    vec3 lc = r > 0.8 ? c_highlight : (r > 0.6 ? c_sun : c_mid);
    base = mix(base, lc*0.85, leaf*0.85*(1.0 - path*0.5));
  } else if (u_surface == 3) {                            // sand and sea
    float sea = smoothstep(u_water - 0.6, u_water + 0.6, v_p.x);
    vec3 sand = mix(c_high*0.75, c_high, v);
    vec3 water = mix(c_low, c_low*1.6 + c_mid*0.08, n2(v_xz*vec2(0.3, 0.9) + u_time*0.1));
    base = mix(sand, water, sea);
    float wave = 1.0 - smoothstep(0.0, 0.12, abs(fract(v_xz.y*0.18 + v_p.x*0.05 - u_time*0.05) - 0.5));
    float foam = (1.0 - smoothstep(0.0, 0.7, abs(v_p.x - u_water))) * (0.6 + 0.4*sin(v_xz.y*1.3 + u_time*2.0));
    em += c_line * sea * wave * (0.25 + u_beat*1.2*u_react) * smoothstep(-60.0, 10.0, v_wp.z);
    em += vec3(0.9) * foam * 0.5;
    em += c_sun * sea * pow(max(0.0, 1.0 - abs(v_p.x - 18.0)/16.0), 2.0) * 0.25 * n2(v_xz*vec2(2.0, 0.4) + u_time);
  } else if (u_surface == 4) {                            // pink, little hearts
    base = mix(c_low, c_high, v);
    vec2 g = v_xz*1.6; vec2 id = floor(g); float r = h2(id);
    float hd = heart_d((fract(g) - 0.5)*3.2);
    float hm = step(0.55, r) * (1.0 - smoothstep(-0.02, 0.03, hd));
    base = mix(base, r > 0.8 ? c_highlight : c_mid, hm*0.75*u_dots);
    em += (r > 0.8 ? c_highlight : c_mid) * hm * (0.08 + u_beat*0.5*u_react) * u_dots;
  } else if (u_surface == 5) {                            // lush grass
    base = mix(c_low, c_high*0.5, v*v);
    vec2 g = v_xz*vec2(9.0, 4.0); float r = h2(floor(g));
    base *= 0.8 + 0.4*r;
  } else {                                                // grass and flowers
    base = mix(c_low, c_high, v) * 1.2;
    vec2 g = v_xz*2.6; float r = h2(floor(g));
    float d = step(1.0 - 0.1*u_dots, r) * smoothstep(0.32, 0.12, length(fract(g) - 0.5));
    vec3 fc = r > 0.966 ? c_highlight : (r > 0.933 ? c_mid : c_sun);
    base = mix(base, fc, d*0.9);
  }
  base = mix(base, base*0.85 + vec3(0.08), path*(u_surface == 1 ? 0.0 : 0.35));
  frag = vec4(night(base, n, v_wp, v_xz) + em*fogk(v_wp), 1.0);
}"""

PROP_VS = """#version 330
%HEAD%
uniform mat4 u_vp; uniform float u_zoff; uniform int u_kind;
in vec3 in_pos; in vec3 in_norm; in float in_part;
in vec4 in_inst;   // x, z0, scale, band
in vec2 in_var;    // colour 0..3, phase
out vec3 v_n; out vec3 v_wp; out vec2 v_xz; out float v_part; out vec3 v_lp; out float v_band; out float v_col;
out float v_ph;
mat3 roty(float a){ float c = cos(a), s = sin(a); return mat3(vec3(c,0,-s), vec3(0,1,0), vec3(s,0,c)); }
mat3 rotz(float a){ float c = cos(a), s = sin(a); return mat3(vec3(c,s,0), vec3(-s,c,0), vec3(0,0,1)); }
void main(){
  float z = -55.0 + mod(in_inst.y + u_scroll, 110.0);
  vec2 p = vec2(in_inst.x, z);
  float s = spec(in_inst.w, 0.0);
  float ph = in_var.y;
  vec3 lp = in_pos; vec3 n = in_norm; float lift = 0.0;
  if (u_kind == 8) {                 // city block: own height and width
    float hgt = 2.5 + 7.0*fract(ph*3.17), wid = 1.6 + 1.6*fract(ph*7.31);
    lp *= vec3(wid, hgt, wid);
    v_lp = lp;
  } else {
    v_lp = in_pos;
  }
  float k = s*u_react;
  if (u_kind == 0 || u_kind == 1 || u_kind == 2 || u_kind == 3 || u_kind == 9) {   // plants sway
    float sw = (sin(u_time*1.1 + ph + p.x*0.2)*0.06 + sin(u_time*2.7 + ph*2.0)*0.02) * (1.0 + u_level*1.5);
    if (u_kind == 3) sw *= 0.6;
    lp.x += sw*lp.y*lp.y*(u_kind == 9 ? 0.5 : 0.18);
    float b = 1.0 + k*(u_kind == 9 ? 0.25 : 0.07) + u_beat*u_react*0.04;
    lp = vec3(lp.x*b, lp.y*(1.0 + (b - 1.0)*0.5), lp.z*b);
    if (u_kind != 3) { lp = roty(ph)*lp; n = roty(ph)*n; }
  } else if (u_kind == 4) {          // eggs rock and squash
    float rock = sin(u_time*2.2 + ph)*0.12*(0.3 + k);
    lp.y *= 1.0 + k*0.18; lp.xz *= 1.0 - k*0.08;
    lp = rotz(rock)*lp; n = rotz(rock)*n;
  } else if (u_kind == 5) {          // hearts float, spin and beat
    float b = 1.0 + u_beat*u_react*0.22 + k*0.12;
    lp = roty(u_time*0.7 + ph)*(lp*b); n = roty(u_time*0.7 + ph)*n;
    lift = 1.3 + sin(u_time*1.3 + ph)*0.35;
  } else if (u_kind == 7 || u_kind == 6) {   // presents hop, snowmen bob
    lift = (u_kind == 7 ? 0.25 : 0.05) * u_beat * u_react * fract(ph*5.3);
    lp.y *= 1.0 + k*0.12;
    lp = roty(ph)*lp; n = roty(ph)*n;
  } else if (u_kind == 8) {
    lp = roty(floor(ph*4.0)*1.5708)*lp;
  }
  if (u_kind == 3) { float r = (ph - 3.14)*0.3; lp = roty(r)*lp; n = roty(r)*n; }   // palms lean towards the sea
  v_part = in_part; v_band = s; v_col = in_var.x; v_ph = ph;
  v_wp = lp*in_inst.z + vec3(p.x, world_h(p) - 0.05 + lift*in_inst.z, z + u_zoff);
  v_n = n;
  v_xz = vec2(p.x, in_inst.y);
  gl_Position = u_vp * vec4(v_wp, 1.0);
}
"""

PROP_FS = """
uniform int u_kind; uniform float u_lights, u_blossom, u_silhouette;
in vec3 v_n; in vec3 v_wp; in vec2 v_xz; in float v_part; in vec3 v_lp; in float v_band; in float v_col;
in float v_ph;
out vec4 frag;
vec3 pick(float i){ return i < 0.5 ? c_mid : (i < 1.5 ? c_highlight : (i < 2.5 ? c_sun : c_line)); }
float h3(vec3 p){ return h2(p.xy + p.z*17.13); }
void main(){
  vec3 n = normalize(gl_FrontFacing ? v_n : -v_n);
  vec3 base; vec3 em = vec3(0.0);
  vec3 bark = mix(c_low, vec3(0.16, 0.1, 0.06), 0.6);
  if (u_kind == 0) {                                     // pine
    if (v_part < 0.5) base = bark;
    else {
      base = mix(c_high*0.35, vec3(0.05, 0.22, 0.12), 0.6) * (0.75 + 0.5*n2(v_lp.xz*9.0 + v_lp.y*6.0));
      if (u_lights > 0.0) {
        vec3 g = v_lp*vec3(9.0, 7.0, 9.0) + v_ph*13.0; float r = h3(floor(g));
        float spot = step(0.78, r) * (1.0 - smoothstep(0.12, 0.3, length(fract(g) - 0.5)));
        float tw = 0.45 + 0.55*sin(u_time*3.0 + r*60.0);
        em += pick(floor(r*40.0)) * spot * (0.8 + tw + u_beat*2.5*u_react) * 2.2 * u_lights;
      }
    }
  } else if (u_kind == 1) {                              // round tree
    if (v_part < 0.5) base = bark;
    else {
      vec3 leaf = pick(v_col);
      float speck = n2(v_lp.xz*11.0 + v_lp.y*9.0);
      base = leaf * (0.6 + 0.5*speck);
      if (u_blossom > 0.0) base = mix(base, vec3(1.0, 0.92, 0.96), step(0.72, speck)*0.7*u_blossom);
      em += leaf * v_band * 0.35 * u_react;
    }
  } else if (u_kind == 2) {                              // bare tree
    base = bark*1.2;
  } else if (u_kind == 3) {                              // palm
    if (v_part < 0.5) base = mix(vec3(0.42, 0.3, 0.18), vec3(0.3, 0.2, 0.12), smoothstep(0.3, 0.7, fract(v_lp.y*6.0)));
    else base = mix(c_high*0.5, vec3(0.1, 0.35, 0.12), 0.5);
    if (u_silhouette > 0.0) {
      base = mix(base, c_low*0.35, 0.8*u_silhouette);
      float rim = pow(1.0 - abs(dot(n, normalize(u_cam - v_wp))), 4.0);
      em += c_mid * rim * (0.12 + v_band*0.6*u_react + u_beat*0.25*u_react) * u_silhouette;
    }
  } else if (u_kind == 4) {                              // egg
    vec3 a = pick(v_col), b = pick(mod(v_col + 1.0 + floor(v_ph), 4.0));
    float y = v_lp.y*7.0;
    float zig = abs(fract(y + 0.25*sin(atan(v_lp.z, v_lp.x)*6.0)) - 0.5);
    float st = step(0.33, zig);
    float dots = step(0.82, n2(vec2(atan(v_lp.z, v_lp.x)*3.0, v_lp.y*12.0)));
    base = mix(a, b, max(1.0 - st, dots)) * 0.9 + 0.08;
    em += a * v_band * 0.3 * u_react;
  } else if (u_kind == 5) {                              // heart
    base = pick(v_col);
    em += base * (0.25 + v_band*1.4*u_react + u_beat*0.9*u_react);
  } else if (u_kind == 6) {                              // snowman
    base = v_part < 0.5 ? vec3(0.92, 0.94, 1.0) : (v_part < 1.5 ? vec3(0.03) : (v_part < 2.5 ? vec3(1.0, 0.45, 0.1)
          : vec3(0.05)));
  } else if (u_kind == 7) {                              // present
    vec3 a = pick(v_col);
    base = v_part < 0.5 ? a*0.85 : mix(vec3(0.95, 0.85, 0.4), pick(mod(v_col + 2.0, 4.0)), 0.4);
    em += a * v_band * 0.4 * u_react;
  } else if (u_kind == 8) {                              // city block, windows lit
    base = c_low*0.5 + vec3(0.02);
    vec2 w = vec2(abs(n.x) > 0.5 ? v_lp.z : v_lp.x, v_lp.y) * vec2(2.2, 2.6);
    vec2 id = floor(w); float r = h2(id + v_ph*31.0);
    float win = step(0.25, fract(w.x)) * step(0.3, fract(w.y)) * step(abs(n.y), 0.5) * step(0.45, r);
    float on = step(0.3, fract(r*7.0 + floor(u_time*0.5 + r*3.0)*0.37));
    em += mix(c_sun, c_line, step(0.8, r)) * win * on * (0.7 + v_band*2.0*u_react) * 1.4;
  } else {                                               // fan-leaf plant
    if (v_part < 0.5) base = c_high*0.45;
    else if (v_part < 1.5) {
      base = mix(c_high*0.55, c_high*0.95, n2(v_lp.xz*5.0 + v_ph));
      em += c_line * (0.02 + v_band*0.6*u_react + u_beat*0.2*u_react) * 0.5;
    } else {
      base = mix(c_high, c_mid, 0.5);
      em += c_mid * (0.1 + v_band*0.9*u_react) * 0.5;
    }
  }
  if (u_snow > 0.0 && u_kind != 5 && u_kind != 6 && u_kind != 8)
    base = mix(base, vec3(0.94, 0.96, 1.0), smoothstep(0.55, 0.85, n.y) * u_snow);
  frag = vec4(night(base, n, v_wp, v_xz) + em*fogk(v_wp), 1.0);
}"""

PART_VS = """#version 330
%HEAD%
uniform mat4 u_vp; uniform float u_zoff, u_px, u_speed; uniform int u_mode;
uniform vec3 c_p1, c_p2, c_p3;
in vec4 in_w;   // x, z0, phase, size
out float v_a; out vec3 v_col; out float v_rot;
void main(){
  float z = -55.0 + mod(in_w.y + u_scroll, 110.0);
  float x = in_w.x, ph = in_w.z, y, a = 1.0, size = in_w.w, rot = ph*6.28;
  float t = u_time*u_speed;
  vec3 col = ph < 0.5 ? c_p1 : (ph < 0.8 ? c_p2 : c_p3);
  if (u_mode == 0 || u_mode == 1 || u_mode == 2 || u_mode == 6) {      // falling: snow, petals, leaves, confetti
    float fall = u_mode == 0 ? 1.3 : (u_mode == 6 ? 1.6 : 0.8);
    float H = 16.0;
    float fy = mod(t*fall + ph*H*7.3, H);
    y = H - fy - 1.0;
    x += sin(t*0.7 + ph*40.0)*(u_mode == 0 ? 0.6 : 1.4) + t*0.25*(u_mode == 2 ? 1.0 : 0.3);
    x = mod(x + 40.0, 80.0) - 40.0;
    y += world_h(vec2(x, z))*0.5;
    rot += t*(u_mode == 2 ? 2.5 : 1.2)*(ph - 0.5);
    a = (u_mode == 0 ? 0.55 : 0.8) * smoothstep(0.0, 1.5, y - world_h(vec2(x, z))) * (0.8 + u_mid*0.6*u_react);
    if (u_mode == 6) a *= 0.6 + 0.6*sin(t*6.0 + ph*80.0) + u_beat*u_react;
  } else if (u_mode == 3) {                                       // fireflies / summer motes
    x += sin(t*0.4 + ph*30.0)*1.5;
    y = world_h(vec2(x, z)) + 0.6 + 2.2*fract(ph*13.7) + sin(t*0.9 + ph*20.0)*0.4;
    a = (0.2 + u_high*1.8*u_react + u_beat*0.4*u_react) * (0.5 + 0.5*sin(t*2.3 + ph*50.0));
  } else if (u_mode == 4) {                                       // hearts rising
    float rise = mod(t*0.6 + ph*9.0, 9.0);
    x += sin(t*0.8 + ph*20.0)*0.7;
    y = world_h(vec2(x, z)) + 0.2 + rise;
    rot = sin(t*1.5 + ph*10.0)*0.4;
    a = (0.45 + u_mid*0.9*u_react + u_beat*0.5*u_react) * smoothstep(0.0, 1.0, rise) * (1.0 - smoothstep(6.5, 9.0, rise));
  } else {                                                        // smoke puffs drifting
    float age = fract(t*0.05 + ph*3.1);
    x += t*0.3 + sin(ph*30.0)*3.0; x = mod(x + 40.0, 80.0) - 40.0;
    y = world_h(vec2(x, z)) + 0.4 + age*5.0;
    size *= 1.0 + age*2.5 + u_bass*0.4*u_react;
    a = 0.13 * smoothstep(0.0, 0.25, age) * (1.0 - smoothstep(0.6, 1.0, age)) * (1.0 + u_level*0.6);
  }
  a *= smoothstep(-55.0, -35.0, z) * (1.0 - smoothstep(25.0, 40.0, z));
  vec4 c = u_vp * vec4(x, y, z + u_zoff, 1.0);
  gl_Position = c;
  v_a = a; v_col = col; v_rot = rot;
  gl_PointSize = size * u_px * (1.0 + u_beat*0.25*u_react) * 26.0 / max(c.w, 1.0);
}
"""

SPRITE_FS = """#version 330
uniform int u_shape;
in float v_a; in vec3 v_col; in float v_rot; out vec4 frag;
float heart_d(vec2 q){
  q.y = -q.y*1.1 + 0.25; q.x = abs(q.x);
  if (q.y + q.x > 1.0) return length(q - vec2(0.25, 0.75)) - 0.3536;
  return min(length(q - vec2(0.0, 1.0)), length(q - 0.5*max(q.x + q.y, 0.0))) * sign(q.x - q.y);
}
void main(){
  vec2 q = gl_PointCoord - 0.5;
  float c = cos(v_rot), s = sin(v_rot);
  q = mat2(c, -s, s, c)*q;
  float m, glow = 2.2;
  if (u_shape == 1) {               // petal
    m = 1.0 - smoothstep(0.0, 0.06, length(q*vec2(1.0, 2.0)) - 0.34); glow = 1.4;
  } else if (u_shape == 2) {        // leaf: pointed oval with a vein
    vec2 l = q*vec2(1.0, 2.2);
    m = (1.0 - smoothstep(0.0, 0.05, length(l) - 0.42 + abs(q.x)*0.25)) * (1.0 - 0.4*(1.0 - smoothstep(0.0, 0.03, abs(q.y))));
    glow = 1.2;
  } else if (u_shape == 3) {        // heart
    m = 1.0 - smoothstep(-0.02, 0.04, heart_d(q*2.6)); glow = 1.8;
  } else if (u_shape == 4) {        // smoke
    float r = length(q)*2.0; m = exp(-r*r*2.5); glow = 1.0;
  } else if (u_shape == 5) {        // sparkle
    float r = length(q)*2.0;
    m = exp(-r*r*6.0) + max(0.0, 1.0 - abs(q.x)*14.0 - abs(q.y)*1.8) + max(0.0, 1.0 - abs(q.y)*14.0 - abs(q.x)*1.8);
  } else {
    float r = length(q)*2.0; m = exp(-r*r*3.0);
  }
  frag = vec4(v_col * v_a * m * glow, 1.0);
}
"""

FIRE_VS = """#version 330
uniform mat4 u_vp; uniform float u_px;
uniform vec4 u_fw[8];       // burst centre xyz, age (s); age < 0 = not yet
uniform vec3 u_fwc[8];
in vec4 in_d;               // direction xyz, slot + speed jitter (fraction)
out float v_a; out vec3 v_col;
void main(){
  int k = int(in_d.w);
  vec4 b = u_fw[k];
  float age = b.w, sp = 5.5 + fract(in_d.w)*3.5;
  float r = sp * (1.0 - exp(-age*2.2)) * 0.95;
  vec3 p = b.xyz + in_d.xyz*r + vec3(0.0, -0.75*age*age, 0.0);
  float a = (age < 0.0 || age > 2.8) ? 0.0 : (1.0 - smoothstep(0.5, 2.8, age)) * 1.6;
  a *= 0.75 + 0.25*sin(age*30.0 + fract(in_d.w)*60.0);
  a += (age >= 0.0 && age < 0.12) ? 1.5 : 0.0;
  vec4 c = u_vp * vec4(p, 1.0);
  gl_Position = c;
  v_a = a; v_col = mix(u_fwc[k], vec3(1.0, 0.95, 0.85), exp(-age*3.0));
  gl_PointSize = u_px * 26.0 * 13.0 * (0.6 + 0.8*exp(-age*1.5)) / max(c.w, 1.0);
}
"""


# ───────────────────────────── meshes ─────────────────────────────

def _grid(P: np.ndarray, part: float, wrap: bool = True) -> list:
    """Triangles with smooth normals from a grid of points P[rows, cols, 3] (cols wrap around)."""
    R, C, _ = P.shape
    cols = C if wrap else C - 1
    tris = []
    for i in range(R - 1):
        for j in range(cols):
            j1 = (j + 1) % C
            tris.append((i, j, i + 1, j, i + 1, j1))
            tris.append((i, j, i + 1, j1, i, j1))
    N = np.zeros_like(P)
    for a0, a1, b0, b1, c0, c1 in tris:
        a, b, c = P[a0, a1], P[b0, b1], P[c0, c1]
        fn = np.cross(b - a, c - a)
        for r, q in ((a0, a1), (b0, b1), (c0, c1)):
            N[r, q] += fn
    N /= np.maximum(np.linalg.norm(N, axis=2, keepdims=True), 1e-9)
    out = []
    for a0, a1, b0, b1, c0, c1 in tris:
        for r, q in ((a0, a1), (b0, b1), (c0, c1)):
            out.append([*P[r, q], *N[r, q], part])
    return out


def _revolve(profile, part, seg=14, centre=(0, 0, 0), lumpy=0.0, seed=0):
    """Solid of revolution: profile = [(radius, y), ...] from bottom to top."""
    P = np.zeros((len(profile), seg, 3))
    rng = np.random.default_rng(seed)
    bumps = rng.uniform(-1, 1, (len(profile), seg)) * lumpy
    for i, (r, y) in enumerate(profile):
        for j in range(seg):
            a = j / seg * math.tau
            rr = r * (1 + bumps[i, j]) if 0 < i < len(profile) - 1 else r
            P[i, j] = (centre[0] + rr * math.cos(a), centre[1] + y, centre[2] + rr * math.sin(a))
    return _grid(P, part)


def _sphere(c, rx, ry, rz, part, rows=8, seg=12, lumpy=0.0, seed=0):
    prof = [(math.sin(math.pi * i / rows), -math.cos(math.pi * i / rows)) for i in range(rows + 1)]
    out = _revolve(prof, part, seg, (0, 0, 0), lumpy, seed)
    for v in out:
        v[0], v[1], v[2] = c[0] + v[0] * rx, c[1] + v[1] * ry, c[2] + v[2] * rz
        nx, ny, nz = v[3] / rx, v[4] / ry, v[5] / rz
        ln = math.sqrt(nx * nx + ny * ny + nz * nz) or 1
        v[3], v[4], v[5] = nx / ln, ny / ln, nz / ln
    return out


def _tube(a, b, r0, r1, part, seg=7):
    """Tapered cylinder from point a to point b."""
    a, b = np.array(a, float), np.array(b, float)
    d = b - a
    ln = np.linalg.norm(d)
    w = d / ln
    u = np.cross(w, [0, 0, 1] if abs(w[1]) > 0.9 else [0, 1, 0])
    u /= np.linalg.norm(u)
    v = np.cross(w, u)
    P = np.zeros((2, seg, 3))
    for i, (c, r) in enumerate(((a, r0), (b, r1))):
        for j in range(seg):
            t = j / seg * math.tau
            P[i, j] = c + (u * math.cos(t) + v * math.sin(t)) * r
    return _grid(P, part)


def _box(c, s, part, rot=0.0):
    from .renderer import cube_mesh
    out = []
    ca, sa = math.cos(rot), math.sin(rot)
    for row in cube_mesh():
        x, y, z = row[0] * s[0], (row[1] - 0.5) * s[1], row[2] * s[2]
        nx, ny, nz = row[3:6]
        out.append([c[0] + x * ca - z * sa, c[1] + y, c[2] + x * sa + z * ca, nx * ca - nz * sa, ny, nx * sa + nz * ca,
                    part])
    return out


def pine_mesh():
    out = _tube((0, 0, 0), (0, 0.6, 0), 0.12, 0.1, 0.0)
    for base, top, r in ((0.4, 1.6, 0.85), (1.0, 2.25, 0.65), (1.6, 2.9, 0.45)):
        out += _revolve([(0.0, base - 0.05), (r, base), (r * 0.55, (base + top) / 2), (0.0, top)], 1.0, 12)
    return out


def round_tree_mesh(seed=3):
    out = _tube((0, 0, 0), (0, 1.3, 0), 0.14, 0.1, 0.0)
    out += _tube((0, 1.0, 0), (0.35, 1.6, 0.1), 0.07, 0.05, 0.0)
    out += _sphere((0, 1.95, 0), 0.95, 0.8, 0.95, 1.0, rows=7, seg=12, lumpy=0.12, seed=seed)
    out += _sphere((0.55, 1.65, 0.3), 0.55, 0.5, 0.55, 1.0, rows=5, seg=10, lumpy=0.1, seed=seed + 1)
    out += _sphere((-0.5, 1.7, -0.25), 0.5, 0.45, 0.5, 1.0, rows=5, seg=10, lumpy=0.1, seed=seed + 2)
    return out


def bare_tree_mesh(seed=5):
    rng = np.random.default_rng(seed)
    out = []

    def branch(a, d, ln, r, depth):
        b = np.array(a) + np.array(d) * ln
        out.extend(_tube(a, b, r, r * 0.65, 0.0, 6))
        if depth == 0:
            return
        for _ in range(2 if depth < 2 else 3):
            nd = np.array(d) + rng.normal(0, 0.55, 3)
            nd[1] = abs(nd[1]) + 0.35
            nd /= np.linalg.norm(nd)
            branch(b, nd, ln * rng.uniform(0.55, 0.75), r * 0.6, depth - 1)

    branch((0, 0, 0), (0, 1, 0), 1.2, 0.14, 3)
    return out


def palm_mesh():
    out = []
    pts = [(0.0, 0.0)]
    for i in range(1, 9):
        y = i * 0.5
        pts.append((0.06 * y * y, y))                       # trunk curves over in +x
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        out += _tube((x0, y0, 0), (x1, y1, 0), 0.16 - y0 * 0.012, 0.16 - y1 * 0.012, 0.0, 7)
    tx, ty = pts[-1]
    for f in range(9):                                      # drooping fronds, flat strips
        a = f / 9 * math.tau + 0.2
        dx, dz = math.cos(a), math.sin(a)
        px, pz = -dz, dx
        rows = []
        for i in range(8):
            s = i / 7
            ln = 2.3 * s
            x = tx + dx * ln
            z = dz * ln
            y = ty + 0.5 * s - 1.5 * s * s
            w = 0.38 * math.sin(math.pi * min(s * 1.15, 1.0)) + 0.02
            rows.append([(x - px * w, y - 0.05 * s, z - pz * w), (x, y + 0.06, z), (x + px * w, y - 0.05 * s, z + pz * w)])
        out += _grid(np.array(rows), 1.0, wrap=False)
    return out


def egg_mesh():
    prof = []
    for i in range(11):
        th = math.pi * i / 10
        prof.append((0.42 * math.sin(th) * (1 + 0.16 * math.cos(th)), 0.62 * (1 - math.cos(th))))
    return _revolve(prof, 0.0, 16)


def heart_mesh():
    C, R = 40, 8
    outline = []
    for j in range(C):
        t = j / C * math.tau
        x = 16 * math.sin(t) ** 3 / 17
        y = (13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)) / 17
        outline.append((x * 0.55, y * 0.55))
    P = np.zeros((2 * R + 1, C, 3))
    for i in range(2 * R + 1):
        phi = -math.pi / 2 + math.pi * i / (2 * R)
        s, z = math.cos(phi), 0.22 * math.sin(phi)
        for j, (x, y) in enumerate(outline):
            P[i, j] = (x * s, y * s + 0.05, z)
    return _grid(P, 0.0)                                    # upright in x/y, facing +z


def snowman_mesh():
    out = _sphere((0, 0.42, 0), 0.45, 0.42, 0.45, 0.0, 8, 12)
    out += _sphere((0, 1.05, 0), 0.32, 0.3, 0.32, 0.0, 8, 12)
    out += _sphere((0, 1.5, 0), 0.22, 0.21, 0.22, 0.0, 7, 12)
    for c in ((-0.08, 1.56, 0.19), (0.08, 1.56, 0.19), (0, 1.12, 0.31), (0, 0.98, 0.31), (0, 0.6, 0.43)):
        out += _sphere(c, 0.035, 0.035, 0.035, 1.0, 4, 6)
    out += _tube((0, 1.5, 0.2), (0, 1.48, 0.42), 0.04, 0.005, 2.0, 6)
    out += _tube((0, 1.66, 0), (0, 1.69, 0), 0.32, 0.32, 3.0, 12)
    out += _tube((0, 1.68, 0), (0, 1.98, 0), 0.18, 0.18, 3.0, 12)
    return out


def gift_mesh():
    out = _box((0, 0.5, 0), (1, 1, 1), 0.0)
    out += _box((0, 0.5, 0), (1.02, 1.02, 0.16), 1.0)
    out += _box((0, 0.5, 0), (0.16, 1.02, 1.02), 1.0)
    out += _box((0.12, 1.08, 0), (0.28, 0.16, 0.1), 1.0, 0.6)
    out += _box((-0.12, 1.08, 0), (0.28, 0.16, 0.1), 1.0, -0.6)
    return out


def block_mesh():
    return _box((0, 0.5, 0), (1, 1, 1), 0.0)


def plant_mesh(seed=9):
    """A stylised fan-leaf plant: stem, tiers of seven-fingered leaves, a bud on top."""
    rng = np.random.default_rng(seed)
    out = _tube((0, 0, 0), (0, 1.7, 0), 0.05, 0.025, 0.0, 6)
    lens = (0.35, 0.6, 0.85, 1.0, 0.85, 0.6, 0.35)
    for tier in range(4):
        y = 0.3 + tier * 0.36
        size = 1.25 - tier * 0.2
        for side in (0, 1):
            yaw = tier * 1.5708 * 0.5 + side * math.pi + rng.uniform(-0.2, 0.2)
            pitch = 0.5 + tier * 0.08
            d = np.array([math.cos(yaw), 0.0, math.sin(yaw)])
            up = np.array([0.0, 1.0, 0.0])
            out += _tube((0, y, 0), (d[0] * 0.18 * size, y + 0.05, d[2] * 0.18 * size), 0.015, 0.01, 0.0, 4)
            base = np.array([d[0] * 0.18 * size, y + 0.05, d[2] * 0.18 * size])
            side_v = np.cross(up, d)
            for k, ln in enumerate(lens):                   # leaflets fan out across the leaf
                ang = (k - 3) * 0.42
                ld = d * math.cos(ang) + side_v * math.sin(ang)
                ld = ld * math.cos(pitch * (1 - abs(k - 3) * 0.12)) + up * math.sin(pitch * (1 - abs(k - 3) * 0.12))
                ld /= np.linalg.norm(ld)
                pv = np.cross(ld, up)
                pv /= np.linalg.norm(pv) + 1e-9
                L = ln * 0.7 * size
                rows = []
                for i in range(7):
                    s = i / 6
                    w = 0.1 * size * math.sin(math.pi * s) ** 0.8 * (1.0 if i % 2 else 0.72)
                    c = base + ld * L * s - up * 0.08 * s * s * L
                    rows.append([c - pv * w, c + np.array([0, 0.004, 0]), c + pv * w])
                out += _grid(np.array(rows), 1.0, wrap=False)
    out += _sphere((0, 1.72, 0), 0.06, 0.16, 0.06, 2.0, 5, 8, lumpy=0.2, seed=seed)
    return out


MESHES = {PINE: pine_mesh, ROUND: round_tree_mesh, BARE: bare_tree_mesh, PALM: palm_mesh, EGG: egg_mesh,
          HEART: heart_mesh, SNOWMAN: snowman_mesh, GIFT: gift_mesh, BLOCK: block_mesh, PLANT: plant_mesh}
_MESH_CACHE: dict = {}


def mesh(kind) -> np.ndarray:
    if kind not in _MESH_CACHE:
        _MESH_CACHE[kind] = np.array(MESHES[kind](), np.float32)
    return _MESH_CACHE[kind]


# ───────────────────────────── fireworks ─────────────────────────────

def fireworks(a, t: float) -> list:
    """The bursts alive at time t: [(centre, age, colour index)], one per strong beat, at most 8."""
    if a is None:
        return []
    from . import performers
    bt = performers._beat_times(a)
    ranks = performers._hit_ranks(a)
    if len(bt) == 0:
        return []
    i1 = int(np.searchsorted(bt, t, side="right"))
    out = []
    i = i1 - 1
    while i >= 0 and len(out) < 8 and t - bt[i] < 2.9:
        if ranks[i] >= 0.45 or i % 4 == 0:
            r = np.random.default_rng(int(i) * 7919 + 17)
            c = (float(r.uniform(-15, 15)), float(r.uniform(12, 19)), float(r.uniform(-24, -8)))
            out.append((c, float(t - bt[i]), int(r.integers(0, 4))))
        i -= 1
    return out


# ───────────────────────────── the world ─────────────────────────────

class ThemeWorld:
    """GPU resources for one theme (built the first time that theme is shown)."""

    def __init__(self, ctx, key: str, base: dict, plane_vbo, plane_ibo):
        self.ctx, self.key = ctx, key
        cfg = self.cfg = THEMES[key]
        head = HEAD.replace("%NOISE%", base["NOISE"])
        fs_head = FS_HEAD.replace("%LIGHT%", base["NIGHT_LIGHT"])
        self.ground = ctx.program(vertex_shader=GROUND_VS.replace("%HEAD%", head), fragment_shader=fs_head + GROUND_FS)
        self.ground_vao = ctx.vertex_array(self.ground, [(plane_vbo, "2f", "in_xz")], plane_ibo, index_element_size=4)
        self.prop = ctx.program(vertex_shader=PROP_VS.replace("%HEAD%", head), fragment_shader=fs_head + PROP_FS)
        rng = np.random.default_rng(sum(map(ord, key)) * 31)
        self.props = []
        water = cfg.get("water", 0.0)
        for kind, n, place, (s0, s1), weights in cfg["props"]:
            if place[0] == "far":
                x = rng.choice([-1, 1], n) * rng.uniform(place[1], place[2], n)
            elif place[0] == "left":       # inland, left of the path, plus a row along the shore
                x = -(place[1] + rng.exponential(place[2], n))
                x = np.where(rng.random(n) < 0.35, rng.uniform(water - 2.0, water - 1.2, n), x)
            else:
                x = rng.choice([-1, 1], n) * (place[1] + rng.exponential(place[2], n))
            x = np.clip(x, -44, 44)
            if water:
                x = np.minimum(x, water - 1.2)
            w = np.array(weights, float)
            inst = np.stack([x, rng.uniform(0, 110, n), rng.uniform(s0, s1, n), rng.uniform(0.03, 0.7, n)],
                            1).astype(np.float32)
            var = np.stack([rng.choice(4, n, p=w / w.sum()).astype(np.float32), rng.uniform(0, 6.28, n)],
                           1).astype(np.float32)
            vao = ctx.vertex_array(self.prop, [
                (ctx.buffer(mesh(kind).tobytes()), "3f 3f 1f", "in_pos", "in_norm", "in_part"),
                (ctx.buffer(inst.tobytes()), "4f/i", "in_inst"), (ctx.buffer(var.tobytes()), "2f/i", "in_var")])
            self.props.append((kind, vao, n))
        self.parts = None
        mode = cfg.get("particles")
        if mode is not None:
            self.part_prog = ctx.program(vertex_shader=PART_VS.replace("%HEAD%", head), fragment_shader=SPRITE_FS)
            n = {SNOW: 1500, PETALS: 500, LEAVES: 420, FIREFLIES: 260, HEARTS_UP: 260, SMOKE: 160, CONFETTI: 700}[mode]
            sz = {SNOW: (0.25, 0.6), PETALS: (0.5, 0.9), LEAVES: (0.7, 1.2), FIREFLIES: (0.35, 0.7),
                  HEARTS_UP: (0.7, 1.3), SMOKE: (5.0, 9.0), CONFETTI: (0.6, 1.1)}[mode]
            wv = np.stack([rng.uniform(-34, 34, n), rng.uniform(0, 110, n), rng.uniform(0, 1, n), rng.uniform(*sz, n)],
                          1).astype(np.float32)
            self.parts = ctx.vertex_array(self.part_prog, [(ctx.buffer(wv.tobytes()), "4f", "in_w")])
            self.mode = mode
        self.fire = None
        if cfg.get("fireworks"):
            self.fire_prog = ctx.program(vertex_shader=FIRE_VS, fragment_shader=base["GLOW_FS"])
            per = 380
            d = rng.normal(0, 1, (8 * per, 3))
            d /= np.linalg.norm(d, axis=1, keepdims=True)
            slot = np.repeat(np.arange(8), per) + rng.uniform(0, 0.99, 8 * per)
            data = np.hstack([d, slot[:, None]]).astype(np.float32)
            self.fire = ctx.vertex_array(self.fire_prog, [(ctx.buffer(data.tobytes()), "4f", "in_d")])

    def render(self, setter, common: dict, props: bool, particles: bool, fbo, px: float, col: dict, a, t: float,
               speed: float):
        ctx = self.ctx
        cfg = self.cfg
        shared = dict(common, u_amp=cfg["amp"], u_path=cfg["path"], u_water=cfg.get("water", 0.0),
                      u_snow=cfg.get("snow_on", 0.0), u_dots=cfg.get("dots", 0.0))
        setter(self.ground, **shared, u_surface=cfg["ground"])
        self.ground_vao.render(moderngl.TRIANGLES)
        if props:
            setter(self.prop, **shared, u_lights=cfg.get("lights", 0.0), u_blossom=cfg.get("blossom", 0.0),
                   u_silhouette=cfg.get("silhouette", 0.0))
            for kind, vao, n in self.props:
                self.prop["u_kind"].value = kind
                vao.render(moderngl.TRIANGLES, instances=n)
        if particles and (self.parts is not None or self.fire is not None):
            ctx.enable(moderngl.BLEND | moderngl.PROGRAM_POINT_SIZE)
            ctx.blend_func = moderngl.ONE, moderngl.ONE
            fbo.depth_mask = False
            if self.parts is not None:
                m = self.mode
                p1, p2, p3 = {SNOW: ("line", "line", "high"), PETALS: ("mid", "highlight", "sun"),
                              LEAVES: ("mid", "sun", "highlight"), FIREFLIES: ("sun", "highlight", "line"),
                              HEARTS_UP: ("mid", "highlight", "sun"), SMOKE: ("line", "line", "mid"),
                              CONFETTI: ("sun", "highlight", "line")}[m]
                setter(self.part_prog, **shared, u_px=px, u_mode=m, u_shape=SHAPE[m], u_speed=max(speed, 0.15),
                       c_p1=col[p1], c_p2=col[p2], c_p3=col[p3])
                self.parts.render(moderngl.POINTS)
            if self.fire is not None:
                bursts = fireworks(a, t)
                fw = np.full((8, 4), -1.0, np.float32)
                fc = np.zeros((8, 3), np.float32)
                cols = (col["sun"], col["highlight"], col["mid"], col["line"])
                for k, (c, age, ci) in enumerate(bursts):
                    fw[k] = (c[0], c[1], c[2], age)
                    fc[k] = cols[ci]
                setter(self.fire_prog, u_vp=common["u_vp"], u_px=px, u_point=1)
                self.fire_prog["u_fw"].write(fw.tobytes())
                self.fire_prog["u_fwc"].write(fc.tobytes())
                self.fire.render(moderngl.POINTS)
            fbo.depth_mask = True
            ctx.disable(moderngl.BLEND)

    @staticmethod
    def flash(a, t: float) -> float:
        """How much the fireworks light the scene right now (0..1)."""
        return min(1.0, sum(math.exp(-age * 3.0) for _c, age, _i in fireworks(a, t)))
