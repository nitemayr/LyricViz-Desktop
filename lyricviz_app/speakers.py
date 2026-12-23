"""Speaker Stacks scene: the line drawing of a PA stack, twice (left and mirrored right),
with every cone pumping to its own frequency band and the horns flashing with the highs."""
from __future__ import annotations

from pathlib import Path

import moderngl
import numpy as np
from PySide6.QtGui import QImage

ART = Path(__file__).resolve().parent / "scenes" / "speaker_stack.png"
ART_W, ART_H = 864, 1152

# drivers in art pixels: (cx, cy, rx, ry, band)  band 0 bass, 1 low-mid, 2 mid, 3 high
CONES = [
    (298, 948, 86, 88, 0), (505, 950, 56, 60, 0), (636, 950, 50, 54, 0), (741, 948, 30, 50, 0),   # subs
    (295, 740, 80, 82, 0), (500, 740, 58, 58, 0), (623, 742, 46, 50, 0), (727, 745, 24, 50, 0),   # grille subs
    (283, 466, 43, 44, 1), (285, 578, 45, 45, 1), (493, 470, 45, 45, 1), (495, 580, 42, 42, 1),   # mids
    (590, 480, 36, 38, 1), (590, 585, 37, 38, 1), (173, 510, 22, 27, 1), (178, 595, 22, 27, 1),
    (716, 548, 18, 28, 1), (712, 625, 17, 26, 1),
    (272, 275, 20, 21, 2), (272, 328, 18, 19, 2), (330, 265, 22, 22, 2), (335, 315, 20, 20, 2),   # top cluster
    (390, 255, 22, 22, 2), (393, 305, 20, 20, 2), (210, 315, 15, 16, 2), (213, 352, 14, 15, 2),
]
HORNS = [  # (x0, y0, x1, y1): high-frequency horns and the line array
    (240, 140, 420, 230), (232, 375, 310, 450), (460, 365, 540, 430), (560, 390, 625, 440),
    (145, 420, 200, 470), (145, 215, 232, 290), (640, 230, 720, 310), (465, 130, 615, 340),
]

FS = """#version 330
uniform sampler2D u_art;
uniform vec4 u_cone[32]; uniform float u_cband[32]; uniform int u_ncone;
uniform vec4 u_horn[12]; uniform int u_nhorn;
uniform vec4 u_band;            // bass, lowmid, mid, high
uniform float u_react, u_beat, u_level, u_time, u_bg, u_kick, u_sway, u_zoom, u_travel;
uniform float u_lights, u_rings, u_aspect, u_lod, u_stage, u_fa, u_fh, u_draw2d;   // frame width, height / shorter side
uniform vec3 c_top, c_horizon, c_body, c_line, c_beam, c_ring, c_glow;
in vec2 v_uv; out vec4 frag;

float hash(vec2 p){ return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }

// stack placement: art space (pixels, y down) <- frame space (0..1, y down)
const float STAGE_BACK = 0.615, HORIZON = 0.30;
// where a stack stands: height, width, centre x, floor line. Stage look: smaller, at the back corners
void geo(float side, out float H, out float W, out float cx, out float floor_y){
    if (u_stage > 0.5){
        H = 0.46 * u_zoom; W = H * u_aspect; floor_y = STAGE_BACK + 0.006;
        cx = 0.5 + side * (0.26 + 0.5 * W * 0.9);
    } else {
        H = 0.80 * u_zoom; W = H * u_aspect; floor_y = 0.965;
        cx = 0.5 + side * (0.055 + 0.5 * W * 0.92);
    }
    cx += side * (u_fa - 1.0) * 0.5 * 0.92;      // widescreen: the stacks move out towards the edges
}

vec2 to_art(vec2 p, float side, out float inside){
    float H, W, cx, floor_y;
    geo(side, H, W, cx, floor_y);
    float bounce = 1.0 + 0.014 * u_beat * u_kick;
    vec2 q = p - vec2(cx, floor_y);
    q.x -= sin(u_time * 0.9) * 0.002 * u_sway * (floor_y - p.y);      // a slight lean
    q /= bounce;
    vec2 a = vec2(q.x / W + 0.5, 1.0 + q.y / H);                       // 0..1 in the art
    if (side > 0.0) a.x = 1.0 - a.x;                                    // mirrored copy on the right
    inside = step(0.002, a.x) * step(a.x, 0.998) * step(0.002, a.y) * step(a.y, 0.998);
    return a * vec2(864.0, 1152.0);
}

vec4 stack(vec2 p, float side, out float glow){
    float inside;
    vec2 a = to_art(p, side, inside);
    glow = 0.0;
    if (inside < 0.5 || u_draw2d < 0.5) return vec4(0.0);      // 3D stacks are drawn over this instead
    vec2 s = a;
    for (int i = 0; i < u_ncone; i++){
        vec4 c = u_cone[i];
        vec2 d = (a - c.xy) / c.zw;
        float q = dot(d, d);
        if (q < 1.0){
            int b = int(u_cband[i]);
            float e = u_band[b];
            float k = 0.16 * e * u_react;
            s = c.xy + (a - c.xy) * (1.0 - k * (1.0 - q));             // cone pushes out: magnify the middle
            glow = max(glow, e * u_react * (1.0 - q) * 1.2);
        }
    }
    for (int i = 0; i < u_nhorn; i++){
        vec4 h = u_horn[i];
        if (a.x > h.x && a.x < h.z && a.y > h.y && a.y < h.w) glow = max(glow, u_band.w * u_react * 0.9);
    }
    return textureLod(u_art, s / vec2(864.0, 1152.0), u_lod);   // explicit LOD: no seams at the stack edges
}

void main(){
    // the design square is 0..1 on the frame's shorter side. Widescreen extends x past 0..1 on both sides;
    // vertical keeps the floor on the bottom edge and extends upwards (p.y < 0 is the extra sky)
    vec2 p = vec2((v_uv.x - 0.5) * u_fa + 0.5, 1.0 - v_uv.y * u_fh);
    float TOP = 1.0 - u_fh;                       // p.y at the top edge of the frame
    // backdrop: gradient, haze and stage light beams
    vec3 col = mix(c_top, c_horizon, smoothstep(TOP, 1.0, p.y));
    float lv = 0.35 + 0.65 * u_level * u_bg + 0.4 * u_beat * u_bg;
    // Stage look: lighting truss across the top with lamps that flash on the beat
    if (u_stage > 0.5){
        float ty = TOP + 0.055;                  // the truss hangs from the top of the frame
        float bar = smoothstep(0.004, 0.0, abs(p.y - (ty - 0.018))) + smoothstep(0.004, 0.0, abs(p.y - (ty + 0.018)));
        float zx = fract(p.x * 28.0 + 28.0);
        float zig = smoothstep(0.004, 0.0, abs((p.y - ty + 0.018) / 0.036 - abs(zx * 2.0 - 1.0)) * 0.036)
                    * step(abs(p.y - ty), 0.018);
        col = mix(col, c_line * 0.45, clamp(bar + zig * 0.8, 0.0, 1.0));
        for (int i = 0; i < 6; i++){
            vec2 lp = vec2(0.5 + (0.1 + float(i) * 0.16 - 0.5) * u_fa, ty + 0.034);
            float d = length((p - lp) * vec2(1.0, 1.1));
            float on = 0.45 + 0.55 * (mod(float(i), 2.0) < 1.0 ? u_beat : u_band.z) * u_bg;
            col = mix(col, c_line * 0.3, smoothstep(0.016, 0.012, d));
            col += c_beam * smoothstep(0.011, 0.0, d) * (0.8 + 1.6 * on) + c_beam * exp(-d * 30.0) * 0.25 * on;
        }
    }
    if (u_lights > 0.5){
        for (int i = 0; i < 4; i++){
            float fi = float(i);
            vec2 o = u_stage > 0.5 ? vec2(0.1 + (fi + 0.5) * 0.2, TOP + 0.09) : vec2(0.2 + fi * 0.2, TOP - 0.05);
            o.x = 0.5 + (o.x - 0.5) * u_fa;
            float ang = sin(u_time * (0.35 + fi * 0.07) + fi * 1.7) * 0.45;
            vec2 dir = vec2(sin(ang), cos(ang));
            vec2 r = p - o;
            float along = dot(r, dir);
            float off = abs(r.x * dir.y - r.y * dir.x);
            float w = 0.02 + along * 0.12;
            float beam = smoothstep(w, 0.0, off) * smoothstep(0.0, 0.1, along) * exp(-along * 0.9);
            col += c_beam * beam * 0.35 * lv;
        }
    }
    // Stage look: wooden floor in perspective, a sheen that brightens with the music, and a front edge
    if (u_stage > 0.5 && p.y > STAGE_BACK){
        float dy = p.y - HORIZON;
        float u = (p.x - 0.5) / dy;                         // across the boards
        float z = 1.0 / dy;                                  // into the stage
        vec3 base = mix(c_body, c_horizon, 0.45) * 1.25 + vec3(0.008);
        float pu = u * 9.0, qu = fract(pu), eu = min(qu, 1.0 - qu);
        float plank = 1.0 - smoothstep(0.0, fwidth(pu) * 1.2 + 0.002, eu);                 // board edges
        float pz = z * 1.3 + floor(pu) * 0.37, qz = fract(pz), ez = min(qz, 1.0 - qz);
        float joint = (1.0 - smoothstep(0.0, fwidth(pz) * 1.2 + 0.002, ez)) * 0.6;          // board ends
        float grain = 0.92 + 0.08 * sin(pu * 37.0 + floor(pz) * 5.1);
        vec3 fl = mix(base * grain, mix(base, c_line, 0.3), clamp(plank + joint, 0.0, 1.0) * 0.7);
        float sheen = exp(-pow((p.x - 0.5) * 2.4, 2.0)) * smoothstep(STAGE_BACK, 1.0, p.y);
        fl += c_glow * sheen * (0.05 + 0.22 * u_level * u_bg);
        fl += c_beam * sheen * 0.08 * lv * u_lights;
        float back = smoothstep(STAGE_BACK, STAGE_BACK + 0.004, p.y);
        col = mix(col, fl, back);
        col = mix(col, c_line * 0.55, smoothstep(0.003, 0.0, abs(p.y - STAGE_BACK)));   // back edge of the stage
    }
    col += c_glow * smoothstep(0.75, 1.0, p.y) * (0.08 + 0.25 * u_band.x * u_bg) * (u_stage > 0.5 ? 0.5 : 1.0);   // floor haze
    // sound rings rolling out from the big subs
    float rings = 0.0;
    if (u_rings > 0.5){
        for (int sdx = 0; sdx < 2; sdx++){
            float side = sdx == 0 ? -1.0 : 1.0;
            float H, W, cx, floor_y;
            geo(side, H, W, cx, floor_y);
            vec2 src = vec2(cx - side * (298.0 / 864.0 - 0.5) * W, floor_y - H * (1.0 - 948.0 / 1152.0));
            float dist = length((p - src) * vec2(1.0, 1.2));
            for (int i = 0; i < 4; i++){
                float rr = fract(u_travel * 0.35 + float(i) * 0.25);
                float ring = exp(-pow((dist - rr * 0.75) / 0.004, 2.0)) * (1.0 - rr) * (1.0 - rr);
                rings += ring;
            }
        }
        col += c_ring * rings * (0.1 + 0.55 * u_level) * u_bg;
    }
    // the two stacks
    float g1, g2;
    vec4 L = stack(p, -1.0, g1);
    vec4 R = stack(p, 1.0, g2);
    for (int sdx = 0; sdx < 2; sdx++){
        vec4 t = sdx == 0 ? L : R;
        float g = sdx == 0 ? g1 : g2;
        if (t.a <= 0.001) continue;
        float lum = dot(t.rgb, vec3(0.299, 0.587, 0.114));
        float ink = smoothstep(0.32, 0.92, 1.0 - lum);
        vec3 lines = c_line * (0.62 + 1.9 * g + 0.2 * u_beat * u_bg);
        vec3 body = c_body * (1.0 + 0.6 * g);
        vec3 s = mix(body, lines, ink);
        col = mix(col, s, t.a);
    }
    float n = hash(floor(p * 900.0) + floor(u_time * 24.0));
    col *= 0.985 + 0.03 * n;
    frag = vec4(col, 1.0);
}
"""


class SpeakerScene:
    def __init__(self, ctx: moderngl.Context, fs_vs: str, fs_buf):
        self.ctx = ctx
        self.prog = ctx.program(vertex_shader=fs_vs, fragment_shader=FS)
        self.vao = ctx.vertex_array(self.prog, [(fs_buf, "2f", "in_pos")])
        img = QImage(str(ART)).convertToFormat(QImage.Format_RGBA8888)
        w, h = img.width(), img.height()
        data = bytes(img.constBits())[: w * h * 4]
        self.tex = ctx.texture((w, h), 4, data)
        self.tex.build_mipmaps()
        self.tex.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
        self.tex.repeat_x = self.tex.repeat_y = False
        sx, sy = w / ART_W, h / ART_H
        cones = np.zeros((32, 4), np.float32)
        bands = np.zeros(32, np.float32)
        for i, (cx, cy, rx, ry, b) in enumerate(CONES):
            cones[i] = (cx * sx, cy * sy, rx * sx, ry * sy)
            bands[i] = b
        horns = np.zeros((12, 4), np.float32)
        for i, hr in enumerate(HORNS):
            horns[i] = (hr[0] * sx, hr[1] * sy, hr[2] * sx, hr[3] * sy)
        p = self.prog
        p["u_cone"].write(cones.tobytes())
        p["u_cband"].write(bands.tobytes())
        p["u_ncone"].value = len(CONES)
        p["u_horn"].write(horns.tobytes())
        p["u_nhorn"].value = len(HORNS)
        p["u_aspect"].value = w / h
        p["u_art"].value = 3

    def render(self, setter, vals: dict, size: int):
        self.tex.use(3)
        H = (0.46 if vals.get("u_stage", 0.0) > 0.5 else 0.80) * vals.get("u_zoom", 1.0)
        self.prog["u_lod"].value = max(0.0, float(np.log2(self.tex.height / (H * size))))
        setter(self.prog, **vals)
        self.vao.render(moderngl.TRIANGLES)

    def release(self):
        self.tex.release()
