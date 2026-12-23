"""3D speaker stacks for the Speaker Stacks and Stage looks (scenes/speaker_stacks.glb).

The model: two stacks (Stack_Boom, Stack_Loud), each a cabinet body, separate cones facing +Z, and an "Ink"
outline shell (an inverted hull), plus a festoon of bulbs strung between them. Flat colours, no textures.
Each cone pushes out with its own frequency band (by size: subs with the bass, small drivers with the highs),
subs buzz on heavy bass, the stacks hop on the beat, the bulbs chase and the neon trims flash.
The stacks are placed where the 2D drawings stand (same layout maths as speakers.py), so performers, the Stage
layout and every frame shape work unchanged. A small GLB reader: no extra dependency.
"""
from __future__ import annotations

import json
import math
import struct
from pathlib import Path

import moderngl
import numpy as np

MODEL = Path(__file__).resolve().parent / "scenes" / "speaker_stacks.glb"
MODEL_H = 9.0            # model units from the floor to the top of a stack
MODEL_W = 6.75           # and across one stack (the drawing's 0.75 aspect)

VS = """#version 330
uniform mat4 u_mvp, u_model;
uniform float u_ink_push;          // ink shells: a hair outwards so the outline stays visible
in vec3 in_pos; in vec3 in_nrm;
out vec3 v_n; out vec3 v_w;
void main(){
    vec3 p = in_pos + in_nrm * u_ink_push;
    vec4 w = u_model * vec4(p, 1.0);
    v_w = w.xyz;
    v_n = normalize(mat3(u_model) * in_nrm);
    gl_Position = u_mvp * vec4(p, 1.0);
}
"""
FS = """#version 330
uniform vec3 u_col, u_emit, c_key, c_rim, c_fill;
uniform float u_ink, u_glow, u_chase, u_time, u_bulb;
in vec3 v_n; in vec3 v_w; out vec4 frag;
void main(){
    if (u_ink > 0.5){ frag = vec4(u_col, 1.0); return; }
    vec3 n = normalize(gl_FrontFacing ? v_n : -v_n);
    vec3 L = normalize(vec3(-0.45, 0.6, 0.65));
    float d = max(dot(n, L), 0.0);
    float band = d > 0.62 ? 1.0 : (d > 0.25 ? 0.68 : 0.42);          // comic-book banded light
    float rim = pow(1.0 - max(n.z, 0.0), 3.0);
    vec3 col = u_col * (c_fill + c_key * band) + c_rim * rim * 0.35;
    float e = u_glow;
    if (u_bulb > 0.5){                                                  // bulbs chase along the festoon
        e *= 0.35 + 0.65 * smoothstep(0.2, 1.0, 0.5 + 0.5 * sin(v_w.x * 2.6 - u_chase));
    }
    frag = vec4(col + u_emit * e, 1.0);
}
"""


def _quat_mat(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w), 0],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w), 0],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y), 0],
                     [0, 0, 0, 1]], np.float64)


def _trs(n: dict) -> np.ndarray:
    m = np.eye(4)
    if "matrix" in n:
        return np.array(n["matrix"], np.float64).reshape(4, 4).T
    t = n.get("translation", [0, 0, 0])
    r = n.get("rotation", [0, 0, 0, 1])
    s = n.get("scale", [1, 1, 1])
    m = _quat_mat(r) @ np.diag([s[0], s[1], s[2], 1.0])
    m[:3, 3] = t
    return m


def translate(x, y, z):
    m = np.eye(4)
    m[:3, 3] = (x, y, z)
    return m


def scale(x, y=None, z=None):
    return np.diag([x, x if y is None else y, x if z is None else z, 1.0])


def rot_y(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s, 0], [0, 1, 0, 0], [-s, 0, c, 0], [0, 0, 0, 1]], np.float64)


def rot_z(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0, 0], [s, c, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]], np.float64)


def read_glb(path: Path) -> dict:
    """{nodes: [{name, matrix, children, prims: [(pos, nrm, idx, material)]}], roots, materials}"""
    data = path.read_bytes()
    magic, _ver, _length = struct.unpack_from("<III", data, 0)
    if magic != 0x46546C67:
        raise ValueError("not a GLB file")
    off, js, blob = 12, None, b""
    while off < len(data):
        clen, ctype = struct.unpack_from("<II", data, off)
        chunk = data[off + 8:off + 8 + clen]
        if ctype == 0x4E4F534A:
            js = json.loads(chunk)
        elif ctype == 0x004E4942:
            blob = chunk
        off += 8 + clen
    comp = {5126: np.float32, 5125: np.uint32, 5123: np.uint16, 5121: np.uint8}
    ncomp = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}

    def acc(i):
        a = js["accessors"][i]
        bv = js["bufferViews"][a["bufferView"]]
        dt = np.dtype(comp[a["componentType"]])
        n = ncomp[a["type"]]
        start = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        stride = bv.get("byteStride", n * dt.itemsize)
        raw = np.frombuffer(blob, np.uint8, count=stride * (a["count"] - 1) + n * dt.itemsize, offset=start)
        if stride == n * dt.itemsize:
            return np.frombuffer(raw.tobytes(), dt).reshape(a["count"], n)
        rows = np.lib.stride_tricks.as_strided(raw, (a["count"], n * dt.itemsize), (stride, 1))
        return np.frombuffer(np.ascontiguousarray(rows).tobytes(), dt).reshape(a["count"], n)

    mats = []
    for m in js.get("materials", []):
        pbr = m.get("pbrMetallicRoughness", {})
        mats.append({"name": m.get("name", ""), "color": pbr.get("baseColorFactor", [0.8, 0.8, 0.8, 1])[:3],
                     "emit": m.get("emissiveFactor", [0, 0, 0])})
    nodes = []
    for n in js["nodes"]:
        prims = []
        if "mesh" in n:
            for p in js["meshes"][n["mesh"]]["primitives"]:
                pos = acc(p["attributes"]["POSITION"]).astype(np.float32)
                nrm = acc(p["attributes"]["NORMAL"]).astype(np.float32) if "NORMAL" in p["attributes"] else np.zeros_like(pos)
                idx = acc(p["indices"]).astype(np.uint32).ravel() if "indices" in p else np.arange(len(pos), dtype=np.uint32)
                prims.append((pos, nrm, idx, p.get("material", 0)))
        nodes.append({"name": n.get("name", ""), "matrix": _trs(n), "children": n.get("children", []), "prims": prims})
    roots = js["scenes"][js.get("scene", 0)]["nodes"]
    return {"nodes": nodes, "roots": roots, "materials": mats}


class StackModel:
    """GPU copy of the model and its per-frame animation."""

    def __init__(self, ctx: moderngl.Context, path: Path = MODEL):
        self.ctx = ctx
        self.prog = ctx.program(vertex_shader=VS, fragment_shader=FS)
        g = read_glb(path)
        self.mats = g["materials"]
        self.parts = {}            # node name -> {"matrix", "draws": [(vao, material, is_ink)], "radius", "band"}
        self.group_rot = {}        # the stacks are turned a little inwards in the model: keep that
        self._bufs = []
        for root in g["roots"]:
            self._add(g, root, np.eye(4), None)
        cones = [p for p in self.parts.values() if p.get("radius")]
        for c in cones:            # driver size -> frequency band
            r = c["radius"]
            c["band"] = 0 if r >= 0.6 else (1 if r >= 0.4 else (2 if r >= 0.3 else 3))

    def _add(self, g, i, parent_m, group):
        n = g["nodes"][i]
        name = n["name"]
        if name.startswith("Stack_") or name == "Festoon_Lights":
            group = name
            self.group_rot[name] = np.eye(4) if name == "Festoon_Lights" else _quat_only(n["matrix"])
            m_here = np.eye(4)                                     # we place the groups ourselves
        else:
            m_here = n["matrix"]
        draws = []
        lo = np.full(3, 1e9)
        hi = -lo
        for pos, nrm, idx, mi in n["prims"]:
            vbo = self.ctx.buffer(np.hstack([pos, nrm]).astype("f4").tobytes())
            ibo = self.ctx.buffer(idx.astype("u4").tobytes())
            vao = self.ctx.vertex_array(self.prog, [(vbo, "3f 3f", "in_pos", "in_nrm")], ibo)
            self._bufs += [vbo, ibo, vao]
            draws.append((vao, mi, name.startswith("Ink")))
            lo, hi = np.minimum(lo, pos.min(0)), np.maximum(hi, pos.max(0))
        if draws:
            part = {"matrix": m_here, "draws": draws, "group": group}
            if name.startswith("Cone_"):
                part["radius"] = float((hi[0] - lo[0]) / 2)
            self.parts[name] = part
        for c in n["children"]:
            self._add(g, c, m_here, group)

    def release(self):
        for b in self._bufs:
            b.release()
        self.prog.release()

    def render(self, proj_view: np.ndarray, groups: dict, env: tuple, t: float, react: float, kick: float,
               beat: float, level: float, cols: dict, neon: tuple):
        """groups: {"Stack_Boom": world matrix, "Stack_Loud": ..., "Festoon_Lights": ... or None}."""
        ctx = self.ctx
        bass, lowmid, mid, high = env
        p = self.prog
        U = _Uniforms(p)
        U["c_key"] = cols["key"]
        U["c_fill"] = cols["fill"]
        U["c_rim"] = cols["rim"]
        U["u_chase"] = t * 3.0 + level * 2.0
        ctx.enable(moderngl.DEPTH_TEST)
        for name, part in self.parts.items():
            gm = groups.get(part["group"])
            if gm is None:
                continue
            local = part["matrix"]
            if part.get("radius"):
                e = (bass, lowmid, mid, high)[part["band"]]
                r = part["radius"]
                push = r * 0.32 * e * react
                if part["band"] == 0:                                    # subs buzz on heavy bass
                    push += r * 0.05 * react * bass * bass * math.sin(t * 2 * math.pi * 23.0 + r * 9.0)
                local = local @ translate(0, 0, push) @ scale(1.0 + 0.04 * e * react, 1.0 + 0.04 * e * react,
                                                              1.0 + 0.9 * e * react)
            model = gm @ self.group_rot.get(part["group"], np.eye(4)) @ local
            mvp = (proj_view @ model).astype("f4").T.tobytes()
            U.write("u_mvp", mvp)
            U.write("u_model", model.astype("f4").T.tobytes())
            for vao, mi, ink in part["draws"]:
                mat = self.mats[mi] if mi < len(self.mats) else {"name": "", "color": [0.7] * 3, "emit": [0] * 3}
                col = list(mat["color"])
                emit = list(mat["emit"])
                nm = mat["name"]
                glow = 0.0
                if nm == "NeonCyan":
                    col = emit = list(neon[0]); glow = 0.35 + 0.9 * high + 0.5 * beat
                elif nm == "NeonPink":
                    col = emit = list(neon[1]); glow = 0.35 + 0.9 * beat + 0.4 * mid
                elif nm == "NeonLime":
                    glow = 0.3 + 0.8 * lowmid
                elif nm == "Bulb":
                    glow = 0.45 + 1.0 * level
                elif any(emit):
                    glow = 0.4
                U["u_col"] = tuple(col)
                U["u_emit"] = tuple(emit)
                U["u_glow"] = glow
                U["u_bulb"] = 1.0 if nm == "Bulb" else 0.0
                U["u_ink"] = 1.0 if ink else 0.0
                U["u_ink_push"] = 0.004 if ink else 0.0
                if ink:      # outline shell: show only its inside (the faces pointing away from us)
                    ctx.enable(moderngl.CULL_FACE)
                    ctx.front_face = "ccw"
                    ctx.cull_face = "back"
                else:
                    ctx.disable(moderngl.CULL_FACE)
                vao.render(moderngl.TRIANGLES)
        ctx.disable(moderngl.CULL_FACE)
        ctx.cull_face = "back"


def _quat_only(m: np.ndarray) -> np.ndarray:
    """Keep a group's rotation (the stacks are turned a little inwards), drop its position (we place it)."""
    r = m.copy()
    r[:3, 3] = 0
    return r


class _Uniforms:
    """Set uniforms, skipping ones the shader compiler optimised away."""

    def __init__(self, prog):
        self.p = prog
        self.have = set(prog)

    def __setitem__(self, k, v):
        if k in self.have:
            self.p[k].value = v

    def write(self, k, data):
        if k in self.have:
            self.p[k].write(data)


def stack_geo(stage: bool, zoom: float, fa: float, side: float) -> tuple[float, float, float, float]:
    """Same layout as geo() in speakers.py: (height, width, centre x, floor line) in the design square."""
    if stage:
        H = 0.46 * zoom; W = H * 0.75; floor_y = 0.615 + 0.006
        cx = 0.5 + side * (0.26 + 0.5 * W * 0.9)
    else:
        H = 0.80 * zoom; W = H * 0.75; floor_y = 0.965
        cx = 0.5 + side * (0.055 + 0.5 * W * 0.92)
    cx += side * (fa - 1.0) * 0.5 * 0.92
    return H, W, cx, floor_y


def layout(stage: bool, zoom: float, w: int, h: int, beat: float, kick: float, t: float, sway: float,
           fov: float = 30.0, dist: float = 30.0) -> tuple[dict, np.ndarray, np.ndarray]:
    """World matrices for the two stacks and the festoon, placed where the drawings stand, plus the projection and
    view (a slow drift around that spot, so the stacks show their depth)."""
    U = min(w, h)
    fa, fh = w / U, h / U
    half_h = dist * math.tan(math.radians(fov) / 2)
    half_w = half_h * w / h

    def world(px, py):          # design-square point -> world point on the z = 0 plane
        X = w / 2 + (px - 0.5) * U
        Y = h - (1.0 - py) * U
        return (X / w * 2 - 1) * half_w, (1 - Y / h * 2) * half_h

    groups, bases = {}, []
    hop = 1.0 + 0.014 * beat * kick
    for side, name in ((-1.0, "Stack_Boom"), (1.0, "Stack_Loud")):
        H, W, cx, floor_y = stack_geo(stage, zoom, fa, side)
        bx, by = world(cx, floor_y)
        s = (H * U / h * 2 * half_h) / MODEL_H
        lean = math.sin(t * 0.9 + side) * 0.012 * sway
        groups[name] = translate(bx, by, 0) @ rot_z(lean) @ scale(s * hop, s * hop, s)
        bases.append((bx, by, s))
    (lx, ly, s), (rx, _ry, _s) = bases
    sep = rx - lx
    groups["Festoon_Lights"] = translate((lx + rx) / 2, ly, 0) @ scale(sep / 8.2, s, s)
    drift = sway
    eye = np.array([math.sin(t * 0.21) * 1.6 * drift, math.sin(t * 0.13) * 0.5 * drift, dist])
    target = np.array([eye[0] * 0.55, eye[1] * 0.4, 0.0])
    return groups, _persp(fov, w / h, 0.5, 200.0), _look(eye, target)


def _persp(fov, a, n, f):
    t = 1 / math.tan(math.radians(fov) / 2)
    return np.array([[t / a, 0, 0, 0], [0, t, 0, 0], [0, 0, (f + n) / (n - f), 2 * f * n / (n - f)], [0, 0, -1, 0]])


def _look(eye, tgt):
    f = np.asarray(tgt, float) - eye
    f /= np.linalg.norm(f)
    r = np.cross(f, [0, 1, 0])
    r /= np.linalg.norm(r)
    u = np.cross(r, f)
    m = np.eye(4)
    m[0, :3], m[1, :3], m[2, :3] = r, u, -f
    m[:3, 3] = -m[:3, :3] @ eye
    return m
