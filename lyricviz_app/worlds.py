"""Ground-based scenes beyond the Graveyard: Mushrooms, Flowers and Endless Road.

Each world = a scrolling ground (own height function + shading) + instanced props + particles,
lit by the shared night()/day lighting in renderer.NIGHT_LIGHT. Programs compile on first use.
"""
from __future__ import annotations

import math

import moderngl
import numpy as np

WORLDS = ("mushrooms", "flowers", "road")

HEAD = """
uniform sampler2D u_hist;
uniform float u_scroll, u_react, u_bass, u_beat, u_level, u_high, u_mid, u_time;
const float WF_FRONT = 44.0, WF_SPAN = 70.0;
{noise}
float spec(float band, float age){{ return texture(u_hist, vec2(clamp(band,0.0,1.0), 1.0-clamp(age,0.0,1.0))).r; }}
float roll_at(float py, float band){{
  float age = (WF_FRONT - py) / WF_SPAN;
  return spec(band, age) * (1.0 - smoothstep(0.75, 1.0, age));
}}
"""

HEIGHT = {
    "mushrooms": """
float world_h(vec2 p){
  vec2 w = vec2(p.x, p.y - u_scroll);
  float h = fbm(w*0.04)*4.0 - 1.6 + fbm(w*0.15 + 3.0)*0.6;
  h = mix(h*0.25, h, smoothstep(2.0, 8.0, abs(p.x)));
  h += u_react * (roll_at(p.y, 0.08)*0.7 + u_bass*0.15*vnoise(w*0.3));
  return h;
}""",
    "flowers": """
float world_h(vec2 p){
  vec2 w = vec2(p.x, p.y - u_scroll);
  float h = fbm(w*0.022)*6.0 - 2.6 + fbm(w*0.08 + 5.0)*0.5;
  h = mix(h*0.35, h, smoothstep(0.0, 12.0, abs(p.x)));
  h += u_react * roll_at(p.y, 0.1) * 0.6;
  return h;
}""",
    "road": """
float world_h(vec2 p){
  vec2 w = vec2(p.x, p.y - u_scroll);
  float ax = abs(p.x);
  float side = smoothstep(6.0, 12.0, ax);
  float m = max(fbm(w*0.045)*1.3 - 0.35, 0.0) * mix(4.0, 11.0, smoothstep(12.0, 40.0, ax));
  m += u_react * roll_at(p.y, clamp((ax - 8.0)/30.0, 0.0, 1.0)) * 3.0;
  m *= 1.0 + u_react*u_bass*0.25;
  return m * side;
}""",
}

GROUND_VS = """#version 330
{head}
{height}
uniform mat4 u_vp; uniform float u_zoff;
in vec2 in_xz;
out vec2 v_xz; out vec3 v_n; out vec3 v_wp; out vec2 v_p;
void main(){{
  vec2 p = in_xz;
  float h = world_h(p), e = 0.3;
  v_n = normalize(vec3(h - world_h(p+vec2(e,0.0)), e, h - world_h(p+vec2(0.0,e))));
  v_xz = vec2(p.x, p.y - u_scroll);
  v_p = p;
  v_wp = vec3(p.x, h, p.y + u_zoff);
  gl_Position = u_vp * vec4(v_wp, 1.0);
}}
"""

FS_HEAD = """#version 330
{light}
uniform vec3 c_highlight;
uniform float u_beat, u_high, u_react, u_scroll;
float fogk(vec3 wp){{ return exp(-u_fog*length(wp - u_cam)); }}
float grid_line(float c, float w){{ float fw=max(fwidth(c),1e-4); float d=abs(fract(c-0.5)-0.5)/fw;
  return 1.0 - clamp(d - w*0.5 + 0.5, 0.0, 1.0); }}
"""

GROUND_FS = {
    "mushrooms": """
in vec2 v_xz; in vec3 v_n; in vec3 v_wp; in vec2 v_p; out vec4 frag;
void main(){
  float v = n2(v_xz*0.5)*0.6 + n2(v_xz*2.7)*0.4;
  vec3 moss = mix(c_low, c_high, v) * 0.85;
  float path = 1.0 - smoothstep(1.4, 2.6, abs(v_p.x + (n2(vec2(v_xz.y*0.2, 3.0)) - 0.5)*0.8));
  vec3 base = mix(moss, mix(c_low, c_mid, 0.12), path*0.8);
  vec3 col = night(base, normalize(v_n), v_wp, v_xz);
  vec2 g = v_xz*5.0; float r = h2(floor(g));
  float spark = step(0.972, r) * smoothstep(0.2, 0.0, length(fract(g) - 0.5));
  col += c_line * spark * (0.5 + u_high*2.5*u_react + u_beat*0.8*u_react) * fogk(v_wp) * 2.0;
  frag = vec4(col, 1.0);
}""",
    "flowers": """
in vec2 v_xz; in vec3 v_n; in vec3 v_wp; in vec2 v_p; out vec4 frag;
void main(){
  float v = n2(v_xz*0.45)*0.6 + n2(v_xz*3.1)*0.4;
  vec3 grass = mix(c_low, c_high, v) * 1.3;
  vec2 g = v_xz*2.6; float r = h2(floor(g));
  float d = step(0.9, r) * smoothstep(0.32, 0.12, length(fract(g) - 0.5));
  vec3 fc = r > 0.966 ? c_highlight : (r > 0.933 ? c_mid : c_sun);
  frag = vec4(night(mix(grass, fc, d*0.9), normalize(v_n), v_wp, v_xz), 1.0);
}""",
    "road": """
in vec2 v_xz; in vec3 v_n; in vec3 v_wp; in vec2 v_p; out vec4 frag;
void main(){
  float ax = abs(v_p.x);
  float road = 1.0 - smoothstep(4.55, 4.7, ax);
  float hn = clamp(v_wp.y / 8.0, 0.0, 1.0);
  vec3 terr = mix(c_low*0.5, c_mid*0.22, hn);
  vec3 asphalt = c_low*0.35 + vec3(0.012);
  vec3 col = night(mix(terr, asphalt, road), normalize(v_n), v_wp, v_xz);
  float edge = 1.0 - smoothstep(0.07, 0.13, abs(ax - 4.35));
  float dash = (1.0 - smoothstep(0.07, 0.12, ax)) * step(0.5, fract(v_xz.y / 5.0));
  float side = smoothstep(5.0, 6.5, ax);
  float grid = max(grid_line(v_xz.x/2.2, 1.0), grid_line(v_xz.y/2.2, 1.0)) * side;
  vec3 em = c_line * (edge*(1.6 + u_beat*2.0*u_react) + grid*(0.5 + hn*2.2 + u_beat*0.6*u_react))
          + c_highlight * dash * 1.4;
  col += em * exp(-0.016*length(v_wp - u_cam));
  frag = vec4(col, 1.0);
}""",
}

# ---------- props ----------

MUSH_VS = """#version 330
{head}
{height}
uniform mat4 u_vp; uniform float u_zoff;
in vec3 in_pos; in vec3 in_norm; in float in_part;
in vec4 in_inst;   // x, z0, scale, band
in vec2 in_var;    // hue 0/1, phase
out vec3 v_n; out vec3 v_wp; out vec2 v_xz; out float v_part; out vec3 v_lp; out float v_band; out float v_hue;
void main(){{
  float z = -55.0 + mod(in_inst.y + u_scroll, 110.0);
  vec2 p = vec2(in_inst.x, z);
  float s = spec(in_inst.w, 0.0);
  float k = (u_beat*0.22 + s*0.25) * u_react;
  vec3 lp = in_pos;
  lp.y *= 1.0 + k; lp.xz *= 1.0 - k*0.35;
  lp.x += sin(u_time*0.9 + in_var.y)*0.04*lp.y;
  v_lp = in_pos; v_part = in_part; v_band = s; v_hue = in_var.x;
  v_wp = lp*in_inst.z + vec3(p.x, world_h(p) - 0.05, z + u_zoff);
  v_n = normalize(in_norm*vec3(1.0+k*0.35, 1.0-k, 1.0+k*0.35));
  v_xz = vec2(p.x, in_inst.y);
  gl_Position = u_vp * vec4(v_wp, 1.0);
}}
"""

MUSH_FS = """
in vec3 v_n; in vec3 v_wp; in vec2 v_xz; in float v_part; in vec3 v_lp; in float v_band; in float v_hue;
out vec4 frag;
void main(){
  vec3 n = normalize(gl_FrontFacing ? v_n : -v_n);
  vec3 capc = mix(c_mid, c_highlight, v_hue);
  vec3 col; vec3 em = vec3(0.0);
  if (v_part < 0.5) {
    col = night(mix(c_mid, vec3(0.85, 0.84, 0.78), 0.65)*0.45, n, v_wp, v_xz);
    em = capc*0.12*(0.4 + v_band*u_react);
  } else if (v_part < 1.5) {
    float spots = step(0.7, n2(v_lp.xz*7.0 + v_lp.y*3.0 + v_hue*9.0));
    col = night(mix(capc*0.55, vec3(0.95), spots*0.8), n, v_wp, v_xz);
    em = capc * (0.45 + v_band*3.0*u_react + u_beat*0.6*u_react) * 0.9 * (1.0 - spots*0.6);
  } else {
    col = c_line*0.2;
    em = c_line * (0.5 + v_band*2.0*u_react);
  }
  frag = vec4(col + em*fogk(v_wp), 1.0);
}"""

FLOWER_VS = """#version 330
{head}
{height}
uniform mat4 u_vp; uniform float u_zoff;
in vec3 in_pos; in float in_part;
in vec4 in_inst;   // x, z0, scale, band
in vec2 in_var;    // colour 0..3, phase
out vec3 v_n; out vec3 v_wp; out vec2 v_xz; out float v_part; out float v_r; out float v_band; out float v_col;
void main(){{
  float z = -55.0 + mod(in_inst.y + u_scroll, 110.0);
  vec2 p = vec2(in_inst.x, z);
  float s = spec(in_inst.w, 0.0);
  float open = mix(0.75, clamp(0.2 + s*1.4 + u_beat*0.3, 0.0, 1.0), clamp(u_react, 0.0, 1.0));
  float wind = sin(u_time*1.3 + p.x*0.25 + in_inst.y*0.2 + in_var.y)*0.10*(1.0 + u_level)
             + sin(u_time*2.9 + in_var.y)*0.03;
  vec3 head = vec3(wind, 1.0, 0.0);
  vec3 lp; vec3 n = vec3(0.0, 1.0, 0.0); float r = 0.0;
  if (in_part < 0.5) {{
    lp = in_pos; lp.x += wind*lp.y*lp.y; n = normalize(vec3(in_pos.x, 0.2, in_pos.z) + 1e-4);
  }} else if (in_part < 1.5) {{
    float a = in_pos.x; r = in_pos.y; float sd = in_pos.z;
    vec3 dir = vec3(cos(a), 0.0, sin(a)), perp = vec3(-sin(a), 0.0, cos(a));
    float tilt = mix(1.25, 0.18, open);
    vec3 radial = dir*cos(tilt) + vec3(0.0, sin(tilt), 0.0);
    lp = head + radial*r*0.34 + perp*sd*0.14;
    n = normalize(cross(perp, radial)); if (n.y < 0.0) n = -n;
  }} else {{
    lp = head + vec3(cos(in_pos.x)*in_pos.y*0.095, 0.025, sin(in_pos.x)*in_pos.y*0.095);
  }}
  if (in_part > 0.5) lp = head + (lp - head)*(1.0 + s*0.3*u_react);
  v_n = n; v_part = in_part; v_r = r; v_band = s; v_col = in_var.x;
  v_wp = lp*in_inst.z + vec3(p.x, world_h(p) - 0.03, z + u_zoff);
  v_xz = vec2(p.x, in_inst.y);
  gl_Position = u_vp * vec4(v_wp, 1.0);
}}
"""

FLOWER_FS = """
in vec3 v_n; in vec3 v_wp; in vec2 v_xz; in float v_part; in float v_r; in float v_band; in float v_col;
out vec4 frag;
void main(){
  vec3 n = normalize(gl_FrontFacing ? v_n : -v_n);
  vec3 pc = v_col < 0.5 ? c_mid : (v_col < 1.5 ? c_highlight : (v_col < 2.5 ? c_sun : vec3(0.95)));
  vec3 col;
  if (v_part < 0.5) col = night(c_high*0.8, n, v_wp, v_xz);
  else if (v_part < 1.5) {
    col = night(mix(pc*0.65, pc*1.05 + 0.06, v_r), n, v_wp, v_xz);
    col += pc*(0.06 + v_band*0.55*u_react)*fogk(v_wp);
  } else col = night(mix(c_sun, vec3(1.0, 0.82, 0.3), 0.6)*0.8, n, v_wp, v_xz);
  frag = vec4(col, 1.0);
}"""

BOX_VS = """#version 330
{head}
{height}
uniform mat4 u_vp; uniform float u_zoff; uniform vec3 u_part_off, u_part_scale;
in vec3 in_pos; in vec3 in_norm;
in vec4 in_inst;   // x, z0, rot, scale
out vec3 v_n; out vec3 v_wp; out vec2 v_xz;
void main(){{
  float z = -55.0 + mod(in_inst.y + u_scroll, 110.0);
  vec2 p = vec2(in_inst.x, z);
  float c = cos(in_inst.z), s = sin(in_inst.z);
  mat3 R = mat3(vec3(c,0,-s), vec3(0,1,0), vec3(s,0,c));
  v_wp = R*((in_pos*u_part_scale + u_part_off)*in_inst.w) + vec3(p.x, world_h(p), z + u_zoff);
  v_n = R*in_norm;
  v_xz = vec2(p.x, in_inst.y);
  gl_Position = u_vp * vec4(v_wp, 1.0);
}}
"""

BOX_FS = """
uniform float u_emit;
in vec3 v_n; in vec3 v_wp; in vec2 v_xz; out vec4 frag;
void main(){
  vec3 col = night(c_mid*0.12 + vec3(0.03), normalize(v_n), v_wp, v_xz);
  col += c_highlight * u_emit * (1.8 + u_beat*3.0*u_react) * exp(-0.016*length(v_wp - u_cam));
  frag = vec4(col, 1.0);
}"""

LAMP_PARTS = [((0, 0, 0), (0.14, 3.3, 0.14), 0.0),       # pole
              ((-0.6, 3.15, 0), (1.3, 0.09, 0.09), 0.0),   # arm (points toward the road)
              ((-1.2, 3.0, 0), (0.55, 0.12, 0.26), 1.0)]   # lamp head (glows)

PART_VS = """#version 330
{head}
{height}
uniform mat4 u_vp; uniform float u_zoff, u_px; uniform vec3 c_col; uniform int u_mode;
in vec4 in_w;   // x, z0, phase, size
out float v_a; out vec3 v_col;
void main(){{
  float z = -55.0 + mod(in_w.y + u_scroll, 110.0);
  float x = in_w.x, y, a;
  if (u_mode == 0) {{          // spores rising
    float rise = mod(u_time*0.35 + in_w.z*7.0, 6.0);
    x += sin(u_time*0.5 + in_w.z*5.0)*0.6;
    y = world_h(vec2(x, z)) + 0.3 + rise;
    a = (0.25 + u_high*1.6*u_react + u_beat*0.4*u_react) * smoothstep(0.0, 0.8, rise) * (1.0 - smoothstep(4.5, 6.0, rise));
  }} else {{                   // pollen drifting on the breeze
    x = mod(x + u_time*0.9 + 40.0, 80.0) - 40.0;
    y = world_h(vec2(x, z)) + 0.9 + sin(u_time*1.1 + in_w.z*6.0)*0.5 + in_w.z*1.5;
    a = 0.22 + u_mid*0.8*u_react;
  }}
  a *= smoothstep(-55.0, -35.0, z) * (1.0 - smoothstep(25.0, 40.0, z));
  vec4 c = u_vp * vec4(x, y, z + u_zoff, 1.0);
  gl_Position = c;
  v_a = a; v_col = c_col;
  gl_PointSize = in_w.w * u_px * (1.0 + u_beat*0.4*u_react) * 26.0 / max(c.w, 1.0);
}}
"""


# ---------- meshes ----------

def mushroom_mesh() -> np.ndarray:
    """(pos3, norm3, part) rows; stem 0, cap 1, gills 2. Unit-ish size, base at y=0, cap at ~1."""
    out = []
    seg = 14
    for i in range(seg):                       # stem: tapered cylinder
        a0, a1 = i / seg * math.tau, (i + 1) / seg * math.tau
        ring = []
        for a in (a0, a1):
            ca, sa = math.cos(a), math.sin(a)
            ring.append(((0.16 * ca, 0.0, 0.16 * sa), (0.11 * ca, 0.98, 0.11 * sa), (ca, 0.15, sa)))
        (b0, t0, n0), (b1, t1, n1) = ring
        for p, n in ((b0, n0), (b1, n1), (t1, n1), (b0, n0), (t1, n1), (t0, n0)):
            out.append([*p, *n, 0.0])
    rings = 6
    for i in range(seg):                       # cap: squashed dome
        for j in range(rings):
            def pt(ii, jj):
                a = ii / seg * math.tau
                ph = jj / rings * (math.pi / 2)
                x, y, z = math.cos(a) * math.cos(ph), math.sin(ph), math.sin(a) * math.cos(ph)
                n = np.array([x, y / 0.6, z])
                n /= np.linalg.norm(n)
                return (0.58 * x, 0.92 + 0.4 * y, 0.58 * z), tuple(n)
            q = [pt(i, j), pt(i + 1, j), pt(i + 1, j + 1), pt(i, j + 1)]
            for k in (0, 1, 2, 0, 2, 3):
                out.append([*q[k][0], *q[k][1], 1.0])
    for i in range(seg):                       # gills: disc under the cap
        a0, a1 = i / seg * math.tau, (i + 1) / seg * math.tau
        for p in ((0, 0.93, 0), (0.56 * math.cos(a1), 0.92, 0.56 * math.sin(a1)),
                  (0.56 * math.cos(a0), 0.92, 0.56 * math.sin(a0))):
            out.append([*p, 0, -1, 0, 2.0])
    return np.array(out, np.float32)


def flower_mesh(petals=7) -> np.ndarray:
    """(a/pos, r, side/z, part) rows: stem (part 0, real positions), petals (1: angle, radius, side), centre (2)."""
    out = []
    w = 0.025
    for (x0, z0), (x1, z1) in zip([(-w, -w), (w, -w), (w, w), (-w, w)], [(w, -w), (w, w), (-w, w), (-w, -w)]):
        for p in ((x0, 0, z0), (x1, 0, z1), (x1, 1, z1), (x0, 0, z0), (x1, 1, z1), (x0, 1, z0)):
            out.append([*p, 0.0])
    for i in range(petals):
        a = i / petals * math.tau
        for r, sd in ((0, 0), (0.45, 1), (1, 0), (0, 0), (1, 0), (0.45, -1)):
            out.append([a, r, sd, 1.0])
    seg = 8
    for i in range(seg):
        a0, a1 = i / seg * math.tau, (i + 1) / seg * math.tau
        for a, r in ((0, 0), (a0, 1), (a1, 1)):
            out.append([a, r, 0, 2.0])
    return np.array(out, np.float32)


class World:
    """GPU resources for one ground scene; built the first time that scene is shown."""

    def __init__(self, ctx, kind: str, base: dict, plane_vbo, plane_ibo, cube_buf):
        self.ctx, self.kind = ctx, kind
        head = HEAD.format(noise=base["NOISE"])
        h = HEIGHT[kind]
        fs_head = FS_HEAD.format(light=base["NIGHT_LIGHT"])
        self.ground = ctx.program(vertex_shader=GROUND_VS.format(head=head, height=h),
                                  fragment_shader=fs_head + GROUND_FS[kind])
        self.ground_vao = ctx.vertex_array(self.ground, [(plane_vbo, "2f", "in_xz")], plane_ibo,
                                           index_element_size=4)
        rng = np.random.default_rng({"mushrooms": 21, "flowers": 22, "road": 23}[kind])
        self.parts = None
        if kind == "mushrooms":
            self.prop = ctx.program(vertex_shader=MUSH_VS.format(head=head, height=h),
                                    fragment_shader=fs_head + MUSH_FS)
            n = 230
            side = rng.choice([-1, 1], n)
            x = np.clip(side * (2.6 + rng.exponential(7.0, n)), -42, 42)
            scale = np.where(rng.random(n) < 0.12, rng.uniform(2.2, 3.6, n), rng.uniform(0.5, 1.5, n))
            inst = np.stack([x, rng.uniform(0, 110, n), scale, rng.uniform(0.02, 0.6, n)], 1).astype(np.float32)
            var = np.stack([(rng.random(n) < 0.35).astype(np.float32), rng.uniform(0, 6.28, n)], 1).astype(np.float32)
            self.prop_vao = ctx.vertex_array(self.prop, [
                (ctx.buffer(mushroom_mesh().tobytes()), "3f 3f 1f", "in_pos", "in_norm", "in_part"),
                (ctx.buffer(inst.tobytes()), "4f/i", "in_inst"), (ctx.buffer(var.tobytes()), "2f/i", "in_var")])
            self.count = n
            self._particles(base, head, h, rng, 420, (-30, 30), (0.5, 1.2))
            self.part_mode = 0
        elif kind == "flowers":
            self.prop = ctx.program(vertex_shader=FLOWER_VS.format(head=head, height=h),
                                    fragment_shader=fs_head + FLOWER_FS)
            n = 1400
            x = rng.uniform(-34, 34, n)
            x = np.where(np.abs(x) < 1.2, x + np.sign(x + 1e-3) * 1.2, x)
            inst = np.stack([x, rng.uniform(0, 110, n), rng.uniform(0.75, 1.35, n),
                             rng.uniform(0.03, 0.75, n)], 1).astype(np.float32)
            var = np.stack([rng.choice([0, 1, 2, 3], n, p=[0.4, 0.3, 0.15, 0.15]).astype(np.float32),
                            rng.uniform(0, 6.28, n)], 1).astype(np.float32)
            self.prop_vao = ctx.vertex_array(self.prop, [
                (ctx.buffer(flower_mesh().tobytes()), "3f 1f", "in_pos", "in_part"),
                (ctx.buffer(inst.tobytes()), "4f/i", "in_inst"), (ctx.buffer(var.tobytes()), "2f/i", "in_var")])
            self.count = n
            self._particles(base, head, h, rng, 260, (-30, 30), (0.4, 0.9))
            self.part_mode = 1
        else:
            self.prop = ctx.program(vertex_shader=BOX_VS.format(head=head, height=h),
                                    fragment_shader=fs_head + BOX_FS)
            z0 = np.arange(0, 110, 10.0)
            left = np.stack([np.full_like(z0, -6.4), z0, np.zeros_like(z0), np.ones_like(z0)], 1)
            right = np.stack([np.full_like(z0, 6.4), z0 + 5.0, np.full_like(z0, math.pi), np.ones_like(z0)], 1)
            inst = np.vstack([left, right]).astype(np.float32)
            # left posts' arms must point to +x (toward the road): mirror by rotating pi
            inst[: len(z0), 2] = math.pi
            inst[len(z0):, 2] = 0.0
            self.prop_vao = ctx.vertex_array(self.prop, [(cube_buf, "3f 3f", "in_pos", "in_norm"),
                                                         (ctx.buffer(inst.tobytes()), "4f/i", "in_inst")])
            self.count = len(inst)

    def _particles(self, base, head, h, rng, n, xr, sr):
        self.part_prog = self.ctx.program(vertex_shader=PART_VS.format(head=head, height=h),
                                          fragment_shader=base["GLOW_FS"])
        w = np.stack([rng.uniform(*xr, n), rng.uniform(0, 110, n), rng.uniform(0, 1, n), rng.uniform(*sr, n)],
                     1).astype(np.float32)
        self.parts = self.ctx.vertex_array(self.part_prog, [(self.ctx.buffer(w.tobytes()), "4f", "in_w")])

    def render(self, setter, common: dict, props: bool, particles: bool, fbo, px: float, part_col):
        ctx = self.ctx
        setter(self.ground, **common)
        self.ground_vao.render(moderngl.TRIANGLES)
        if props:
            setter(self.prop, **common)
            if self.kind == "road":
                for off, scl, emit in LAMP_PARTS:
                    setter(self.prop, u_part_off=off, u_part_scale=scl, u_emit=emit)
                    self.prop_vao.render(moderngl.TRIANGLES, instances=self.count)
            else:
                self.prop_vao.render(moderngl.TRIANGLES, instances=self.count)
        if particles and self.parts is not None:
            ctx.enable(moderngl.BLEND | moderngl.PROGRAM_POINT_SIZE)
            ctx.blend_func = moderngl.ONE, moderngl.ONE
            fbo.depth_mask = False
            setter(self.part_prog, **common, u_px=px, c_col=part_col, u_mode=self.part_mode, u_point=1)
            self.parts.render(moderngl.POINTS)
            fbo.depth_mask = True
            ctx.disable(moderngl.BLEND)
