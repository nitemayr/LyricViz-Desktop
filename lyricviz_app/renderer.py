"""Offscreen OpenGL scene (moderngl) + QPainter lyric overlay.

One FrameRenderer is used for the live preview and another (in the export
thread) for the final video, so preview and export look identical.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import moderngl
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QLinearGradient,
                           QPainter, QPainterPath, QPen)

from . import crowd as crowd_lib
from . import performers as performers_lib
from . import worlds
from . import themes
from . import speakers as speakers_lib
from . import speakers3d as stacks3d_lib
from . import storm as storm_lib
from . import tunnel as tunnel_lib
from . import scribbles as scribble_lib
from . import cover as cover_lib
from . import spectrum as spectrum_lib
from . import stickers as sticker_lib
from .core import Analysis, PALETTES, Settings, artist_line, fx_active, mode_at

HERE = Path(__file__).resolve().parent
HIST = 180

# ───────────────────────────── GLSL ─────────────────────────────

NOISE = """
float hash(vec2 p){ p = fract(p*vec2(123.34,456.21)); p += dot(p,p+45.32); return fract(p.x*p.y); }
float vnoise(vec2 p){ vec2 i=floor(p), f=fract(p); vec2 u=f*f*(3.0-2.0*f);
  return mix(mix(hash(i),hash(i+vec2(1,0)),u.x), mix(hash(i+vec2(0,1)),hash(i+vec2(1,1)),u.x), u.y); }
float fbm(vec2 p){ float a=0.5, s=0.0; mat2 r=mat2(vec2(0.8,-0.6),vec2(0.6,0.8));
  for(int i=0;i<5;i++){ s+=a*vnoise(p); p=r*p*2.03+17.1; a*=0.5; } return s; }
"""

PLANE_COMMON = """
uniform sampler2D u_hist;      // x = band, y = time (0 oldest .. 1 newest)
uniform float u_mode, u_bass, u_lowmid, u_mid, u_high, u_level, u_beat, u_travel, u_time;
uniform float u_wf_height, u_tr_height;
const float STAGE = 15.0, WF_FRONT = 44.0, WF_SPAN = 70.0;
""" + NOISE + """
float spec(float band, float age){ return texture(u_hist, vec2(clamp(band,0.0,1.0), 1.0-clamp(age,0.0,1.0))).r; }
float waterfall_h(vec2 p){
  float age = (WF_FRONT - p.y) / WF_SPAN;
  float ax = abs(p.x) / STAGE;
  float s = spec(pow(clamp(ax,0.0,1.0),0.85), age) * (1.0 - smoothstep(0.8,1.0,age));
  float inside = 1.0 - smoothstep(0.92,1.25,ax);
  float fl = vnoise(vec2(p.x*0.25, p.y*0.25 - u_time*0.6)) * 0.35 * (0.4 + u_level);
  return s*u_wf_height*inside + fl*(1.0 - inside*0.7);
}
float terrain_h(vec2 p){
  vec2 w = vec2(p.x, p.y - u_travel);
  vec2 q = w*0.065;
  float n = fbm(q);
  float rid = 1.0 - abs(fbm(q*1.8+3.7)*2.0-1.0);
  float h = (n-0.3)*(1.4+u_bass*3.2) + rid*rid*(0.7+u_lowmid*1.8);
  float r = length(p - vec2(0.0, WF_FRONT-22.0));
  h += spec(0.1, r/34.0)*1.6*(1.0 - smoothstep(18.0,34.0,r));
  h += (vnoise(w*0.9 + u_time*2.5)-0.5)*u_high*0.9;
  h *= mix(0.3, 1.0, smoothstep(1.5,10.0,abs(p.x)));
  return max(h,-0.3)*u_tr_height*0.5;
}
float height_at(vec2 p){
  float a = u_mode < 0.999 ? waterfall_h(p) : 0.0;
  float b = u_mode > 0.001 ? terrain_h(p) : 0.0;
  return mix(a, b, u_mode);
}
"""

PLANE_VS = "#version 330\n" + PLANE_COMMON + """
uniform mat4 u_vp; uniform float u_zoff; uniform vec3 u_cam;
in vec2 in_xz;
out float v_h; out vec2 v_xz; out float v_near; out vec3 v_n; out float v_dist;
void main(){
  vec2 p = in_xz;
  float h = height_at(p), e = 0.25;
  float hx = height_at(p+vec2(e,0.0)), hz = height_at(p+vec2(0.0,e));
  v_n = normalize(vec3(h-hx, e, h-hz));
  v_xz = p;
  v_near = 1.0 - clamp((WF_FRONT - p.y)/WF_SPAN, 0.0, 1.0);
  v_h = clamp(h / mix(u_wf_height, u_tr_height*2.0, u_mode), 0.0, 1.0);
  vec3 wp = vec3(p.x, h, p.y + u_zoff);
  v_dist = length(wp - u_cam);
  gl_Position = u_vp * vec4(wp, 1.0);
}
"""

PLANE_FS = """#version 330
uniform float u_mode, u_beat, u_travel;
uniform vec3 c_low, c_mid, c_high, c_line, c_fog, c_sun, c_amb;
uniform vec3 u_sun_dir;
const float WF_SPAN = 70.0, ROWS = 70.0, CELL = 1.6, LW = 1.1, EMIT = 2.2, FOG = 0.022;
in float v_h; in vec2 v_xz; in float v_near; in vec3 v_n; in float v_dist;
out vec4 frag;
float grid_line(float c, float w){ float fw=max(fwidth(c),1e-4); float d=abs(fract(c-0.5)-0.5)/fw;
  return 1.0 - clamp(d - w*0.5 + 0.5, 0.0, 1.0); }
void main(){
  float t = v_h;
  vec3 hcol = mix(c_low, c_mid, smoothstep(0.0,0.45,t));
  hcol = mix(hcol, c_high, smoothstep(0.45,1.0,t));
  float wf = grid_line(v_xz.y*ROWS/WF_SPAN, LW*1.4);
  wf = max(wf, grid_line(v_xz.x/2.0, LW*0.6)*0.25);
  vec2 g = vec2(v_xz.x, v_xz.y - u_travel)/CELL;
  float tg = max(grid_line(g.x,LW), grid_line(g.y,LW));
  float lines = mix(wf, tg, u_mode);
  float dist_fade = mix(0.35, 1.0, smoothstep(0.0,0.6,v_near));
  float energy = 0.55 + t*2.4 + u_beat*0.9;
  vec3 albedo = mix(c_low*0.35, hcol*0.25, t);
  vec3 n = normalize(gl_FrontFacing ? v_n : -v_n);
  float diff = max(dot(n, normalize(u_sun_dir)), 0.0);
  vec3 col = albedo*(c_amb*0.6 + c_sun*diff*0.8)
           + c_line*lines*energy*EMIT*dist_fade + hcol*(t*t)*(0.6 + u_beat*0.6);
  float f = 1.0 - exp(-FOG*v_dist);
  frag = vec4(mix(col, c_fog, f), 1.0);
}
"""

FS_VS = """#version 330
in vec2 in_pos; out vec2 v_uv;
void main(){ v_uv = in_pos*0.5+0.5; gl_Position = vec4(in_pos, 0.0, 1.0); }
"""

SKY_FS = """#version 330
uniform mat4 u_inv_vp; uniform vec3 u_cam;
uniform vec3 c_top, c_horizon, c_sun;
uniform float u_pulse, u_beat, u_time;
in vec2 v_uv; out vec4 frag;
float hash3(vec3 p){ p=fract(p*0.3183099+0.1); p*=17.0; return fract(p.x*p.y*p.z*(p.x+p.y+p.z)); }
void main(){
  vec4 w = u_inv_vp * vec4(v_uv*2.0-1.0, 1.0, 1.0);
  vec3 d = normalize(w.xyz/w.w - u_cam);
  float y = d.y;
  vec3 col = mix(c_horizon, c_top, smoothstep(-0.02,0.55,y));
  col = mix(col, c_horizon*0.6, smoothstep(0.0,-0.3,y));
  float s = hash3(floor(d*260.0));
  col += vec3(step(0.9965,s)*smoothstep(0.12,0.45,y)*(0.6+0.4*sin(u_time*3.0+s*80.0)));
  vec3 sd = normalize(vec3(0.0,0.07,-1.0));
  float ang = acos(clamp(dot(d,sd),-1.0,1.0));
  float r = 0.21*(1.0 + u_pulse*0.07 + u_beat*0.03);
  float disc = 1.0 - smoothstep(r-0.004, r+0.002, ang);
  float rel = (y - sd.y)/r;
  float cut = step(clamp((0.25-rel)*0.55,0.0,0.7), fract(rel*6.0 + u_time*0.25));
  vec3 sun = mix(c_sun*0.9, mix(c_sun, vec3(1.0,0.8,0.45),0.5)*1.25, smoothstep(-1.0,1.0,rel));
  col = mix(col, sun, disc*cut);
  col += c_sun*exp(-max(ang-r,0.0)*7.0)*(0.18+u_pulse*0.22)*step(-0.02,y);
  frag = vec4(col, 1.0);
}
"""

BRIGHT_FS = """#version 330
uniform sampler2D u_src; uniform float u_thresh; in vec2 v_uv; out vec4 frag;
void main(){ vec3 c = texture(u_src, v_uv).rgb; float b = max(max(c.r,c.g),c.b);
  float k = max(b - u_thresh, 0.0); k = k*k/(k + 0.5 + 1e-4) + max(b - u_thresh - 0.5, 0.0)*0.0;
  frag = vec4(c * (k / max(b,1e-4)), 1.0); }
"""

DOWN_FS = """#version 330
uniform sampler2D u_src; uniform vec2 u_texel; in vec2 v_uv; out vec4 frag;
void main(){ vec2 o = u_texel;
  vec3 c = texture(u_src,v_uv).rgb*4.0 + texture(u_src,v_uv+vec2(-o.x,-o.y)).rgb + texture(u_src,v_uv+vec2(o.x,-o.y)).rgb
         + texture(u_src,v_uv+vec2(-o.x,o.y)).rgb + texture(u_src,v_uv+vec2(o.x,o.y)).rgb;
  frag = vec4(c/8.0, 1.0); }
"""

UP_FS = """#version 330
uniform sampler2D u_src; uniform sampler2D u_add; uniform vec2 u_texel; in vec2 v_uv; out vec4 frag;
void main(){ vec2 o = u_texel;
  vec3 c = texture(u_src,v_uv+vec2(-2.0*o.x,0)).rgb + texture(u_src,v_uv+vec2(2.0*o.x,0)).rgb
         + texture(u_src,v_uv+vec2(0,-2.0*o.y)).rgb + texture(u_src,v_uv+vec2(0,2.0*o.y)).rgb
         + (texture(u_src,v_uv+vec2(-o.x,-o.y)).rgb + texture(u_src,v_uv+vec2(o.x,-o.y)).rgb
          + texture(u_src,v_uv+vec2(-o.x,o.y)).rgb + texture(u_src,v_uv+vec2(o.x,o.y)).rgb)*2.0;
  frag = vec4(c/12.0 + texture(u_add, v_uv).rgb, 1.0); }
"""

COMPOSITE_FS = """#version 330
uniform sampler2D u_hdr; uniform sampler2D u_bloom; uniform float u_bloom_k;
in vec2 v_uv; out vec4 frag;
vec3 aces(vec3 x){ const float a=2.51,b=0.03,c=2.43,d=0.59,e=0.14; return clamp((x*(a*x+b))/(x*(c*x+d)+e),0.0,1.0); }
void main(){
  vec2 uv = vec2(v_uv.x, 1.0 - v_uv.y);   // flip so glReadPixels comes out top-down
  vec3 c = texture(u_hdr, uv).rgb + texture(u_bloom, uv).rgb * u_bloom_k;
  c = aces(c * 0.9);
  c = pow(c, vec3(1.0/2.2));
  frag = vec4(c, 1.0);
}
"""


# ───────────────────────────── starfield ─────────────────────────────

SPACE_FS = """#version 330
uniform mat4 u_inv_vp; uniform vec3 u_cam;
uniform vec3 c_top, c_horizon, c_sun, c_mid, c_high;
uniform float u_pulse, u_beat, u_time, u_react;
in vec2 v_uv; out vec4 frag;
""" + NOISE + """
float hash3(vec3 p){ p=fract(p*0.3183099+0.1); p*=17.0; return fract(p.x*p.y*p.z*(p.x+p.y+p.z)); }
void main(){
  vec4 w = u_inv_vp * vec4(v_uv*2.0-1.0, 1.0, 1.0);
  vec3 d = normalize(w.xyz/w.w - u_cam);
  float c = max(dot(d, vec3(0.0,0.0,-1.0)), 0.0);
  vec3 col = mix(c_top, c_horizon, pow(c, 3.0));
  vec2 q = vec2(atan(d.x, -d.z), asin(clamp(d.y,-1.0,1.0))) * 2.0;
  float n = fbm(q*1.3 + vec2(u_time*0.012, 0.0));
  float n2 = fbm(q*2.7 - 5.0 + u_time*0.015);
  vec3 neb = mix(c_mid, c_high, smoothstep(0.3, 0.7, n2)) * pow(smoothstep(0.35, 0.95, n), 2.0);
  col += neb * (0.42 + u_pulse*0.6*u_react);
  float s = hash3(floor(d*420.0));
  col += vec3(step(0.997, s) * (0.5 + 0.5*sin(u_time*2.0 + s*90.0)) * 0.8);
  col += c_sun * (pow(c, 60.0)*(0.5 + u_beat*0.9*u_react) + pow(c, 8.0)*0.035*(1.0 + u_pulse*u_react));
  frag = vec4(col, 1.0);
}
"""

STAR_VS = """#version 330
in vec4 in_s;      // x, y, z0, band
in float in_end;   // 0 head, 1 tail
uniform mat4 u_vp; uniform sampler2D u_hist;
uniform float u_travel, u_streak, u_px, u_beat, u_react;
uniform vec3 c_a, c_b;
out float v_a; out vec3 v_col;
const float D = 160.0;
void main(){
  float z = -D + mod(in_s.z + u_travel, D) - in_end*u_streak;
  vec4 c = u_vp * vec4(in_s.x, in_s.y, z, 1.0);
  gl_Position = c;
  float s = texture(u_hist, vec2(in_s.w, 0.997)).r;
  float fade = smoothstep(-D, -D + 45.0, z) * (1.0 - smoothstep(-2.0, 1.5, z));
  v_a = fade * (0.35 + s*2.4*u_react + u_beat*0.5*u_react) * (1.0 - in_end*0.9);
  v_col = mix(c_a, c_b, smoothstep(0.2, 0.9, in_s.w));
  gl_PointSize = u_px * (1.2 + s*3.5*u_react) * 70.0 / max(c.w, 1.0);
}
"""

GLOW_FS = """#version 330
uniform int u_point;
in float v_a; in vec3 v_col; out vec4 frag;
void main(){
  float a = v_a;
  if (u_point == 1) { float r = length(gl_PointCoord - 0.5) * 2.0; a *= exp(-r*r*3.0); }
  frag = vec4(v_col * a * 2.2, 1.0);
}
"""

# ───────────────────────────── graveyard ─────────────────────────────

GRAVE_COMMON = """
uniform sampler2D u_hist;
uniform float u_scroll, u_react, u_bass, u_time;
const float WF_FRONT = 44.0, WF_SPAN = 70.0;
""" + NOISE + """
float spec(float band, float age){ return texture(u_hist, vec2(clamp(band,0.0,1.0), 1.0-clamp(age,0.0,1.0))).r; }
float grave_h(vec2 p){
  vec2 w = vec2(p.x, p.y - u_scroll);
  float h = fbm(w*0.03)*7.0 - 3.0 + fbm(w*0.11 + 7.0)*0.9;
  h = mix(h*0.2, h, smoothstep(2.5, 9.0, abs(p.x)));            // the path
  float age = (WF_FRONT - p.y) / WF_SPAN;
  float roll = spec(0.06, age) * (1.0 - smoothstep(0.75, 1.0, age));   // bass history rolls away
  h += u_react * (roll*1.1 + u_bass*0.25*vnoise(w*0.25));
  return h;
}
"""

GROUND_VS = "#version 330\n" + GRAVE_COMMON + """
uniform mat4 u_vp; uniform float u_zoff; uniform vec3 u_cam;
in vec2 in_xz;
out vec2 v_xz; out vec3 v_n; out vec3 v_wp;
void main(){
  vec2 p = in_xz;
  float h = grave_h(p), e = 0.3;
  v_n = normalize(vec3(h - grave_h(p+vec2(e,0.0)), e, h - grave_h(p+vec2(0.0,e))));
  v_xz = vec2(p.x, p.y - u_scroll);
  v_wp = vec3(p.x, h, p.y + u_zoff);
  gl_Position = u_vp * vec4(v_wp, 1.0);
}
"""

NIGHT_LIGHT = """
uniform vec3 c_low, c_mid, c_high, c_line, c_fog, c_sun, c_amb, u_cam;
uniform vec3 u_moon_dir; uniform float u_level, u_t;
uniform float u_mist = 1.0;
uniform float u_fog = 0.021;
uniform float u_light = 1.0;
float h2(vec2 p){ p = fract(p*vec2(123.34,456.21)); p += dot(p,p+45.32); return fract(p.x*p.y); }
float n2(vec2 p){ vec2 i=floor(p), f=fract(p); vec2 u=f*f*(3.0-2.0*f);
  return mix(mix(h2(i),h2(i+vec2(1,0)),u.x), mix(h2(i+vec2(0,1)),h2(i+vec2(1,1)),u.x), u.y); }
vec3 night(vec3 base, vec3 n, vec3 wp, vec2 xz){
  float diff = max(dot(n, normalize(u_moon_dir)), 0.0);
  float fill = max(dot(n, normalize(vec3(-0.35, 0.7, 1.0))), 0.0);
  float rim = pow(1.0 - max(dot(n, normalize(u_cam - wp)), 0.0), 3.0);
  vec3 col = base * (c_amb*0.9 + c_sun*u_light*(diff*1.3 + fill*0.45 + 0.12)) + c_sun*u_light*rim*diff*0.25;
  float mist = exp(-max(wp.y + 0.6, 0.0)*0.85) * (0.4 + u_level*0.25) * (0.55 + 0.45*n2(xz*0.07 + vec2(u_t*0.08, 0.0)));
  col = mix(col, c_line*0.55, clamp(mist, 0.0, 1.0)*0.75*u_mist);
  float f = 1.0 - exp(-u_fog*length(wp - u_cam));
  return mix(col, c_fog, f);
}
"""

GROUND_FS = """#version 330
""" + NIGHT_LIGHT + """
in vec2 v_xz; in vec3 v_n; in vec3 v_wp; out vec4 frag;
void main(){
  float v = n2(v_xz*0.6)*0.6 + n2(v_xz*3.0)*0.4;
  vec3 grass = mix(c_low, c_high, v) * 1.6;
  float road = 1.0 - smoothstep(1.6, 3.0, abs(v_xz.x + (n2(vec2(v_xz.y*0.2, 1.0))-0.5)*0.8));
  vec3 dirt = mix(c_low, c_mid, 0.18) * (0.75 + 0.25*n2(v_xz*4.0));
  frag = vec4(night(mix(grass, dirt, road), normalize(v_n), v_wp, v_xz), 1.0);
}
"""

STONE_VS = "#version 330\n" + GRAVE_COMMON + """
uniform mat4 u_vp; uniform float u_zoff; uniform vec3 u_part_off, u_part_scale;
in vec3 in_pos; in vec3 in_norm;
in vec4 in_inst;   // x, z0, rot, scale
in vec2 in_lean;
out vec3 v_n; out vec3 v_wp; out vec2 v_xz; out vec3 v_lp;
mat3 rot_y(float a){ float c=cos(a), s=sin(a); return mat3(vec3(c,0,-s), vec3(0,1,0), vec3(s,0,c)); }
mat3 rot_x(float a){ float c=cos(a), s=sin(a); return mat3(vec3(1,0,0), vec3(0,c,s), vec3(0,-s,c)); }
mat3 rot_z(float a){ float c=cos(a), s=sin(a); return mat3(vec3(c,s,0), vec3(-s,c,0), vec3(0,0,1)); }
void main(){
  float z = -55.0 + mod(in_inst.y + u_scroll, 110.0);
  vec2 p = vec2(in_inst.x, z);
  float base = grave_h(p) - 0.12*in_inst.w;
  mat3 R = rot_y(in_inst.z) * rot_x(in_lean.x) * rot_z(in_lean.y);
  vec3 lp = in_pos*u_part_scale + u_part_off;
  v_lp = lp;
  v_wp = R*(lp*in_inst.w) + vec3(p.x, base, z + u_zoff);
  v_n = R*in_norm;
  v_xz = vec2(p.x, in_inst.y);
  gl_Position = u_vp * vec4(v_wp, 1.0);
}
"""

STONE_FS = """#version 330
""" + NIGHT_LIGHT + """
in vec3 v_n; in vec3 v_wp; in vec2 v_xz; in vec3 v_lp; out vec4 frag;
void main(){
  float grain = n2(v_lp.xy*9.0 + v_xz*3.1)*0.5 + n2(v_lp.zy*23.0)*0.5;
  vec3 stone = c_mid * (0.55 + 0.45*grain);
  stone = mix(stone, c_high*1.4, smoothstep(0.35, 0.0, v_lp.y) * 0.6);   // moss at the base
  frag = vec4(night(stone, normalize(v_n), v_wp, v_xz), 1.0);
}
"""

WISP_VS = "#version 330\n" + GRAVE_COMMON + """
uniform mat4 u_vp; uniform float u_zoff, u_px, u_high, u_beat; uniform vec3 c_col;
in vec4 in_w;   // x, z0, phase, size
out float v_a; out vec3 v_col;
void main(){
  float z = -55.0 + mod(in_w.y + u_scroll, 110.0);
  vec2 p = vec2(in_w.x + sin(u_time*0.3 + in_w.z)*1.5, z);
  float y = grave_h(p) + 1.1 + sin(u_time*0.8 + in_w.z*3.0)*0.6;
  vec4 c = u_vp * vec4(p.x, y, z + u_zoff, 1.0);
  gl_Position = c;
  float flick = 0.6 + 0.4*sin(u_time*5.0 + in_w.z*11.0);
  v_a = (0.25 + u_high*1.5*u_react + u_beat*0.5*u_react) * flick
        * smoothstep(-55.0, -35.0, z) * (1.0 - smoothstep(25.0, 40.0, z));
  v_col = c_col;
  gl_PointSize = in_w.w * u_px * (1.0 + u_beat*0.5*u_react) * 40.0 / max(c.w, 1.0);
}
"""

NIGHT_FS = """#version 330
uniform mat4 u_inv_vp; uniform vec3 u_cam;
uniform vec3 c_top, c_horizon, c_sun, c_mid, c_high;
uniform float u_pulse, u_beat, u_time, u_react;
uniform float u_stars, u_moon_r, u_crater, u_aurora;
uniform vec3 u_md;
in vec2 v_uv; out vec4 frag;
""" + NOISE + """
float hash3(vec3 p){ p=fract(p*0.3183099+0.1); p*=17.0; return fract(p.x*p.y*p.z*(p.x+p.y+p.z)); }
void main(){
  vec4 w = u_inv_vp * vec4(v_uv*2.0-1.0, 1.0, 1.0);
  vec3 d = normalize(w.xyz/w.w - u_cam);
  float y = d.y;
  vec3 col = mix(c_horizon, c_top, smoothstep(-0.02, 0.6, y));
  col = mix(col, c_horizon*0.5, smoothstep(0.0, -0.3, y));
  float s = hash3(floor(d*300.0));
  col += u_stars * vec3(step(0.997, s) * smoothstep(0.08, 0.4, y) * 0.55 * (0.6 + 0.4*sin(u_time*2.0 + s*70.0)));
  if (u_aurora > 0.0) {
    float band = fbm(vec2(d.x*2.2 + u_time*0.02, y*3.0));
    float curtain = smoothstep(0.1, 0.35, y) * (1.0 - smoothstep(0.45, 0.8, y));
    float ripple = 0.5 + 0.5*sin(d.x*9.0 + band*6.0 + u_time*0.4);
    vec3 ac = mix(c_mid, c_high, ripple);
    col += ac * pow(band, 2.2) * curtain * ripple * (0.35 + u_pulse*0.6) * u_aurora;
  }
  vec3 md = normalize(u_md);
  float ang = acos(clamp(dot(d, md), -1.0, 1.0));
  float r = u_moon_r * (1.0 + u_pulse*0.04*u_react);
  vec3 side = normalize(cross(md, vec3(0,1,0)));
  vec2 mq = vec2(dot(d, side), dot(d, cross(side, md))) / r;
  float crater = fbm(mq*2.2 + 3.0);
  float disc = 1.0 - smoothstep(r - 0.002, r + 0.0015, ang);
  col = mix(col, c_sun * mix(1.05, 0.72 + 0.35*crater, u_crater), disc);
  col += c_sun * (exp(-max(ang - r, 0.0)*14.0)*0.3 + exp(-ang*3.0)*0.06) * (1.0 + u_beat*0.25*u_react);
  // drifting clouds, lit near the moon
  float yy = max(y + 0.12, 0.02);
  vec2 cq = vec2(d.x/yy, 1.0/yy) * 0.9 + vec2(u_time*0.03, 0.0);
  float cl = smoothstep(0.48, 0.82, fbm(cq)) * smoothstep(0.0, 0.18, y) * (1.0 - disc*0.6);
  vec3 cloud = c_horizon*1.3 + c_sun*0.35*exp(-ang*2.5);
  col = mix(col, cloud, cl*0.75);
  frag = vec4(col, 1.0);
}
"""


def cube_mesh() -> np.ndarray:
    """Unit cube centred on x/z, base at y=0: 36 vertices of (pos, normal)."""
    faces = [((1, 0, 0), (0, 1, 0), (0, 0, 1)), ((-1, 0, 0), (0, 1, 0), (0, 0, -1)),
             ((0, 1, 0), (0, 0, 1), (1, 0, 0)), ((0, -1, 0), (0, 0, -1), (1, 0, 0)),
             ((0, 0, 1), (1, 0, 0), (0, 1, 0)), ((0, 0, -1), (-1, 0, 0), (0, 1, 0))]
    out = []
    for n, u, v in faces:
        n, u, v = (np.array(x, np.float32) for x in (n, u, v))
        c = [n * 0.5 + u * a * 0.5 + v * b * 0.5 for a, b in ((-1, -1), (1, -1), (1, 1), (-1, -1), (1, 1), (-1, 1))]
        for p in c:
            out.append([p[0], p[1] + 0.5, p[2], *n])
    return np.array(out, np.float32)


# kind -> list of (offset, scale) parts (unit cube, base at 0)
STONE_KINDS = {
    "slab":    [((0, 0, 0), (0.9, 1.25, 0.2)), ((0, 1.2, 0), (0.7, 0.12, 0.2))],
    "cross":   [((0, 0, 0), (0.2, 1.7, 0.2)), ((0, 1.1, 0), (0.95, 0.2, 0.2))],
    "obelisk": [((0, 0, 0), (0.55, 0.35, 0.55)), ((0, 0.35, 0), (0.32, 1.9, 0.32)), ((0, 2.25, 0), (0.18, 0.25, 0.18))],
}


# ───────────────────────────── output filters ─────────────────────────────

POST_FS = """#version 330
uniform sampler2D u_img; uniform vec2 u_res; uniform float u_time, u_beat;
uniform float u_grain, u_vignette, u_glow, u_aberr, u_vhs, u_flash, u_grade_amt;
uniform int u_grade;
in vec2 v_uv; out vec4 frag;
float hash(vec2 p){ p = fract(p*vec2(443.897, 441.423)); p += dot(p, p.yx + 19.19); return fract((p.x + p.y)*p.x); }
void main(){
  vec2 uv = v_uv;                       // texture row 0 = image top, and read-back row 0 = v 0: no flip needed
  vec2 px = 1.0 / u_res;
  if (u_vhs > 0.0) {                    // tracking jitter + a slow rolling band
    float line = floor(uv.y * u_res.y / 3.0);
    uv.x += (hash(vec2(line, floor(u_time*24.0))) - 0.5) * 0.004 * u_vhs;
    float band = 1.0 - smoothstep(0.0, 0.025, abs(fract(uv.y*0.5 - u_time*0.07) - 0.5));
    uv.x += band * 0.012 * u_vhs * (hash(vec2(floor(u_time*30.0), line)) - 0.5);
  }
  vec2 off = (uv - 0.5) * u_aberr * 0.012 * (1.0 + u_beat*1.5) + vec2(px.x*2.5*u_vhs, 0.0);
  vec3 col;
  col.r = texture(u_img, uv + off).r;
  col.g = texture(u_img, uv).g;
  col.b = texture(u_img, uv - off).b;
  if (u_glow > 0.0) {
    vec3 g = textureLod(u_img, uv, 3.0).rgb*0.5 + textureLod(u_img, uv, 5.0).rgb*0.5;
    g = max(g - 0.35, 0.0) / 0.65;               // only the highlights bloom
    col = 1.0 - (1.0 - col) * (1.0 - g*u_glow*0.85);
  }
  if (u_vhs > 0.0) {
    col *= 1.0 - u_vhs*0.16*(0.5 + 0.5*sin(uv.y*u_res.y*3.14159));
    col = mix(col, col*vec3(1.05, 0.97, 1.08), u_vhs*0.5);
  }
  if (u_grade > 0) {
    vec3 g = col; float l = dot(col, vec3(0.299, 0.587, 0.114));
    if (u_grade == 1) g = col*vec3(1.08, 1.0, 0.86);
    else if (u_grade == 2) g = col*vec3(0.88, 0.98, 1.1);
    else if (u_grade == 3) g = vec3(l);
    else if (u_grade == 4) g = vec3(l)*vec3(1.07, 0.9, 0.7);
    else if (u_grade == 5) g = mix(vec3(l), col, 0.75)*0.84 + vec3(0.07, 0.065, 0.06);
    else if (u_grade == 6) g = clamp(mix(vec3(l), (col - 0.5)*1.2 + 0.5, 1.3), 0.0, 1.0);
    col = mix(col, g, u_grade_amt);
  }
  col += u_beat * u_flash * 0.22;
  float d = length(uv - 0.5) * 1.414;
  col *= 1.0 - u_vignette * smoothstep(0.35, 1.0, d) * 0.85;
  float n = hash(uv*u_res + fract(u_time*7.31)*137.0) - 0.5;
  float l2 = dot(col, vec3(0.333));
  col += n * u_grain * 0.2 * (0.35 + 0.65*(1.0 - abs(l2 - 0.5)*2.0));
  frag = vec4(clamp(col, 0.0, 1.0), 1.0);
}
"""
GRADE_ID = {"none": 0, "warm": 1, "cool": 2, "bw": 3, "sepia": 4, "faded": 5, "punchy": 6}

# ───────────────────────────── math ─────────────────────────────

def srgb_lin(hex_color: str) -> tuple:
    c = QColor(hex_color)
    return tuple(((v / 255.0) ** 2.2) for v in (c.red(), c.green(), c.blue()))


def perspective(fov_deg, aspect, near, far):
    f = 1.0 / math.tan(math.radians(fov_deg) / 2)
    m = np.zeros((4, 4), np.float32)
    m[0, 0] = f / aspect
    m[1, 1] = f
    m[2, 2] = (far + near) / (near - far)
    m[2, 3] = 2 * far * near / (near - far)
    m[3, 2] = -1
    return m


def look_at(eye, target, up, roll=0.0):
    eye, target, up = (np.asarray(v, np.float32) for v in (eye, target, up))
    f = target - eye
    f /= np.linalg.norm(f)
    s = np.cross(f, up)
    s /= np.linalg.norm(s)
    u = np.cross(s, f)
    if roll:
        c, sn = math.cos(roll), math.sin(roll)
        s, u = s * c + u * sn, u * c - s * sn
    m = np.eye(4, dtype=np.float32)
    m[0, :3], m[1, :3], m[2, :3] = s, u, -f
    m[0, 3], m[1, 3], m[2, 3] = -s @ eye, -u @ eye, f @ eye
    return m


def make_context() -> moderngl.Context:
    errors = []
    order = [{"backend": "egl"}, {}] if sys.platform.startswith("linux") else [{}]
    for kw in order:
        try:
            return moderngl.create_context(standalone=True, require=330, **kw)
        except Exception as e:  # pragma: no cover
            errors.append(str(e))
    raise RuntimeError("Could not create an OpenGL 3.3 context: " + " | ".join(errors))


# ───────────────────────────── GL scene ─────────────────────────────

class GLScene:
    def __init__(self, size: int):
        self.ctx = make_context()
        ctx = self.ctx
        self.plane_prog = ctx.program(vertex_shader=PLANE_VS, fragment_shader=PLANE_FS)
        self.sky_prog = ctx.program(vertex_shader=FS_VS, fragment_shader=SKY_FS)
        self.bright_prog = ctx.program(vertex_shader=FS_VS, fragment_shader=BRIGHT_FS)
        self.down_prog = ctx.program(vertex_shader=FS_VS, fragment_shader=DOWN_FS)
        self.up_prog = ctx.program(vertex_shader=FS_VS, fragment_shader=UP_FS)
        self.comp_prog = ctx.program(vertex_shader=FS_VS, fragment_shader=COMPOSITE_FS)
        self.post_prog = ctx.program(vertex_shader=FS_VS, fragment_shader=POST_FS)

        nx, nz = 320, 352
        xs = np.linspace(-50, 50, nx + 1, dtype=np.float32)
        zs = np.linspace(-55, 55, nz + 1, dtype=np.float32)
        gx, gz = np.meshgrid(xs, zs)
        verts = np.stack([gx.ravel(), gz.ravel()], axis=1).astype(np.float32)
        i = np.arange(nz)[:, None] * (nx + 1) + np.arange(nx)[None, :]
        a, b, c, d = i, i + 1, i + nx + 1, i + nx + 2
        idx = np.stack([a, c, b, b, c, d], axis=-1).astype(np.uint32).ravel()
        self.plane_vbo, self.plane_ibo = ctx.buffer(verts.tobytes()), ctx.buffer(idx.tobytes())
        self.plane_vao = ctx.vertex_array(self.plane_prog, [(self.plane_vbo, "2f", "in_xz")],
                                          self.plane_ibo, index_element_size=4)
        tri = np.array([-1, -1, 3, -1, -1, 3], np.float32)
        fs_buf = ctx.buffer(tri.tobytes())
        self.fs_buf = fs_buf
        self.speakers = None
        self.stacks3d = None
        self.fs = {p: ctx.vertex_array(p, [(fs_buf, "2f", "in_pos")])
                   for p in (self.sky_prog, self.bright_prog, self.down_prog, self.up_prog, self.comp_prog)}
        # starfield
        self.space_prog = ctx.program(vertex_shader=FS_VS, fragment_shader=SPACE_FS)
        self.star_prog = ctx.program(vertex_shader=STAR_VS, fragment_shader=GLOW_FS)
        rng = np.random.default_rng(7)
        n = 3200
        r = np.sqrt(rng.uniform(2.0 ** 2, 42.0 ** 2, n))
        th = rng.uniform(0, 2 * np.pi, n)
        stars = np.stack([r * np.cos(th), r * np.sin(th), rng.uniform(0, 160, n), rng.uniform(0, 1, n)], 1)
        heads = np.hstack([stars, np.zeros((n, 1))]).astype(np.float32)
        tails = np.hstack([stars, np.ones((n, 1))]).astype(np.float32)
        lines = np.stack([heads, tails], 1).reshape(-1, 5)
        self.star_lines = ctx.vertex_array(self.star_prog, [(ctx.buffer(lines.tobytes()), "4f 1f", "in_s", "in_end")])
        self.star_points = ctx.vertex_array(self.star_prog, [(ctx.buffer(heads.tobytes()), "4f 1f", "in_s", "in_end")])
        # graveyard
        self.night_prog = ctx.program(vertex_shader=FS_VS, fragment_shader=NIGHT_FS)
        self.ground_prog = ctx.program(vertex_shader=GROUND_VS, fragment_shader=GROUND_FS)
        self.ground_vao = ctx.vertex_array(self.ground_prog, [(self.plane_vbo, "2f", "in_xz")],
                                           self.plane_ibo, index_element_size=4)
        self.stone_prog = ctx.program(vertex_shader=STONE_VS, fragment_shader=STONE_FS)
        cube_buf = ctx.buffer(cube_mesh().tobytes())
        self.stone_vaos, self.stone_counts = {}, {}
        rng = np.random.default_rng(13)
        kinds = rng.choice(list(STONE_KINDS), size=240, p=[0.55, 0.3, 0.15])
        for kind in STONE_KINDS:
            m = int((kinds == kind).sum())
            side = rng.choice([-1, 1], m)
            x = np.clip(side * (3.6 + rng.exponential(8.0, m)), -42, 42)
            inst = np.stack([x, rng.uniform(0, 110, m), rng.uniform(-0.35, 0.35, m) + rng.choice([0, np.pi], m),
                             rng.uniform(0.8, 1.25, m)], 1).astype(np.float32)
            lean = rng.normal(0, 0.07, (m, 2)).astype(np.float32)
            self.stone_vaos[kind] = ctx.vertex_array(self.stone_prog, [
                (cube_buf, "3f 3f", "in_pos", "in_norm"),
                (ctx.buffer(inst.tobytes()), "4f/i", "in_inst"),
                (ctx.buffer(lean.tobytes()), "2f/i", "in_lean")])
            self.stone_counts[kind] = m
        self.wisp_prog = ctx.program(vertex_shader=WISP_VS, fragment_shader=GLOW_FS.replace(
            "in float v_a; in vec3 v_col;", "in float v_a; in vec3 v_col;"))
        w = np.stack([rng.uniform(-28, 28, 70), rng.uniform(0, 110, 70), rng.uniform(0, 6.28, 70),
                      rng.uniform(0.6, 1.4, 70)], 1).astype(np.float32)
        self.wisp_vao = ctx.vertex_array(self.wisp_prog, [(ctx.buffer(w.tobytes()), "4f", "in_w")])

        # Etherwave Storm
        self.storm_sky = ctx.program(vertex_shader=FS_VS, fragment_shader=storm_lib.SKY_FS.replace("{NOISE}", NOISE))
        self.rain_prog = ctx.program(vertex_shader=FS_VS, fragment_shader=storm_lib.RAIN_FS)
        self.tunnel_prog = ctx.program(vertex_shader=FS_VS, fragment_shader=tunnel_lib.TUNNEL_FS)   # Tunnel
        for p in (self.space_prog, self.night_prog, self.post_prog, self.storm_sky, self.rain_prog, self.tunnel_prog):
            self.fs[p] = ctx.vertex_array(p, [(fs_buf, "2f", "in_pos")])
        self.hist = ctx.texture((64, HIST), 1, dtype="f2")
        self.hist.repeat_x = self.hist.repeat_y = False
        self.hist.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.cube_buf = cube_buf
        self.worlds = {}
        self.themes = {}
        self.w = self.h = 0
        self.resize(size)

    @property
    def size(self) -> int:          # the frame's shorter side: the unit everything scales by
        return min(self.w, self.h)

    def resize(self, size):
        """size: an int for a square frame, or (width, height)."""
        w, h = (size, size) if isinstance(size, int) else (int(size[0]), int(size[1]))
        if (w, h) == (self.w, self.h):
            return
        if self.w:
            for obj in [self.ms_fbo, self.hdr_tex, self.hdr_fbo, self.black, self.out_fbo, self.post_tex] + \
                       [x for lv in self.levels for x in lv]:
                try:
                    obj.release()
                except Exception:  # noqa: BLE001
                    pass
        self.w, self.h = w, h
        ctx = self.ctx
        samples = min(4, ctx.max_samples)
        self.ms_fbo = ctx.framebuffer(ctx.renderbuffer((w, h), 4, samples=samples, dtype="f2"),
                                      ctx.depth_renderbuffer((w, h), samples=samples))
        self.hdr_tex = ctx.texture((w, h), 4, dtype="f2")
        self.hdr_fbo = ctx.framebuffer(self.hdr_tex)
        self.levels = []
        sw, sh = w // 2, h // 2
        for _ in range(5):
            t = ctx.texture((max(sw, 2), max(sh, 2)), 4, dtype="f2")
            t.repeat_x = t.repeat_y = False
            u = ctx.texture((max(sw, 2), max(sh, 2)), 4, dtype="f2")
            u.repeat_x = u.repeat_y = False
            self.levels.append((t, ctx.framebuffer(t), u, ctx.framebuffer(u)))
            sw //= 2
            sh //= 2
        self.black = ctx.texture((2, 2), 4, dtype="f2")
        self.out_fbo = ctx.framebuffer(ctx.renderbuffer((w, h), 4))
        self.post_tex = ctx.texture((w, h), 3)
        self.post_tex.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
        self.post_tex.repeat_x = self.post_tex.repeat_y = False

    def _fs(self, prog):
        self.fs[prog].render(moderngl.TRIANGLES)

    def _set(self, prog, **vals):
        for k, v in vals.items():
            if k in prog:
                if isinstance(v, np.ndarray):
                    prog[k].write(np.ascontiguousarray(v, np.float32).tobytes())
                else:
                    prog[k].value = v

    def _camera(self, scene, t, bass, beat, settings, mix):
        cm = settings.camera_motion
        kick = settings.cam_kick
        if scene == "starfield":
            eye = np.array([math.sin(t * 0.11) * 1.2, math.sin(t * 0.17) * 0.8, 2.0], np.float32) * \
                np.array([cm, cm, 1], np.float32)
            target = np.array([0, 0, -20], np.float32)
            roll = (t * 0.04 + math.sin(t * 0.13) * 0.1) * cm
            fov = 62.0 - beat * 2.2 * kick
        elif scene == "graveyard":
            sway = math.sin(t * 0.13) * 1.0 * cm
            bump = kick * (bass * 0.3 + beat * 0.12)
            eye = np.array([sway, 3.1 + math.sin(t * 0.21) * 0.15 * cm + bump, 34], np.float32)
            target = np.array([sway * 0.4, 2.0, 0], np.float32)
            roll = math.sin(t * 0.17) * 0.012 * cm
            fov = 56.0 - beat * 0.8 * kick
        elif scene in ("mushrooms", "flowers", *themes.KINDS):
            sway = math.sin(t * 0.13) * 1.0 * cm
            bump = kick * (bass * 0.25 + beat * 0.1)
            hgt, look = {"mushrooms": (2.5, 1.7), "flowers": (3.4, 1.9), "weed": (2.6, 1.7),
                         "miami": (2.8, 2.6)}.get(scene, (3.3, 2.1))
            eye = np.array([sway, hgt + math.sin(t * 0.21) * 0.12 * cm + bump, 34], np.float32)
            target = np.array([sway * 0.4, look, 0], np.float32)
            roll = math.sin(t * 0.17) * 0.012 * cm
            fov = 57.0 - beat * 0.8 * kick
        elif scene == "road":
            sway = math.sin(t * 0.11) * 0.9 * cm
            eye = np.array([sway, 2.3 + beat * 0.08 * kick, 34], np.float32)
            target = np.array([sway * 0.3, 1.9, 0], np.float32)
            roll = -math.sin(t * 0.11) * 0.02 * cm
            fov = 60.0 - beat * 1.5 * kick
        else:
            sway = np.array([math.sin(t * 0.13) * 1.6, math.sin(t * 0.21) * 0.35,
                             math.sin(t * 0.07) * 0.8], np.float32) * cm
            eye = np.array([0, 7, 34], np.float32) + sway + np.array([0, mix * 1.5 + beat * 0.12 * kick, 0], np.float32)
            target = np.array([sway[0] * 0.4, 4.4, 0], np.float32)
            roll = math.sin(t * 0.17) * 0.015 * cm
            fov = 58.0 - (beat * 1.6 + bass * 1.2) * kick
        return eye, target, roll, fov

    def render(self, a: Analysis, f: int, t: float, settings: Settings, mix: float) -> bytearray:
        ctx = self.ctx
        scene = settings.scene if settings.scene in ("synthwave", "starfield", "graveyard", "speakers", "stacks3d", "stage", "storm", "tunnel", *worlds.WORLDS, *themes.KINDS) else "synthwave"
        pal = PALETTES.get(settings.palette, PALETTES["Neon"])
        bass, lowmid, mid, high, level, beat = (float(x) for x in a.env[f])
        px = self.size / 1080.0

        first = f - HIST + 1
        rows = a.spec[max(first, 0):f + 1]
        if first < 0:
            rows = np.vstack([np.zeros((-first, a.spec.shape[1]), np.float32), rows])
        self.hist.write(rows.astype(np.float16).tobytes())

        eye, target, roll, fov = self._camera(scene, t, bass, beat, settings, mix)
        aspect = self.w / self.h
        if aspect < 1:   # vertical: keep the square's width of view, see further up and down (within reason)
            fov = min(math.degrees(2 * math.atan(math.tan(math.radians(fov) / 2) / aspect)), 92.0)
        proj = perspective(fov, aspect, 0.1, 220.0)
        vp = proj @ look_at(eye, target, (0, 1, 0), roll)
        vp_gl = vp.T
        col = {k: srgb_lin(v) for k, v in pal.items()}
        fog = srgb_lin(QColor(pal["sky_horizon"]).darker(118).name())
        amb = tuple(h * 0.75 + m * 0.25 for h, m in zip(col["sky_horizon"], col["mid"]))
        sun = tuple(0.6 * x + 0.4 for x in col["sun"])
        react = settings.reactivity

        self.ms_fbo.use()
        self.ms_fbo.clear(0, 0, 0, 1, depth=1.0)
        ctx.disable(moderngl.DEPTH_TEST | moderngl.CULL_FACE | moderngl.BLEND)

        if scene in ("speakers", "stacks3d", "stage"):
            sp = self.speakers
            if sp is None:
                sp = self.speakers = speakers_lib.SpeakerScene(ctx, FS_VS, self.fs_buf)
            light = sum(col["sky_top"]) / 3 > 0.3          # Ink Poster: dark lines on paper, no beams
            use3d = (scene == "stacks3d" or (scene == "stage" and settings.stacks_3d)) and stacks3d_lib.MODEL.exists()
            sp.render(self._set, dict(
                u_band=(bass, lowmid, mid, high), u_react=react, u_beat=beat, u_level=level, u_time=t if settings.bg_anim else 0.0,
                u_bg=settings.bg_react, u_kick=settings.cam_kick,
                u_sway=settings.camera_motion, u_zoom=min(max(settings.height_scale, 0.7), 1.25), u_travel=float(a.travel[f]),
                u_lights=1.0 if settings.headstones and not light else 0.0, u_rings=1.0 if settings.wisps else 0.0,
                u_stage=1.0 if scene == "stage" else 0.0,
                c_top=col["sky_top"], c_horizon=col["sky_horizon"], c_body=col["low"], c_line=col["line"],
                c_beam=col["sun"], c_ring=col["highlight"], c_glow=col["mid"],
                u_fa=self.w / self.size, u_fh=self.h / self.size, u_draw2d=0.0 if use3d else 1.0), self.size)
            if use3d:
                if self.stacks3d is None:
                    self.stacks3d = stacks3d_lib.StackModel(ctx)
                zoom = min(max(settings.height_scale, 0.7), 1.25)
                groups, proj, view = stacks3d_lib.layout(scene == "stage", zoom, self.w, self.h, beat,
                                                         settings.cam_kick, t if settings.bg_anim else 0.0,
                                                         settings.camera_motion)
                k = 0.42 + 0.18 * level * settings.bg_react
                self.stacks3d.render(proj @ view, groups, (bass, lowmid, mid, high), t, react, settings.cam_kick,
                                     beat * settings.bg_react, level * settings.bg_react,
                                     {"key": (k, k, k * 1.05), "fill": tuple(0.16 + 0.4 * c for c in col["low"]),
                                      "rim": col["highlight"]}, (col["line"], col["highlight"]))
                ctx.disable(moderngl.DEPTH_TEST)
            ctx.copy_framebuffer(self.hdr_fbo, self.ms_fbo)
            return self._post(settings)

        sky = {"synthwave": self.sky_prog, "starfield": self.space_prog, "road": self.sky_prog, "miami": self.sky_prog,
               "storm": self.storm_sky, "tunnel": self.tunnel_prog}.get(scene, self.night_prog)
        tkey = themes.theme_key(settings) if scene in themes.KINDS else None
        fw_flash = themes.ThemeWorld.flash(a, t) if tkey == "newyear" and settings.wisps else 0.0
        if fw_flash:     # fireworks light the ground
            amb = tuple(x + 0.25 * fw_flash * s for x, s in zip(amb, col["highlight"]))
        bolt = storm_lib.lightning(a, t) if scene == "storm" and settings.headstones else storm_lib.lightning(None, t)
        if scene == "storm":
            fl = bolt["flash"] * min(settings.bg_react, 1.5)
            self._set(sky, u_flash=fl, u_bolt_x=bolt["bolt_x"], u_seed=bolt["seed"], u_bolt_on=bolt["bolt_on"])
            amb = tuple(x * 0.7 + s * 0.3 * fl for x, s in zip(amb, col["sun"]))  # darker storm light; flashes light it
            sun = tuple(x * 0.75 + s * 0.25 * fl for x, s in zip(sun, col["sun"]))
        bg = settings.bg_react
        top_lum = sum(col["sky_top"]) / 3
        night_sky = {  # stars, moon/sun radius, craters, aurora, direction
            "graveyard": (1.0, 0.075, 1.0, 0.0, (0.42, 0.2, -1.0)),
            "mushrooms": (1.0, 0.06, 1.0, 1.0, (-0.45, 0.25, -1.0)),
            "flowers": (1.0, 0.07, 1.0, 0.0, (0.35, 0.22, -1.0)) if top_lum < 0.02 else
                       (0.0, 0.09, 0.0, 0.0, (0.3, 0.16, -1.0)),
        }.get(scene, (1.0, 0.075, 1.0, 0.0, (0.42, 0.2, -1.0)))
        if tkey and themes.THEMES[tkey]["sky"]:
            st_, mr, cr, au = themes.THEMES[tkey]["sky"]
            if top_lum > 0.02:            # a daytime palette: a sun, no stars
                st_, mr, cr, au = 0.0, 0.09, 0.0, 0.0
            night_sky = (st_, mr, cr, au, (0.35, 0.22, -1.0))
        self._set(sky, u_inv_vp=np.linalg.inv(vp).T, u_cam=tuple(eye), c_top=col["sky_top"],
                  c_horizon=col["sky_horizon"], c_sun=col["sun"], c_mid=col["mid"],
                  c_high=col["highlight"] if scene == "mushrooms" else col["high"],
                  u_pulse=bass * bg, u_beat=beat * bg, u_time=t if settings.bg_anim else 0.0, u_react=1.0,
                  u_stars=night_sky[0], u_moon_r=night_sky[1], u_crater=night_sky[2], u_aurora=night_sky[3],
                  u_md=night_sky[4])
        if scene == "tunnel":
            # Sound enters deep ahead and rolls towards you; the wall pattern moves at the same speed, so ridges,
            # spikes, panels and vehicles all travel together.
            ups = 7.0 * max(settings.speed, 0.2)                       # tunnel units per second
            hk = 1.0 / (tunnel_lib.HIST_SECONDS * ups)                # history used per unit of depth
            cm, kick = settings.camera_motion, settings.cam_kick
            vp = (math.sin(t * 0.23) * 0.07 * cm + math.sin(t * 0.61) * 0.015 * cm,
                  math.cos(t * 0.19) * 0.05 * cm - beat * 0.02 * kick)
            if getattr(self, "_tun_path_for", None) is not a:
                tab = tunnel_lib.path_table(a)
                if getattr(self, "tun_path", None) is None:
                    self.tun_path = ctx.texture((tunnel_lib.PATH_W, 1), 2, dtype="f4")
                    self.tun_path.repeat_x = self.tun_path.repeat_y = False
                    self.tun_path.filter = (moderngl.LINEAR, moderngl.LINEAR)
                self.tun_path.write(tab.tobytes())
                self._tun_path_for = a
            self.tun_path.use(1)
            self.hist.use(0)
            self._set(sky, u_hist=0, u_path=1, u_curve=settings.tunnel_curve, **tunnel_lib.path_view(a, t, ups),
                      u_time=t, u_anim=1.0 if settings.bg_anim else 0.0, u_travel=t * ups, u_hk=hk,
                      u_fa=self.w / self.h, u_bass=bass, u_beat=beat, u_level=level, u_high=high, u_react=react,
                      u_twist=settings.tunnel_twist, c_low=col["low"], c_mid=col["mid"], c_high=col["high"],
                      c_line=col["line"], c_hl=col["highlight"], u_vp=vp,
                      u_zoom=1.0 + beat * 0.06 * kick + bass * 0.04 * react,
                      u_bumps=1.0 if settings.headstones else 0.0,
                      u_fl=tunnel_lib.flashes(a, t, 1.0 if settings.wisps else 0.0),
                      u_cars=1.0 if settings.vehicles else 0.0, u_cspeed=ups * 0.45)
        self._fs(sky)
        ctx.enable(moderngl.DEPTH_TEST)
        self.hist.use(0)

        if scene in ("synthwave", "storm"):
            pp = self.plane_prog
            self._set(pp, u_hist=0, u_mode=mix, u_bass=bass, u_lowmid=lowmid, u_mid=mid, u_high=high,
                      u_level=level, u_beat=beat, u_travel=float(a.travel[f]), u_time=t,
                      u_wf_height=3.2 * settings.height_scale, u_tr_height=3.4 * settings.height_scale,
                      u_zoff=-20.0, u_cam=tuple(eye), c_low=col["low"], c_mid=col["mid"], c_high=col["high"],
                      c_line=col["line"], u_sun_dir=(0.0, 0.31, -0.95), c_fog=fog, c_sun=sun, c_amb=amb, u_vp=vp_gl)
            self.plane_vao.render(moderngl.TRIANGLES)

        elif scene == "starfield":
            ctx.enable(moderngl.BLEND | moderngl.PROGRAM_POINT_SIZE)
            ctx.blend_func = moderngl.ONE, moderngl.ONE
            self.ms_fbo.depth_mask = False
            speed_now = (3.0 + level * 7.0 + beat * 3.0) * settings.speed
            sp = self.star_prog
            steady = t * float(a.travel[-1]) / max(a.duration, 1e-3) * 3.0  # the song's average pace
            trav = steady + (float(a.travel[f]) * 3.0 - steady) * min(react, 1.0)
            if react < 1.0:
                speed_now = 3.0 * settings.speed + (speed_now - 3.0 * settings.speed) * react
            self._set(sp, u_vp=vp_gl, u_hist=0, u_travel=trav * settings.speed,
                      u_streak=speed_now * 0.12 * (1.0 + beat * 1.5 * react), u_px=px, u_beat=beat,
                      u_react=react, c_a=col["line"], c_b=col["highlight"])
            sp["u_point"].value = 0
            self.star_lines.render(moderngl.LINES)
            sp["u_point"].value = 1
            self.star_points.render(moderngl.POINTS)
            self.ms_fbo.depth_mask = True
            ctx.disable(moderngl.BLEND)

        elif scene in worlds.WORLDS:
            w = self.worlds.get(scene)
            if w is None:
                w = self.worlds[scene] = worlds.World(ctx, scene, {"NOISE": NOISE, "NIGHT_LIGHT": NIGHT_LIGHT,
                                                                   "GLOW_FS": GLOW_FS},
                                                      self.plane_vbo, self.plane_ibo, self.cube_buf)
            steady = t * float(a.travel[-1]) / max(a.duration, 1e-3)
            trav = steady + (float(a.travel[f]) - steady) * min(react, 1.0)
            pace = {"mushrooms": 0.3, "flowers": 0.22, "road": 1.4}[scene]
            light = {"mushrooms": (-0.45, 0.5, -1.0), "flowers": (0.3, 0.7, -1.0), "road": (0.0, 0.4, -1.0)}[scene]
            common = dict(u_hist=0, u_scroll=trav * pace * settings.speed, u_react=react, u_bass=bass,
                          u_beat=beat, u_level=level * react * (0.3 if scene == "road" else 1.0), u_high=high,
                          u_mid=mid, u_time=t, u_vp=vp_gl, u_zoff=-20.0, u_cam=tuple(eye), c_low=col["low"],
                          c_mid=col["mid"], c_high=col["high"], c_line=col["line"], c_fog=fog, c_sun=sun, c_amb=amb,
                          c_highlight=col["highlight"], u_moon_dir=light, u_t=t,
                          u_mist={"mushrooms": 0.4, "flowers": 0.3, "road": 0.15}[scene],
                          u_fog={"mushrooms": 0.024, "flowers": 0.011 if sum(col["sky_top"]) / 3 > 0.02 else 0.018,
                                 "road": 0.016}[scene],
                          u_light={"mushrooms": 0.4, "flowers": 1.0, "road": 0.8}[scene])
            part_col = col["line"] if scene == "mushrooms" else tuple(0.5 * x + 0.5 for x in col["sun"])
            w.render(self._set, common, settings.headstones, settings.wisps, self.ms_fbo, px, part_col)

        elif scene in themes.KINDS:
            w = self.themes.get(tkey)
            if w is None:
                w = self.themes[tkey] = themes.ThemeWorld(ctx, tkey, {"NOISE": NOISE, "NIGHT_LIGHT": NIGHT_LIGHT,
                                                                     "GLOW_FS": GLOW_FS}, self.plane_vbo, self.plane_ibo)
            cfg = themes.THEMES[tkey]
            steady = t * float(a.travel[-1]) / max(a.duration, 1e-3)
            trav = steady + (float(a.travel[f]) - steady) * min(react, 1.0)
            day = top_lum > 0.02
            amb = tuple(h * 0.8 + s * 0.2 for h, s in zip(col["sky_horizon"], col["sun"]))   # no accent tint on snow
            if fw_flash:
                amb = tuple(x + 0.25 * fw_flash * s for x, s in zip(amb, col["highlight"]))
            common = dict(u_hist=0, u_scroll=trav * cfg["pace"] * settings.speed, u_react=react, u_bass=bass,
                          u_beat=beat, u_level=level * react, u_high=high, u_mid=mid, u_time=t, u_vp=vp_gl,
                          u_zoff=-20.0, u_cam=tuple(eye), c_low=col["low"], c_mid=col["mid"], c_high=col["high"],
                          c_line=col["line"], c_fog=fog, c_sun=sun, c_amb=amb, c_highlight=col["highlight"],
                          u_moon_dir=(0.35, 0.6 if day else 0.45, -1.0), u_t=t, u_mist=cfg["mist"] * (0.35 if day else 1.0),
                          u_fog=cfg["fog"] * (0.55 if day else 1.15), u_light=0.95 if day else 0.55)
            w.render(self._set, common, settings.headstones, settings.wisps, self.ms_fbo, px, col, a, t,
                     settings.speed)

        elif scene == "tunnel":
            pass                         # drawn whole by its full-screen pass above

        else:  # graveyard
            steady = t * float(a.travel[-1]) / max(a.duration, 1e-3)
            trav = steady + (float(a.travel[f]) - steady) * min(react, 1.0)
            scroll = trav * 0.35 * settings.speed
            moon = (0.42, 0.45, -1.0)
            common = dict(u_hist=0, u_scroll=scroll, u_react=react, u_bass=bass, u_time=t, u_vp=vp_gl,
                          u_zoff=-20.0, u_cam=tuple(eye), c_low=col["low"], c_mid=col["mid"], c_high=col["high"],
                          c_line=col["line"], c_fog=fog, c_sun=sun, c_amb=amb, u_moon_dir=moon,
                          u_level=level * react, u_t=t)
            self._set(self.ground_prog, **common)
            self.ground_vao.render(moderngl.TRIANGLES)
            if settings.headstones:
                self._set(self.stone_prog, **common)
                for kind, vao in self.stone_vaos.items():
                    for off, scl in STONE_KINDS[kind]:
                        self.stone_prog["u_part_off"].value = off
                        self.stone_prog["u_part_scale"].value = scl
                        vao.render(moderngl.TRIANGLES, instances=self.stone_counts[kind])
            if settings.wisps:
                ctx.enable(moderngl.BLEND | moderngl.PROGRAM_POINT_SIZE)
                ctx.blend_func = moderngl.ONE, moderngl.ONE
                self.ms_fbo.depth_mask = False
                self._set(self.wisp_prog, **common, u_px=px, u_high=high, u_beat=beat, c_col=col["highlight"])
                self.wisp_prog["u_point"].value = 1
                self.wisp_vao.render(moderngl.POINTS)
                self.ms_fbo.depth_mask = True
                ctx.disable(moderngl.BLEND)

        if scene == "storm" and settings.wisps:          # rain over everything
            ctx.disable(moderngl.DEPTH_TEST)
            ctx.enable(moderngl.BLEND)
            ctx.blend_func = moderngl.ONE, moderngl.ONE
            self._set(self.rain_prog, u_time=t if settings.bg_anim else 0.0,
                      u_rain=min(0.3 + 0.55 * level * settings.bg_react + 0.15 * bass, 0.95),
                      u_flash=bolt["flash"], u_speed=max(settings.speed, 0.2), c_rain=col["line"], u_fa=self.w / self.h)
            self._fs(self.rain_prog)
            ctx.disable(moderngl.BLEND)

        ctx.disable(moderngl.DEPTH_TEST)
        ctx.copy_framebuffer(self.hdr_fbo, self.ms_fbo)
        return self._post(settings)

    def _post(self, settings) -> bytearray:
        bloom_tex = self.black
        if settings.bloom > 0.01:
            _, f0, _, _ = self.levels[0]
            f0.use()
            self.hdr_tex.use(0)
            self._set(self.bright_prog, u_src=0, u_thresh=0.9)
            self._fs(self.bright_prog)
            for li in range(1, len(self.levels)):
                src = self.levels[li - 1][0]
                self.levels[li][1].use()
                src.use(0)
                self._set(self.down_prog, u_src=0, u_texel=(1.0 / src.width, 1.0 / src.height))
                self._fs(self.down_prog)
            prev = self.levels[-1][0]
            for li in range(len(self.levels) - 2, -1, -1):
                down_t, _, up_t, up_f = self.levels[li]
                up_f.use()
                prev.use(0)
                down_t.use(1)
                self._set(self.up_prog, u_src=0, u_add=1, u_texel=(0.5 / prev.width, 0.5 / prev.height))
                self._fs(self.up_prog)
                prev = up_t
            bloom_tex = prev
        self.out_fbo.use()
        self.hdr_tex.use(0)
        bloom_tex.use(1)
        self._set(self.comp_prog, u_hdr=0, u_bloom=1, u_bloom_k=0.35 * settings.bloom)
        self._fs(self.comp_prog)
        return bytearray(self.out_fbo.read(components=3, alignment=1))

    def post(self, buf: bytearray, settings, t: float, beat: float) -> bytearray:
        """Output filters over the finished frame (scene + crowd + stickers + lyrics)."""
        self.post_tex.write(bytes(buf), alignment=1)
        self.post_tex.build_mipmaps()
        self.out_fbo.use()
        self.post_tex.use(0)
        st = settings
        self._set(self.post_prog, u_img=0, u_res=(float(self.w), float(self.h)), u_time=t, u_beat=beat,
                  u_grain=st.fx_grain, u_vignette=st.fx_vignette, u_glow=st.fx_glow, u_aberr=st.fx_aberration,
                  u_vhs=st.fx_vhs, u_flash=st.fx_flash, u_grade=GRADE_ID.get(st.fx_grade, 0),
                  u_grade_amt=st.fx_grade_amt)
        self._fs(self.post_prog)
        return bytearray(self.out_fbo.read(components=3, alignment=1))

    def release(self):
        try:
            self.ctx.release()
        except Exception:
            pass


# ───────────────────────────── overlay ─────────────────────────────

LEAD, FADE_IN, FADE_OUT, NEXT_PREVIEW = 0.18, 0.22, 0.35, 4.5
FONT_DIR = HERE / "fonts"
DEFAULT_FONT = "bundled:Poppins/Poppins-Bold.ttf"
_font_cache: dict[str, tuple[str, str]] = {}


def _style_from_file(path: Path) -> str:
    stem = path.stem
    style = stem.split("-")[-1] if "-" in stem else "Regular"
    return {"ExtraBold": "ExtraBold", "Bold": "Bold", "Italic": "Italic"}.get(style, style)


def bundled_fonts() -> list[tuple[str, str]]:
    """(label, key) for every font shipped in lyricviz_app/fonts, default first."""
    out = []
    for f in sorted(FONT_DIR.rglob("*.[ot]tf")):
        key = "bundled:" + f.relative_to(FONT_DIR).as_posix()
        fam, style = load_font(key)
        label = fam if style == "Regular" else f"{fam} {style}"
        out.append((label, key))
    out.sort(key=lambda x: (x[1] != DEFAULT_FONT, x[0].lower()))
    return out


def font_path(key: str) -> Path:
    if not key:
        key = DEFAULT_FONT
    if key.startswith("bundled:"):
        return FONT_DIR / key[len("bundled:"):]
    return Path(key)


def load_font(key: str) -> tuple[str, str]:
    """Register a font file with Qt (once). Returns (family, style name)."""
    key = key or DEFAULT_FONT
    if key not in _font_cache:
        path = font_path(key)
        if not path.exists():
            path = font_path(DEFAULT_FONT)
        fid = QFontDatabase.addApplicationFont(str(path))
        fams = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
        _font_cache[key] = (fams[0], _style_from_file(path)) if fams else ("Sans Serif", "Bold")
    return _font_cache[key]


_size_match: dict = {}


def size_match(key: str) -> float:
    """Scale that gives a font roughly Poppins' lower-case height, so delicate scripts stay readable (1.0-1.7)."""
    key = key or DEFAULT_FONT
    if key not in _size_match:
        # measured from the real "x" glyph: several fonts report a wrong x-height in their metadata
        ref = QFontMetricsF(make_font(DEFAULT_FONT, 100)).tightBoundingRect("x").height()
        xh = QFontMetricsF(make_font(key, 100)).tightBoundingRect("x").height()
        _size_match[key] = min(max(ref / xh, 1.0), 1.7) if xh > 1 else 1.0
    return _size_match[key]


def make_font(key: str, px: float) -> QFont:
    fam, style = load_font(key)
    f = QFont(fam)
    f.setStyleName(style)
    f.setPixelSize(max(6, int(px)))
    return f


def _smooth(e0, e1, x):
    if e1 == e0:
        return 1.0 if x >= e1 else 0.0
    k = min(max((x - e0) / (e1 - e0), 0.0), 1.0)
    return k * k * (3 - 2 * k)


def _lerp_color(a: QColor, b: QColor, k: float) -> QColor:
    return QColor.fromRgbF(a.redF() + (b.redF() - a.redF()) * k, a.greenF() + (b.greenF() - a.greenF()) * k,
                           a.blueF() + (b.blueF() - a.blueF()) * k, a.alphaF() + (b.alphaF() - a.alphaF()) * k)


class Overlay:
    def __init__(self, size, settings: Settings):
        """size: an int (square) or (width, height). Sizes scale with the shorter side (U); x positions use the
        full width and y positions the full height."""
        self.W, self.H = (size, size) if isinstance(size, int) else (int(size[0]), int(size[1]))
        self.U = min(self.W, self.H)
        self.size = self.U
        self.s = self.U / 1080.0
        self.settings = settings
        self.font_key = settings.font_path

    def _font(self, px: float, bold=True) -> QFont:
        if bold:
            return make_font(self.font_key, px * size_match(self.font_key))
        f = make_font(DEFAULT_FONT, px)
        f.setStyleName("Regular")
        return f

    def _layout(self, words, font, max_w):
        """Rows of (word, colour, width, underline progress). Colour is a QColor or (from, to, mix)."""
        fm = _metrics(self.font_key, font.pixelSize())
        space = fm.horizontalAdvance(" ")
        rows, row, w = [], [], 0.0
        for item in words:
            word, col = item[0], item[1]
            prog = item[2] if len(item) > 2 else None
            ww = _advance(self.font_key, font.pixelSize(), word)
            if row and w + space + ww > max_w:
                rows.append((row, w))
                row, w = [], 0.0
            row.append((word, col, ww, prog))
            w += (space if len(row) > 1 else 0) + ww
        if row:
            rows.append((row, w))
        return rows, fm.height() * 0.92, space, fm.ascent()

    def _draw_rows(self, p: QPainter, rows, line_h, space, ascent, font, top, alpha, outline_px):
        """Blit cached word images. Each word is outlined/shadowed/filled once per colour and reused every frame,
        so ornate fonts cost the same per frame as plain ones; colour changes crossfade two cached copies."""
        cx = self.W / 2
        y = top
        px = font.pixelSize()
        for row, rw in rows:
            x = cx - rw / 2
            base = y + ascent
            for word, col, ww, prog in row:
                if isinstance(col, tuple):
                    c_from, c_to, k = col
                else:
                    c_from, c_to, k = col, col, 0.0
                img, pad = _word_image(self.font_key, px, word, c_from, outline_px, False)
                p.setOpacity(alpha)
                p.drawImage(QPointF(x - pad, base - ascent - pad), img)
                if k > 0.002 and c_to.rgba() != c_from.rgba():
                    top_img, pad2 = _word_image(self.font_key, px, word, c_to, outline_px, True)
                    p.setOpacity(alpha * min(k, 1.0))
                    p.drawImage(QPointF(x - pad2, base - ascent - pad2), top_img)
                    p.setOpacity(alpha)
                if prog is not None and prog > 0:
                    bar_h = max(3.0, outline_px * 0.55)
                    y_bar = base + outline_px * 0.9
                    p.fillRect(QRectF(x - 1, y_bar - 1, ww * prog + 2, bar_h + 2), QColor(0, 0, 0, 150))
                    p.fillRect(QRectF(x, y_bar, ww * prog, bar_h), self._under_col)
                x += ww + space
            y += line_h
        p.setOpacity(1.0)
        return y - top

    def draw(self, img: QImage, t: float, beat: float, lines: list, clip_start: float, clip_len: float,
             bass: float = 0.0, analysis=None):
        st, s, S = self.settings, self.s, self.H       # S: frame height
        W, U = self.W, self.U
        pal = PALETTES.get(st.palette, PALETTES["Neon"])
        text_col, hi_col = QColor(pal["text"]), QColor(pal["highlight"])
        self._under_col = QColor(pal["text"])
        dim = QColor(text_col)
        dim.setAlphaF(0.5)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        if st.scribbles:
            scribble_lib.draw(p, W, S, t, st, pal, analysis)                             # behind everything
        if st.spectrum:
            spectrum_lib.draw(p, W, S, t, st, pal, analysis, beat)                     # edge bars, behind the people
        if st.performers and st.scene in performers_lib.SCENES:
            performers_lib.draw(p, U, t, st, pal, analysis, width=W, height=S)         # on the stage
        if st.crowd:
            crowd_lib.draw(p, U, t, beat, bass, st, pal, analysis, width=W, height=S)   # in front of the stage
        if st.cover:
            cover_lib.draw(p, W, S, t, st, pal, analysis, beat, bass)                  # the cover art, mid-frame
        if st.stickers:
            sticker_lib.draw(p, U, t, beat, bass, st.stickers, analysis=analysis, width=W, height=S)   # under the lyrics
        tl = t - st.lyric_offset  # lyric clock

        cur = -1
        for i, ln in enumerate(lines):
            if ln["start"] - LEAD <= tl:
                cur = i
            else:
                break
        cur_a = 0.0
        if cur >= 0:
            ln = lines[cur]
            cur_a = _smooth(ln["start"] - LEAD, ln["start"] - LEAD + FADE_IN, tl) * \
                (1 - _smooth(ln["hold_until"], ln["hold_until"] + FADE_OUT, tl))
        nxt = cur + 1
        next_a = 0.0
        if nxt < len(lines):
            next_a = 0.42 * (1 - _smooth(NEXT_PREVIEW - 0.6, NEXT_PREVIEW, lines[nxt]["start"] - tl))

        # title card
        ta = 0.0
        if st.title_card and (st.title or st.artist):
            first = lines[0]["start"] + st.lyric_offset if lines else 1e9
            end = min(clip_start + 4.0, first - LEAD - 0.4)
            ta = _smooth(clip_start, clip_start + 0.6, t) * (1 - _smooth(end - 0.6, end, t))
            if clip_start > first - 1.0:
                ta = 0.0

        # legibility band
        # credits roll: lyrics, title card and the bottom credit line make way for it
        cr_dur = min(st.credits_secs, clip_len * 0.6) if st.credits and st.credits_text.strip() else 0.0
        cr_start = clip_start + clip_len - cr_dur
        ck = _smooth(cr_start, cr_start + 0.8, t) if cr_dur > 0 else 0.0
        cur_a *= 1 - ck
        next_a *= 1 - ck
        ta *= 1 - ck
        if cover_lib.hides_lyrics(st):        # the cover instead of the lyrics (the title card still shows)
            cur_a = next_a = 0.0

        band_a = max(cur_a, ta, next_a * 1.5)
        if band_a > 0:
            g = QLinearGradient(0, S * 0.10, 0, S * 0.52)
            g.setColorAt(0, QColor(0, 0, 0, 0))
            g.setColorAt(0.5, QColor(0, 0, 0, int(82 * band_a)))
            g.setColorAt(1, QColor(0, 0, 0, 0))
            p.fillRect(QRectF(0, S * 0.10, W, S * 0.42), g)

        max_w = min(W, U * 1.45) * 0.86      # widescreen: longer lines before wrapping, but not edge to edge
        top = max(S * 0.17, spectrum_lib.top_reach(st, U) + 8 * s) + (1 - cur_a) * 26 * s   # below any top bars
        ts_ = st.text_scale
        if cur >= 0 and cur_a > 0:
            words = []
            for w in lines[cur]["words"]:
                t0, t1 = w["t0"], max(w["t1"], w["t0"] + 0.08)
                if tl < t0:
                    c = dim
                elif tl < t1:
                    c = (dim, hi_col, min(max((tl - t0) / min(t1 - t0, 0.25), 0), 1))
                else:
                    c = (hi_col, text_col, _smooth(t1, t1 + 0.4, tl))
                prog = None
                if st.underline_word and t0 <= tl < t1:
                    prog = min(max((tl - t0) / max(t1 - t0, 0.08), 0.0), 1.0)
                words.append((w["w"], c, prog))
            px = 70 * s * ts_
            font = self._font(px)
            rows, lh, sp, asc = self._layout(words, font, max_w)
            pulse = 1 + (beat * 0.012 if st.text_pulse else 0.0)
            block_h = lh * len(rows)
            p.save()
            p.translate(W / 2, top + block_h / 2)
            p.scale(pulse, pulse)
            p.translate(-W / 2, -(top + block_h / 2))
            p.setRenderHint(QPainter.SmoothPixmapTransform, pulse != 1)
            top += self._draw_rows(p, rows, lh, sp, asc, font, top, cur_a, px * 0.16) + 18 * s
            p.restore()
        if next_a > 0:
            px = 44 * s * ts_
            font = self._font(px)
            c = QColor(text_col)
            rows, lh, sp, asc = self._layout([(w, c) for w in lines[nxt]["text"].split()], font, max_w)
            self._draw_rows(p, rows, lh, sp, asc, font, top, next_a, px * 0.16)

        if ta > 0:
            y = S * 0.20
            if st.title:
                f = self._font(92 * s * ts_)
                rows, lh, sp, asc = self._layout([(w, text_col) for w in st.title.split()], f, min(W, U * 1.45) * 0.88)
                y += self._draw_rows(p, rows, lh, sp, asc, f, y, ta, 92 * s * 0.14) + 10 * s
            who = artist_line(st)
            if who:
                f = self._font(46 * s * ts_)
                rows, lh, sp, asc = self._layout([(w, hi_col) for w in who.split()], f, min(W, U * 1.45) * 0.88)
                y += self._draw_rows(p, rows, lh, sp, asc, f, y, ta, 46 * s * 0.14) + 8 * s
            extra = " · ".join(x for x in (st.album, st.year) if x)
            if extra:
                f = self._font(30 * s * ts_)
                rows, lh, sp, asc = self._layout([(w, text_col) for w in extra.split()], f, min(W, U * 1.45) * 0.88)
                self._draw_rows(p, rows, lh, sp, asc, f, y, ta * 0.8, 30 * s * 0.14)

        if ck > 0:
            p.setOpacity(1.0)
            p.fillRect(QRectF(0, 0, W, S), QColor(0, 0, 0, int(200 * st.credits_dim * ck)))
            block, last_h = credits_block(st.credits_text, self.font_key, U, ts_, pal["text"], pal["highlight"])
            if block is not None:
                hold = min(1.5, cr_dur * 0.25)
                u = min(max((t - cr_start) / max(cr_dur - hold, 0.1), 0.0), 1.0)
                y0 = S * 1.02
                y1 = S * 0.5 - block.height() + last_h * 0.5
                p.setOpacity(_smooth(cr_start, cr_start + 0.5, t))
                p.drawImage(int((W - block.width()) / 2), int(y0 + (y1 - y0) * u), block)
                p.setOpacity(1.0)

        credit = " — ".join(x for x in (artist_line(st), st.title) if x)
        if credit and ta < 1 and ck < 1:
            f = self._font(26 * s, bold=False)
            p.setFont(f)
            p.setOpacity((1 - ta) * 0.75 * (1 - ck))
            p.setPen(text_col)
            p.drawText(QRectF(0, S - 70 * s, W, 34 * s), Qt.AlignCenter, credit)
            p.setOpacity(1)

        if st.progress_bar:
            x0, w, y, h = W * 0.07, W * 0.86, S - 24 * s, max(2.0, 5 * s)
            bg = QColor(text_col)
            bg.setAlphaF(0.15)
            p.fillRect(QRectF(x0, y, w, h), bg)
            k = min(max((t - clip_start) / max(clip_len, 1e-3), 0), 1)
            p.fillRect(QRectF(x0, y, w * k, h), hi_col)
        p.end()


_word_cache: dict = {}
_metric_cache: dict = {}


def _metrics(font_key: str, px: int) -> QFontMetricsF:
    k = (font_key, px)
    if k not in _metric_cache:
        _metric_cache[k] = QFontMetricsF(make_font(font_key, px))
    return _metric_cache[k]


def _advance(font_key: str, px: int, word: str) -> float:
    k = (font_key, px, word, "adv")
    v = _metric_cache.get(k)
    if v is None:
        v = _metric_cache[k] = _metrics(font_key, px).horizontalAdvance(word)
    return v


def _word_image(font_key: str, px: int, word: str, col: QColor, outline_px: float, fill_only: bool):
    """One word, drawn once: soft shadow + dark outline + fill (or the fill alone for crossfades)."""
    key = (font_key, px, word, col.rgba(), round(outline_px, 1), fill_only)
    hit = _word_cache.get(key)
    if hit is not None:
        return hit
    font = make_font(font_key, px)
    fm = _metrics(font_key, px)
    # generous margins: script fonts' swashes reach well past the advance box on every side
    pad = int(outline_px * 1.6 + fm.height() * 0.3) + 3
    w = int(fm.horizontalAdvance(word) + fm.maxWidth() * 0.4 + 2 * pad) + 2
    h = int(fm.height() + 2 * pad + outline_px) + 2
    img = QImage(max(w, 1), max(h, 1), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    q = QPainter(img)
    q.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    path.addText(QPointF(pad, pad + fm.ascent()), font, word)
    if not fill_only:
        q.fillPath(path.translated(0, outline_px * 0.6), QColor(0, 0, 0, int(170 * 0.55)))
        q.strokePath(path, QPen(QColor(0, 0, 0, 140), outline_px, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    q.fillPath(path, col)
    q.end()
    if len(_word_cache) > 4000:
        _word_cache.clear()
    _word_cache[key] = (img, pad)
    return _word_cache[key]


_credits_cache: dict = {}


def credits_block(text: str, font_key: str, S: int, scale: float, text_col: str, hi_col: str):
    """The whole credits roll drawn once into a transparent image (cached); returns (image, last line height).

    Lines: '# Heading' -> big heading, 'Role: Name' or 'Role — Name' -> small role over a big name
    (skipped when the name is empty), blank line -> gap, anything else -> a big line.
    """
    key = (text, font_key, S, round(scale, 3), text_col, hi_col)
    if key in _credits_cache:
        return _credits_cache[key]
    s = S / 1080.0 * scale
    items = []   # (kind, text)
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            items.append(("gap", ""))
        elif line.startswith("#"):
            items.append(("head", line.lstrip("#").strip()))
        else:
            role, sep, name = (line.partition(":") if ":" in line else line.partition(" — "))
            if sep:
                if name.strip():
                    items.append(("role", role.strip()))
                    items.append(("name", name.strip()))
            else:
                items.append(("name", line))
    while items and items[-1][0] == "gap":
        items.pop()
    if not items:
        _credits_cache[key] = (None, 0)
        return _credits_cache[key]
    sizes = {"head": 64 * s, "role": 28 * s, "name": 48 * s}
    tc, hc = QColor(text_col), QColor(hi_col)
    dim = QColor(tc)
    dim.setAlphaF(0.72)
    rows = []   # (y, kind, text, font, height)
    y = 0.0
    for kind, txt in items:
        if kind == "gap":
            y += 34 * s
            continue
        f = make_font(font_key, sizes[kind] * size_match(font_key))
        h = QFontMetricsF(f).height() * (0.95 if kind != "role" else 1.1)
        rows.append((y, kind, txt, f, h))
        y += h + (2 * s if kind == "role" else 10 * s)
    total = int(y + 20 * s)
    img = QImage(S, max(total, 1), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    for yy, kind, txt, f, h in rows:
        fm = QFontMetricsF(f)
        w = fm.horizontalAdvance(txt)
        path = QPainterPath()
        path.addText(QPointF((S - w) / 2, yy + fm.ascent()), f, txt)
        p.strokePath(path, QPen(QColor(0, 0, 0, 150), max(2.0, sizes[kind] * 0.14), Qt.SolidLine, Qt.RoundCap,
                                Qt.RoundJoin))
        p.fillPath(path, hc if kind == "head" else (dim if kind == "role" else tc))
    p.end()
    if len(_credits_cache) > 8:
        _credits_cache.clear()
    _credits_cache[key] = (img, rows[-1][4])
    return _credits_cache[key]


class FrameRenderer:
    """GL scene + overlay -> RGB888 QImage of one frame. size: an int (square) or (width, height)."""

    def __init__(self, size):
        self.gl = GLScene(size)

    @property
    def size(self) -> int:
        return self.gl.size

    @property
    def dims(self) -> tuple[int, int]:
        return self.gl.w, self.gl.h

    def resize(self, size):
        self.gl.resize(size)

    def render(self, a: Analysis, t: float, settings: Settings, lines: list,
               clip_start: float = 0.0, clip_len: float | None = None) -> tuple[QImage, bytearray]:
        f = min(max(int(t * a.fps), 0), a.frames - 1)
        mix = mode_at(t, settings)
        buf = self.gl.render(a, f, t, settings, mix)
        W, H = self.dims
        img = QImage(buf, W, H, W * 3, QImage.Format_RGB888)
        Overlay((W, H), settings).draw(img, t, float(a.env[f, 5]), lines, clip_start,
                                          clip_len if clip_len else a.duration - clip_start, bass=float(a.env[f, 0]),
                                          analysis=a)
        if fx_active(settings):
            buf = self.gl.post(buf, settings, t, float(a.env[f, 5]))
            img = QImage(buf, W, H, W * 3, QImage.Format_RGB888)
        return img, buf

    def release(self):
        self.gl.release()
