"""3D 转像素：在 Blender 里搭角色、摆姿势、渲染成像素精灵图。

用法（在仓库根目录）：
    blender -b --factory-startup -P art_src/render_fighter.py -- [--out art/fighter] [--only idle,st_hp]

流程：
  1. 按 character.py 的设计用简单几何体搭出角色（每个部件一个物体）
  2. 对 anims.py 里的每张原画：用 rig.py 算出各部件位置 → 正交相机从侧面渲染（160×136，无抗锯齿）
     材质是“卡通三色”：按表面朝向光源的程度只出亮 / 中 / 暗三种颜色，没有过渡色
  3. 再渲染一张“部位编号图”，用来画内描线（手臂叠在身体前面时，在后面那部分的边缘画一条暗线）
  4. 外轮廓描 1 像素深色边，所有颜色对齐到调色板
  5. 按 P1 / P2 两套配色输出精灵图 + 一个 JSON（Aseprite 的 json-array 格式，游戏直接读取）

只依赖 Blender 自带的 Python 和 numpy，不需要装别的东西。
"""
import json
import math
import os
import struct
import sys
import tempfile
import time
import zlib

import bpy
import bmesh
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import character as C  # noqa: E402
import rig  # noqa: E402
import anims  # noqa: E402

ROOT = os.path.normpath(os.path.join(HERE, ".."))


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    out = os.path.join(ROOT, "art", "fighter")
    only = None
    i = 0
    while i < len(argv):
        if argv[i] == "--out":
            out = os.path.abspath(argv[i + 1])
            i += 1
        elif argv[i] == "--only":
            only = argv[i + 1].split(",")
            i += 1
        i += 1
    return out, only


# ---------------------------------------------------------------- 颜色工具

def hex_rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def srgb_to_linear(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_linear(h):
    return tuple(srgb_to_linear(c) for c in hex_rgb(h)) + (1.0,)


# 调色板索引：材质 m 的第 t 档 = m*4 + t（t: 0 亮 1 中 2 暗 3 内描线），最后一个是外轮廓
OUTLINE_INDEX = len(C.MATERIALS) * 4


def palette_lut(name):
    lut = np.zeros((OUTLINE_INDEX + 1, 4), np.uint8)
    for mi, m in enumerate(C.MATERIALS):
        for t in range(4):
            lut[mi * 4 + t] = hex_rgb(C.PALETTES[name][m][t]) + (255,)
    lut[OUTLINE_INDEX] = hex_rgb(C.OUTLINE[name]) + (255,)
    return lut


# ---------------------------------------------------------------- 场景

def setup_scene():
    sc = bpy.context.scene
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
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

    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = C.CANVAS_W      # 1 个单位 = 1 像素
    cam.data.clip_start = 1
    cam.data.clip_end = 2000
    # 画面中心对应世界坐标：x = 画布中心 - 原点，z = 原点到画布中心的高度
    cx = C.CANVAS_W / 2 - C.ORIGIN[0]
    cz = C.ORIGIN[1] - C.CANVAS_H / 2
    cam.location = (cx, -500, cz)
    cam.rotation_euler = (math.radians(90), 0, 0)
    return sc


def toon_material(name, tones):
    """卡通材质：法线和光照方向的点积 → 亮/中/暗三档常量颜色（自发光，不受灯光影响）"""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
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
    r.elements[0].color = hex_linear(tones[2])
    r.elements[1].position = 0.45
    r.elements[1].color = hex_linear(tones[1])
    r.elements.new(0.72).color = hex_linear(tones[0])
    em = nt.nodes.new("ShaderNodeEmission")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(geo.outputs["Normal"], dot.inputs[0])
    nt.links.new(dot.outputs["Value"], rng.inputs[0])
    nt.links.new(rng.outputs[0], ramp.inputs[0])
    nt.links.new(ramp.outputs[0], em.inputs[0])
    nt.links.new(em.outputs[0], out.inputs[0])
    return m


def flat_material(name, rgb):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs[0].default_value = rgb + (1.0,)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(em.outputs[0], out.inputs[0])
    return m


GROUP_ID_COLOR = {"body": (1, 0, 0), "arm_n": (0, 1, 0), "arm_f": (0, 0, 1), "leg_n": (1, 1, 0), "leg_f": (0, 1, 1)}
GROUP_FROM_CODE = {4: "body", 2: "arm_n", 1: "arm_f", 6: "leg_n", 3: "leg_f"}


# ---------------------------------------------------------------- 网格

def _finish(name, bm, smooth=True, flat_caps=()):
    me = bpy.data.meshes.new(name)
    for f in bm.faces:
        f.smooth = smooth and f.index not in flat_caps
    bm.to_mesh(me)
    bm.free()
    return me


def mesh_seg(name, r0, r1, sides=14):
    """锥形（椭圆）圆柱，从 z=0 到 z=1"""
    rx0, ry0 = r0 if isinstance(r0, tuple) else (r0, r0)
    rx1, ry1 = r1 if isinstance(r1, tuple) else (r1, r1)
    bm = bmesh.new()
    ring0, ring1 = [], []
    for i in range(sides):
        a = 2 * math.pi * i / sides
        ring0.append(bm.verts.new((rx0 * math.cos(a), ry0 * math.sin(a), 0)))
        ring1.append(bm.verts.new((rx1 * math.cos(a), ry1 * math.sin(a), 1)))
    for i in range(sides):
        j = (i + 1) % sides
        bm.faces.new((ring0[i], ring0[j], ring1[j], ring1[i]))
    c0 = bm.faces.new(list(reversed(ring0)))
    c1 = bm.faces.new(ring1)
    bm.faces.index_update()
    return _finish(name, bm, flat_caps=(c0.index, c1.index))


def mesh_ell(name, rx, ry, rz):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=10, radius=1.0)
    for vert in bm.verts:
        vert.co = Vector((vert.co.x * rx, vert.co.y * ry, vert.co.z * rz))
    return _finish(name, bm)


def mesh_box(name, length, width, height):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for vert in bm.verts:
        vert.co = Vector(((vert.co.x + 0.5) * length, vert.co.y * width, vert.co.z * height))
    return _finish(name, bm, smooth=False)


def mesh_foot(name):
    """楔形脚：原点在脚踝，脚跟在后、脚尖在前，脚底贴地"""
    sole = -C.ANKLE_H
    pts = [(-3.0, -2.2, sole), (7.5, -1.9, sole), (7.5, 1.9, sole), (-3.0, 2.2, sole),
           (-3.0, -2.0, 0.8), (3.0, -1.9, -0.2), (3.0, 1.9, -0.2), (-3.0, 2.0, 0.8),
           (7.5, -1.6, sole + 1.8), (7.5, 1.6, sole + 1.8)]
    bm = bmesh.new()
    vs = [bm.verts.new(p) for p in pts]
    for face in [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 8, 5, 4), (3, 7, 6, 9, 2), (0, 4, 7, 3), (1, 2, 9, 8), (5, 8, 9, 6)]:
        bm.faces.new([vs[i] for i in face])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return _finish(name, bm, smooth=False)


def build_character():
    toon = {m: toon_material("toon_" + m, C.PALETTES["p1"][m]) for m in C.MATERIALS}
    ids = {g: flat_material("id_" + g, GROUP_ID_COLOR[g]) for g in C.GROUPS}
    objs = {}
    for name, shape, params, material, group in C.PARTS:
        if shape == "seg":
            me = mesh_seg(name, params[0], params[1], sides=18 if isinstance(params[0], tuple) else 12)
        elif shape == "ell":
            me = mesh_ell(name, *params)
        elif shape == "box":
            me = mesh_box(name, *params)
        else:
            me = mesh_foot(name)
        me.materials.append(toon[material])
        ob = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(ob)
        objs[name] = (ob, toon[material], ids[group])
    return objs


# ---------------------------------------------------------------- 渲染与后处理

def render_rgba(sc, path):
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(path, check_existing=False)
    w, h = img.size
    buf = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(buf)
    bpy.data.images.remove(img)
    return buf.reshape(h, w, 4)[::-1]          # Blender 的像素是从下往上存的


def draw_pose(sc, objs, pose, tmp):
    parts, depth, _ = rig.solve(pose)
    for name, (ob, _, _) in objs.items():
        ob.matrix_world = Matrix(parts[name].tolist())
    for ob, toon, _ in objs.values():
        ob.material_slots[0].material = toon
    color = render_rgba(sc, os.path.join(tmp, "c.png"))
    for ob, _, idm in objs.values():
        ob.material_slots[0].material = idm
    ident = render_rgba(sc, os.path.join(tmp, "i.png"))
    return color, ident, depth


RENDER_PALETTE = np.array([hex_rgb(C.PALETTES["p1"][m][t]) for m in C.MATERIALS for t in range(3)], float)
RENDER_INDEX = np.array([mi * 4 + t for mi in range(len(C.MATERIALS)) for t in range(3)])


def to_index(color, ident, depth):
    """渲染结果 → 调色板索引图（-1 = 透明），并画内描线和外轮廓"""
    alpha = color[..., 3] > 0.5
    rgb = color[..., :3] * 255.0
    d = ((rgb[..., None, :] - RENDER_PALETTE[None, None, :, :]) ** 2).sum(-1)
    idx = np.where(alpha, RENDER_INDEX[d.argmin(-1)], -1)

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
        # 内描线：相邻像素属于另一组，而且那一组离镜头更近（挡在前面）→ 本像素画成本材质的描线色
        inner = alpha & n_alpha & (code != n_code) & (gdepth > n_depth + 0.5)
        out[inner] = (idx[inner] // 4) * 4 + 3
        # 外轮廓：相邻像素是透明的
        out[alpha & ~n_alpha] = OUTLINE_INDEX
    return out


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
    """entries: [{tag, images: {palette: rgba}, duration, origin}]"""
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
        "app": "cryptofighter97 art_src/render_fighter.py", "version": "1",
        "image": names["p1"], "palettes": names, "format": "RGBA8888",
        "size": {"w": sheet_w, "h": int(sheet_h)}, "scale": "1",
        "origin": {"x": C.ORIGIN[0], "y": C.ORIGIN[1]},
        "frameTags": tags,
    }
    with open(os.path.join(out_dir, "fighter.json"), "w", encoding="utf-8") as f:
        json.dump({"frames": frames, "meta": meta}, f, ensure_ascii=False, indent=1)
    return sheet_w, sheet_h


def main():
    out_dir, only = parse_args()
    t0 = time.time()
    sc = setup_scene()
    objs = build_character()
    luts = {p: palette_lut(p) for p in C.PALETTES}
    entries = []
    with tempfile.TemporaryDirectory() as tmp:
        for tag, keys in anims.ANIMS.items():
            if only and tag not in only:
                continue
            for i, (dur, pose) in enumerate(keys):
                color, ident, depth = draw_pose(sc, objs, pose, tmp)
                idx = to_index(color, ident, depth)
                images = {}
                for p, lut in luts.items():
                    img = lut[np.clip(idx, 0, None)]
                    img[idx < 0] = 0
                    images[p] = img
                entries.append({"tag": tag, "index": i, "images": images, "duration": dur, "origin": C.ORIGIN})
            print("  %-13s %d 张" % (tag, len(keys)))
    if not only or "fireball_proj" in only:
        per_palette = {p: projectile_frames(p) for p in C.PALETTES}
        for i in range(3):
            entries.append({"tag": "fireball_proj", "index": i, "duration": 4,
                            "images": {p: per_palette[p][0][i] for p in C.PALETTES},
                            "origin": per_palette["p1"][1]})
    w, h = pack(entries, out_dir)
    print("完成：%d 张原画，精灵图 %dx%d，用时 %.1f 秒 → %s" % (len(entries), w, h, time.time() - t0, out_dir))


main()
