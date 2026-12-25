"""GPU-рендер (OpenGL 3.3 / moderngl) вида сверху на 3D-модели DayZ (.p3d) с попиксельными текстурами (.paa)."""
import json
import math
from pathlib import Path

import moderngl
import numpy as np
from PIL import Image, ImageFilter

from dzfiles import read_paa
from objects import model_index
from sprites import GREY, export_meshes, paa_avg, proc_color

PX = 6                      # пикселей спрайта на метр (чёткая разметка дорог и детали крыш)
MAX_TEX = 512               # потолок размера одной текстуры на GPU (экономим видеопамять)

VERT_SHADER = """
#version 330
in vec3 in_pos;
in vec3 in_norm;
in vec2 in_uv0;
in vec2 in_uv1;

uniform vec4 u_bounds;   // x0, x1, z0, z1
uniform vec2 u_yrange;   // y0, y1

out vec3 v_norm;
out vec2 v_uv0;
out vec2 v_uv1;

void main() {
    float nx = (in_pos.x - u_bounds.x) / (u_bounds.y - u_bounds.x) * 2.0 - 1.0;
    float ny = (in_pos.z - u_bounds.z) / (u_bounds.w - u_bounds.z) * 2.0 - 1.0;
    // выше по Y -> ближе к камере (меньше z в NDC)
    float nz = 1.0 - (in_pos.y - u_yrange.x) / max(u_yrange.y - u_yrange.x, 0.01) * 2.0;
    gl_Position = vec4(nx, ny, clamp(nz, -0.999, 0.999), 1.0);
    v_norm = in_norm;
    v_uv0 = in_uv0;
    v_uv1 = in_uv1;
}
"""

FRAG_SHADER = """
#version 330
in vec3 v_norm;
in vec2 v_uv0;
in vec2 v_uv1;

uniform int u_multi;
uniform float u_alpha_cut;
uniform vec4 u_flat_col;
uniform int u_has_tex;
uniform sampler2D u_tex0;
uniform sampler2D u_tex1;
uniform sampler2D u_tex2;
uniform sampler2D u_tex3;
uniform sampler2D u_mask;

out vec4 f_color;

void main() {
    vec4 base;
    if (u_multi == 1) {
        vec3 m = texture(u_mask, v_uv1).rgb;
        float w0 = clamp(1.0 - (m.r + m.g + m.b), 0.0, 1.0);
        float wsum = max(w0 + m.r + m.g + m.b, 0.0001);
        vec3 c0 = texture(u_tex0, v_uv0).rgb;
        vec3 c1 = texture(u_tex1, v_uv0).rgb;
        vec3 c2 = texture(u_tex2, v_uv0).rgb;
        vec3 c3 = texture(u_tex3, v_uv0).rgb;
        base = vec4((c0 * w0 + c1 * m.r + c2 * m.g + c3 * m.b) / wsum, 1.0);
    } else if (u_has_tex == 1) {
        base = texture(u_tex0, v_uv0);
    } else {
        base = u_flat_col;
    }

    if (base.a < u_alpha_cut) discard;

    vec3 n = normalize(v_norm);
    if (n.y < 0.0) n = -n;
    vec3 light = normalize(vec3(-0.45, 1.0, 0.55));
    float shade = 0.60 + 0.52 * max(dot(n, light), 0.0);
    vec3 rgb = pow(clamp(base.rgb, 0.0, 1.0), vec3(0.80)) * shade;
    f_color = vec4(clamp(rgb, 0.0, 1.0), base.a);
}
"""


class GpuTextures:
    def __init__(self, ctx, game):
        self.ctx = ctx
        self.idx = model_index(game, ".paa")
        self.cache = {}
        self.white = self._solid((128, 128, 124, 255))

    def _solid(self, rgba):
        t = self.ctx.texture((1, 1), 4, bytes(rgba))
        t.filter = (moderngl.NEAREST, moderngl.NEAREST)
        return t

    def get(self, tex):
        """→ (gl_texture, is_real_tex) — кэшируем на GPU с мипмапами."""
        key = (tex or "").lower()
        if key in self.cache:
            return self.cache[key]
        if not key:
            return self.white, False
        if key.startswith("#"):
            c = proc_color(key)
            t = self._solid(c) if c else self.white
            self.cache[key] = (t, c is not None)
            return self.cache[key]
        ref = self.idx.get(key)
        if not ref:
            self.cache[key] = (self.white, False)
            return self.cache[key]
        img = None
        data = ref[0].read(ref[1])
        for lvl in (0, 1, 2):
            try:
                im = read_paa(data, lvl)
                if im.width <= MAX_TEX and im.height <= MAX_TEX:
                    img = im
                    break
                if img is None:
                    img = im
            except Exception:
                continue
        if img is None:
            c = paa_avg(data)
            t = self._solid(c) if c else self.white
            self.cache[key] = (t, c is not None)
            return self.cache[key]
        img = img.convert("RGBA")
        if img.width > MAX_TEX or img.height > MAX_TEX:
            img = img.resize((min(img.width, MAX_TEX), min(img.height, MAX_TEX)), Image.LANCZOS)
        t = self.ctx.texture(img.size, 4, img.tobytes())
        t.build_mipmaps()
        t.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
        t.repeat_x = True
        t.repeat_y = True
        self.cache[key] = (t, True)
        return self.cache[key]

    def release(self):
        seen = set()
        for t, _ in self.cache.values():
            if id(t) not in seen and t is not self.white:
                t.release()
                seen.add(id(t))
        self.white.release()
        self.cache.clear()


class GpuRenderer:
    def __init__(self, game):
        self.ctx = moderngl.create_standalone_context()
        self.ctx.enable(moderngl.DEPTH_TEST)
        self.ctx.enable(moderngl.BLEND)
        self.ctx.blend_func = (moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA)
        self.prog = self.ctx.program(vertex_shader=VERT_SHADER, fragment_shader=FRAG_SHADER)
        for i, name in enumerate(("u_tex0", "u_tex1", "u_tex2", "u_tex3", "u_mask")):
            self.prog[name].value = i
        self.tex = GpuTextures(self.ctx, game)

    def render(self, mesh, name=""):
        """→ (RGBA спрайт, (x0, z1)) или None."""
        nl = name.lower()
        is_plant = "\\plants" in nl
        is_road = "\\roads\\" in nl or "\\rail\\" in nl
        is_wall = "\\walls\\" in nl
        is_water = "\\water\\" in nl
        keep_alpha = is_plant or is_road or is_wall or is_water

        pos = np.array(mesh["pos"], dtype="f4").reshape(-1, 3)
        tri = np.array(mesh["tri"], dtype="i4").reshape(-1, 3)
        if not len(tri):
            return None
        uv0 = np.array(mesh.get("uv") or [], dtype="f4").reshape(-1, 2)
        uv1 = np.array(mesh.get("uv1") or [], dtype="f4").reshape(-1, 2)
        if len(uv0) != len(pos):
            uv0 = np.zeros((len(pos), 2), dtype="f4")
        if len(uv1) != len(pos):
            uv1 = uv0
        mats = mesh.get("mats") or []

        # считаем нормали треугольников и границы модели
        a, b, c = pos[tri[:, 0]], pos[tri[:, 1]], pos[tri[:, 2]]
        fn = np.cross(b - a, c - a)
        ln = np.linalg.norm(fn, axis=1)
        valid = ln > 1e-6
        if not valid.any():
            return None
        fn[valid] /= ln[valid, None]

        # отбираем секции, которые рисуем
        min_ny = 0.02 if (is_plant or is_wall) else 0.15
        draws = []
        used_pts = []
        for first, count, ti, mt in mesh["sec"]:
            if count <= 0:
                continue
            sl = slice(first, first + count)
            mat = mats[mt] if 0 <= mt < len(mats) else None
            stages = [s[0] for s in mat["stages"]] if mat else []
            multi = bool(mat and mat["shader"] == 103 and len(stages) > 4 and stages[4])
            tex = ""
            if not multi:
                tex = mesh["textures"][ti] if 0 <= ti < len(mesh["textures"]) else next(
                    (s for s in stages if s.lower().endswith(("_co.paa", "_ca.paa"))), "")
                tl = tex.lower()
                if not keep_alpha and (tl.endswith("_ca.paa") or any(k in tl for k in ("alpha", "window", "glass", "decal"))):
                    continue
            ok = valid[sl] & (np.abs(fn[sl, 1]) > min_ny)
            if not ok.any():
                continue
            t = tri[sl][ok]
            n = fn[sl][ok]
            used_pts.append(pos[t.ravel()])
            draws.append((t, n, multi, stages, tex))

        if not draws:
            return None

        pts = np.concatenate(used_pts, axis=0)
        x0, x1 = float(pts[:, 0].min()) - 0.5, float(pts[:, 0].max()) + 0.5
        z0, z1 = float(pts[:, 2].min()) - 0.5, float(pts[:, 2].max()) + 0.5
        y0, y1 = float(pts[:, 1].min()) - 0.1, float(pts[:, 1].max()) + 0.1
        w, h = max(2, int(math.ceil((x1 - x0) * PX))), max(2, int(math.ceil((z1 - z0) * PX)))
        if w > 2048 or h > 2048:
            scale = 2048 / max(w, h)
            w, h = max(2, int(w * scale)), max(2, int(h * scale))

        color_tex = self.ctx.texture((w, h), 4)
        depth_rb = self.ctx.depth_renderbuffer((w, h))
        fbo = self.ctx.framebuffer(color_attachments=[color_tex], depth_attachment=depth_rb)
        fbo.use()
        self.ctx.viewport = (0, 0, w, h)
        self.ctx.clear(0.0, 0.0, 0.0, 0.0, depth=1.0)

        self.prog["u_bounds"].value = (x0, x1, z0, z1)
        self.prog["u_yrange"].value = (y0, y1)
        self.prog["u_alpha_cut"].value = 0.15 if keep_alpha else 0.5

        for t, n, multi, stages, tex in draws:
            # раскладываем по вершинам треугольников (3 вершины на треугольник с плоской нормалью)
            idx = t.ravel()
            v_pos = pos[idx]
            v_norm = np.repeat(n, 3, axis=0)
            v_uv0 = uv0[idx]
            v_uv1 = uv1[idx]
            buf = np.hstack([v_pos, v_norm, v_uv0, v_uv1]).astype("f4")
            vbo = self.ctx.buffer(buf.tobytes())
            vao = self.ctx.simple_vertex_array(self.prog, vbo, "in_pos", "in_norm", "in_uv0", "in_uv1")

            if is_water:
                self.prog["u_multi"].value = 0
                self.prog["u_has_tex"].value = 0
                self.prog["u_flat_col"].value = (0.20, 0.38, 0.50, 0.85)
            elif multi:
                self.prog["u_multi"].value = 1
                self.prog["u_has_tex"].value = 1
                for j in range(4):
                    gt, _ = self.tex.get(stages[j] if j < len(stages) else "")
                    gt.use(j)
                gm, _ = self.tex.get(stages[4])
                gm.use(4)
            else:
                self.prog["u_multi"].value = 0
                gt, real = self.tex.get(tex)
                gt.use(0)
                self.prog["u_has_tex"].value = 1 if real else 0
                self.prog["u_flat_col"].value = (GREY[0] / 255.0, GREY[1] / 255.0, GREY[2] / 255.0, 1.0)

            vao.render(moderngl.TRIANGLES)
            vao.release()
            vbo.release()

        raw = fbo.read(components=4)
        fbo.release()
        color_tex.release()
        depth_rb.release()

        # OpenGL читает снизу вверх — переворачиваем по вертикали (z1 вверху, z0 внизу)
        im = Image.frombytes("RGBA", (w, h), raw).transpose(Image.FLIP_TOP_BOTTOM)
        if not (is_road or is_plant or is_water):
            alpha = im.getchannel("A")
            inner = alpha.filter(ImageFilter.MinFilter(3))
            ring = np.clip(np.asarray(alpha, "i2") - np.asarray(inner, "i2"), 0, 255) * 2 // 5
            im.paste((36, 34, 30, 255), (0, 0), Image.fromarray(ring.astype("u1")))
        return im, (x0, z1)

    def close(self):
        self.tex.release()
        self.prog.release()
        self.ctx.release()


def build(models, idx, game, cache):
    """GPU-спрайты для моделей (с кэшем PNG на диске) → {имя: (RGBA, x0, z1)}."""
    cache = Path(cache)
    cache.mkdir(parents=True, exist_ok=True)
    meta_file = cache / "meta.json"
    meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.exists() else {}
    todo = [m for m in models if m not in meta]
    if todo:
        print(f"  GPU-спрайты: {len(todo)} новых моделей из {len(models)}", flush=True)
        meshes = export_meshes(todo, idx, cache / "work")
        ren = GpuRenderer(game)
        try:
            for name in todo:
                r = ren.render(meshes[name], name) if name in meshes else None
                if r is None:
                    meta[name] = None
                    continue
                fn = f"s{len(meta)}.png"
                r[0].save(cache / fn)
                meta[name] = [fn, float(r[1][0]), float(r[1][1])]
        finally:
            ren.close()
        meta_file.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    out = {}
    for name in models:
        m = meta.get(name)
        if m:
            out[name] = (Image.open(cache / m[0]).convert("RGBA"), m[1], m[2])
    return out
