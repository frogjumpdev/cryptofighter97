"""3D 转像素（程序生成的角色）：在 Blender 里用几何体搭角色、按姿势渲染成像素精灵图。

用法（在仓库根目录）：
    blender -b --factory-startup -P art_src/render_fighter.py -- [--out art/fighter] [--only idle,st_hp]

流程：
  1. 按 character.py 的设计用简单几何体搭出角色（每个部件一个物体）
  2. 对 anims.py 里的每张原画：用 rig.py 算出各部件位置 → 正交相机从侧面渲染（160×136，无抗锯齿）
     材质是“卡通三色”：按表面朝向光源的程度只出亮 / 中 / 暗三种颜色，没有过渡色
  3. 再渲染一张“部位编号图”，用来画内描线（手臂叠在身体前面时，在后面那部分的边缘画一条暗线）
  4. 外轮廓描 1 像素深色边，所有颜色对齐到调色板
  5. 按 P1 / P2 两套配色输出精灵图 + 一个 JSON（Aseprite 的 json-array 格式，游戏直接读取）

用 Mixamo 等 FBX 动作的版本见 render_fbx.py（没提供的动作会用这里的程序版补上）。
只依赖 Blender 自带的 Python 和 numpy，不需要装别的东西。
"""
import os
import sys
import tempfile
import time

import bpy
import bmesh
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import character as C  # noqa: E402
import rig  # noqa: E402
import anims  # noqa: E402
import pixelize as px  # noqa: E402

ROOT = os.path.normpath(os.path.join(HERE, ".."))


# ---------------------------------------------------------------- 调色板

# 调色板索引：材质 m 的第 t 档 = m*4 + t（t: 0 亮 1 中 2 暗 3 内描线），最后一个是外轮廓
OUTLINE_INDEX = len(C.MATERIALS) * 4
RENDER_PALETTE = np.array([px.hex_rgb(C.PALETTES["p1"][m][t]) for m in C.MATERIALS for t in range(3)], float)
RENDER_INDEX = np.array([mi * 4 + t for mi in range(len(C.MATERIALS)) for t in range(3)])
LINE_OF = np.array([(i // 4) * 4 + 3 for i in range(OUTLINE_INDEX + 1)])


def palette_lut(name):
    lut = np.zeros((OUTLINE_INDEX + 1, 4), np.uint8)
    for mi, m in enumerate(C.MATERIALS):
        for t in range(4):
            lut[mi * 4 + t] = px.hex_rgb(C.PALETTES[name][m][t]) + (255,)
    lut[OUTLINE_INDEX] = px.hex_rgb(C.OUTLINE[name]) + (255,)
    return lut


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
        a = 2 * np.pi * i / sides
        ring0.append(bm.verts.new((rx0 * np.cos(a), ry0 * np.sin(a), 0)))
        ring1.append(bm.verts.new((rx1 * np.cos(a), ry1 * np.sin(a), 1)))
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
    toon = {m: px.toon_material("toon_" + m, C.PALETTES["p1"][m]) for m in C.MATERIALS}
    ids = {g: px.flat_material("id_" + g, px.GROUP_ID_COLOR[g]) for g in C.GROUPS}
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


def set_visible(objs, visible):
    for ob, _, _ in objs.values():
        ob.hide_render = not visible


# ---------------------------------------------------------------- 渲染

def draw_pose(sc, objs, pose, tmp):
    parts, depth, _ = rig.solve(pose)
    for name, (ob, _, _) in objs.items():
        ob.matrix_world = Matrix(parts[name].tolist())
    for ob, toon, _ in objs.values():
        ob.material_slots[0].material = toon
    color = px.render_rgba(sc, os.path.join(tmp, "c.png"))
    for ob, _, idm in objs.values():
        ob.material_slots[0].material = idm
    ident = px.render_rgba(sc, os.path.join(tmp, "i.png"))
    return color, ident, depth


def render_tags(sc, objs, tags, tmp, log=True):
    """渲染 anims.py 里指定的动画 → 精灵图条目（两套配色）"""
    px.setup_camera(sc, 1.0)
    luts = {p: palette_lut(p) for p in C.PALETTES}
    entries = []
    for tag in tags:
        keys = anims.ANIMS[tag]
        for i, (dur, pose) in enumerate(keys):
            color, ident, depth = draw_pose(sc, objs, pose, tmp)
            idx = px.to_index(color, ident, depth, RENDER_PALETTE, RENDER_INDEX, LINE_OF, OUTLINE_INDEX)
            entries.append({"tag": tag, "index": i, "duration": dur, "origin": C.ORIGIN,
                            "images": {p: px.apply_lut(idx, lut) for p, lut in luts.items()}})
        if log:
            print("  %-13s %d 张（程序生成）" % (tag, len(keys)))
    return entries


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


def main():
    out_dir, only = parse_args()
    t0 = time.time()
    sc = bpy.context.scene
    px.clear_scene()
    px.setup_render(sc)
    objs = build_character()
    tags = [t for t in anims.ANIMS if not only or t in only]
    with tempfile.TemporaryDirectory() as tmp:
        entries = render_tags(sc, objs, tags, tmp)
    if not only or "fireball_proj" in only:
        entries += px.projectile_entries(list(C.PALETTES))
    w, h = px.pack(entries, out_dir)
    print("完成：%d 张原画，精灵图 %dx%d，用时 %.1f 秒 → %s" % (len(entries), w, h, time.time() - t0, out_dir))


if __name__ == "__main__":
    main()
