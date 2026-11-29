"""两种渲染方式（程序生成的角色 / FBX 角色）共用的部分：
渲染设置、正交相机、卡通材质、描边、调色板对齐、精灵图打包。
只能在 Blender 里运行（依赖 bpy）。
"""
import json
import math
import os
import struct
import zlib

import bpy
import numpy as np
from mathutils import Vector

import character as C


# ---------------------------------------------------------------- 颜色

def hex_rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def srgb_to_linear(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_linear(h):
    return tuple(srgb_to_linear(c) for c in hex_rgb(h)) + (1.0,)


# ---------------------------------------------------------------- 场景与相机

def clear_scene():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)


def setup_render(sc):
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 1
    sc.cycles.use_denoising = False
    sc.cycles.filter_width = 0.01          # 每个像素只采样中心点 → 边缘是干净的锯齿，不会糊
    sc.cycles.max_bounces = 0
    sc.cycles.seed = 0
    sc.render.film_transparent = True
    sc.render.dither_intensity = 0.0
    sc.render.resolution_x = C.CANVAS_W
    sc.render.resolution_y = C.CANVAS_H
    sc.render.resolution_percentage = 100
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.look = "None"
    sc.view_settings.exposure = 0
    sc.view_settings.gamma = 1
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.render.image_settings.color_depth = "8"


def setup_camera(sc, ppu=1.0):
    """正交相机从 -Y 方向看（屏幕右 = +X，屏幕上 = +Z）。ppu = 每个世界单位多少像素。
    世界原点（脚底中心）落在画布的 ORIGIN 像素上。"""
    cam = bpy.data.objects.get("cam")
    if cam is None:
        cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
        sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = C.CANVAS_W / ppu
    cam.data.clip_start = 1 / ppu
    cam.data.clip_end = 2000 / ppu
    cx = (C.CANVAS_W / 2 - C.ORIGIN[0]) / ppu
    cz = (C.ORIGIN[1] - C.CANVAS_H / 2) / ppu
    cam.location = (cx, -500 / ppu, cz)
    cam.rotation_euler = (math.radians(90), 0, 0)
    return cam


def _toon_ramp(nt, tones):
    """法线和光照方向的点积 → 三档常量（tones = [亮, 中, 暗]，颜色或灰度）"""
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    dot = nt.nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    dot.inputs[1].default_value = Vector(C.LIGHT).normalized()
    rng = nt.nodes.new("ShaderNodeMapRange")
    rng.inputs[1].default_value = -1
    rng.inputs[2].default_value = 1
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    r = ramp.color_ramp
    r.interpolation = "CONSTANT"
    r.elements[0].position = 0.0
    r.elements[0].color = tones[2]
    r.elements[1].position = 0.45
    r.elements[1].color = tones[1]
    r.elements.new(0.72).color = tones[0]
    nt.links.new(geo.outputs["Normal"], dot.inputs[0])
    nt.links.new(dot.outputs["Value"], rng.inputs[0])
    nt.links.new(rng.outputs[0], ramp.inputs[0])
    return ramp


def toon_material(name, tones_hex):
    """卡通材质：亮/中/暗三档固定颜色（自发光，不受灯光影响）"""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    ramp = _toon_ramp(nt, [hex_linear(t) for t in tones_hex[:3]])
    em = nt.nodes.new("ShaderNodeEmission")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(ramp.outputs[0], em.inputs[0])
    nt.links.new(em.outputs[0], out.inputs[0])
    return m


def toon_from_material(src, levels=(1.25, 1.0, 0.65)):
    """把导入模型的材质换成卡通材质：保留原来的底色（颜色或贴图），亮度只分三档"""
    m = bpy.data.materials.new("toon_" + src.name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    base_color = (0.8, 0.8, 0.8, 1.0)
    image = None
    if src.use_nodes:
        bsdf = next((n for n in src.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is not None:
            inp = bsdf.inputs["Base Color"]
            if inp.is_linked and inp.links[0].from_node.type == "TEX_IMAGE":
                image = inp.links[0].from_node.image
            else:
                base_color = tuple(inp.default_value)
    else:
        base_color = tuple(src.diffuse_color)
    ramp = _toon_ramp(nt, [(v, v, v, 1.0) for v in levels])
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0
    if image is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = image
        tex.interpolation = "Closest"
        nt.links.new(tex.outputs["Color"], mix.inputs["A"])
    else:
        mix.inputs["A"].default_value = base_color
    nt.links.new(ramp.outputs[0], mix.inputs["B"])
    em = nt.nodes.new("ShaderNodeEmission")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(mix.outputs["Result"], em.inputs[0])
    nt.links.new(em.outputs[0], out.inputs[0])
    return m


def flat_material(name, rgb):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs[0].default_value = tuple(rgb) + (1.0,)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(em.outputs[0], out.inputs[0])
    return m


def attribute_material(name, attr):
    """读顶点上的颜色属性并原样自发光（用来渲染“部位编号图”）"""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    a = nt.nodes.new("ShaderNodeAttribute")
    a.attribute_name = attr
    em = nt.nodes.new("ShaderNodeEmission")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(a.outputs["Color"], em.inputs[0])
    nt.links.new(em.outputs[0], out.inputs[0])
    return m


# 部位编号：身体、近侧手臂、远侧手臂、近侧腿、远侧腿各一种纯色
GROUP_ID_COLOR = {"body": (1, 0, 0), "arm_n": (0, 1, 0), "arm_f": (0, 0, 1), "leg_n": (1, 1, 0), "leg_f": (0, 1, 1)}
GROUP_FROM_CODE = {4: "body", 2: "arm_n", 1: "arm_f", 6: "leg_n", 3: "leg_f"}


def render_rgba(sc, path):
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(path, check_existing=False)
    w, h = img.size
    buf = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(buf)
    bpy.data.images.remove(img)
    return buf.reshape(h, w, 4)[::-1]          # Blender 的像素是从下往上存的


# ---------------------------------------------------------------- 后处理：调色板 + 描边

def to_index(color, ident, depth, snap_rgb, snap_index, line_of, outline_index):
    """渲染结果 → 调色板索引图（-1 = 透明）。
    snap_rgb / snap_index：可用颜色和对应索引；line_of[i]：索引 i 的内描线颜色索引。"""
    alpha = color[..., 3] > 0.5
    rgb = color[..., :3] * 255.0
    d = ((rgb[..., None, :] - snap_rgb[None, None, :, :]) ** 2).sum(-1)
    idx = np.where(alpha, snap_index[d.argmin(-1)], -1)

    code = (ident[..., 0] > 0.5) * 4 + (ident[..., 1] > 0.5) * 2 + (ident[..., 2] > 0.5) * 1
    gdepth = np.full(code.shape, -1e9)
    for c, gname in GROUP_FROM_CODE.items():
        gdepth[code == c] = depth[gname]

    out = idx.copy()
    h, w = idx.shape
    for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        n_alpha = np.zeros_like(alpha)
        n_code = np.zeros_like(code)
        n_depth = np.full(gdepth.shape, -1e9)
        ys = slice(max(0, -dy), h - max(0, dy))
        yd = slice(max(0, dy), h - max(0, -dy))
        xs = slice(max(0, -dx), w - max(0, dx))
        xd = slice(max(0, dx), w - max(0, -dx))
        n_alpha[ys, xs] = alpha[yd, xd]
        n_code[ys, xs] = code[yd, xd]
        n_depth[ys, xs] = gdepth[yd, xd]
        # 内描线：相邻像素属于另一组，而且那一组离镜头更近（挡在前面）→ 本像素画成描线色
        inner = alpha & n_alpha & (code != n_code) & (gdepth > n_depth + 0.5)
        out[inner] = line_of[idx[inner]]
        # 外轮廓：相邻像素是透明的
        out[alpha & ~n_alpha] = outline_index
    return out


def apply_lut(idx, lut):
    img = lut[np.clip(idx, 0, None)]
    img[idx < 0] = 0
    return img


# ---------------------------------------------------------------- 气功弹（直接画像素）

def projectile_frames(palette):
    cols = [hex_rgb(c) + (255,) for c in C.PROJECTILE[palette]]
    outline = hex_rgb(C.OUTLINE[palette]) + (255,)
    W, H = 28, 18
    frames = []
    for f in range(3):
        img = np.zeros((H, W, 4), np.uint8)
        yy, xx = np.mgrid[0:H, 0:W]
        cx, cy = 17.5, 8.5
        wob = [0, 1, -1][f]
        for ci, (rx, ry) in enumerate([(9.5, 7.0), (7.5, 5.5), (5.0, 3.8), (2.6, 2.0)]):
            m = ((xx - cx + (0.6 * ci if ci else 0)) / rx) ** 2 + ((yy - cy) / (ry + (wob * 0.3 if ci == 0 else 0))) ** 2 <= 1
            img[m] = cols[ci]
        # 拖尾：后方几团碎片，每帧位置不同
        for k, (tx, ty, r) in enumerate([(6, 5, 1.6), (4, 11, 1.3), (2, 8, 1.0)]):
            ox = tx - (f * 2 + k) % 3
            m = (xx - ox) ** 2 + (yy - ty - [0, 1, -1][(f + k) % 3]) ** 2 <= r * r
            img[m] = cols[1 if k == 0 else 0]
        a = img[..., 3] > 0
        edge = a.copy()
        edge[1:, :] &= a[:-1, :]
        edge[:-1, :] &= a[1:, :]
        edge[:, 1:] &= a[:, :-1]
        edge[:, :-1] &= a[:, 1:]
        img[a & ~edge] = outline
        frames.append(img)
    return frames, (17, 9)


def projectile_entries(palettes):
    per_palette = {p: projectile_frames(p) for p in palettes}
    return [{"tag": "fireball_proj", "index": i, "duration": 4,
             "images": {p: per_palette[p][0][i] for p in palettes},
             "origin": per_palette[palettes[0]][1]} for i in range(3)]


# ---------------------------------------------------------------- 打包输出

def write_png(path, rgba):
    h, w = rgba.shape[:2]
    raw = b"".join(b"\x00" + rgba[y].tobytes() for y in range(h))

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)


def pack(entries, out_dir, sheet_w=1024, pad=1):
    """entries: [{tag, index, images: {配色: rgba}, duration（游戏帧）, origin}] → 精灵图 + JSON"""
    placed = []
    x = y = row_h = 0
    for e in entries:
        a = next(iter(e["images"].values()))[..., 3] > 0
        ys, xs = np.nonzero(a)
        if len(xs) == 0:
            x0 = y0 = 0
            x1 = y1 = 1
        else:
            x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
        w, h = x1 - x0, y1 - y0
        if x + w > sheet_w:
            x, y, row_h = 0, y + row_h + pad, 0
        placed.append((e, (x0, y0, w, h), (x, y)))
        x += w + pad
        row_h = max(row_h, h)
    sheet_h = y + row_h
    sheets = {p: np.zeros((sheet_h, sheet_w, 4), np.uint8) for p in entries[0]["images"]}
    frames, tags = [], []
    for i, (e, (x0, y0, w, h), (px, py)) in enumerate(placed):
        for p, img in e["images"].items():
            sheets[p][py:py + h, px:px + w] = img[y0:y0 + h, x0:x0 + w]
        sh, sw = next(iter(e["images"].values())).shape[:2]
        frames.append({
            "filename": "%s %d" % (e["tag"], e["index"]),
            "frame": {"x": int(px), "y": int(py), "w": int(w), "h": int(h)},
            "rotated": False, "trimmed": True,
            "spriteSourceSize": {"x": int(x0), "y": int(y0), "w": int(w), "h": int(h)},
            "sourceSize": {"w": int(sw), "h": int(sh)},
            "duration": int(round(e["duration"] * 1000 / 60)),
        })
        if not tags or tags[-1]["name"] != e["tag"]:
            tags.append({"name": e["tag"], "from": i, "to": i, "direction": "forward",
                         "origin": {"x": int(e["origin"][0]), "y": int(e["origin"][1])}})
        tags[-1]["to"] = i
    os.makedirs(out_dir, exist_ok=True)
    names = {}
    for p, img in sheets.items():
        names[p] = "fighter_%s.png" % p
        write_png(os.path.join(out_dir, names[p]), img)
    meta = {
        "app": "cryptofighter97 art_src", "version": "1",
        "image": names["p1"], "palettes": names, "format": "RGBA8888",
        "size": {"w": sheet_w, "h": int(sheet_h)}, "scale": "1",
        "origin": {"x": C.ORIGIN[0], "y": C.ORIGIN[1]},
        "frameTags": tags,
    }
    with open(os.path.join(out_dir, "fighter.json"), "w", encoding="utf-8") as f:
        json.dump({"frames": frames, "meta": meta}, f, ensure_ascii=False, indent=1)
    return sheet_w, sheet_h
