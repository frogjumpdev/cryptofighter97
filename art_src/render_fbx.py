"""FBX 骨骼动画（Mixamo 等）→ 像素精灵图。

用法（在仓库根目录）：
    blender -b --factory-startup -P art_src/render_fbx.py -- [--config art_src/fbx_anims.json] [--out art/fighter]
                                                            [--only idle,st_hp] [--no-fallback]

配置文件（默认 art_src/fbx_anims.json）写明每个游戏动画用哪个 FBX、取哪几帧，格式见 art_src/README.md。
  - 角色模型：带模型（With Skin）的 FBX；"character": "auto" 时自动找文件夹里第一个带模型的
  - 动作文件：可以不带模型（Without Skin），骨骼名字和角色一致即可（同一个 Mixamo 角色下载的都一致）
  - 招式动画的节奏照样按 data/greybox_fighter.json：自动找出拳脚伸得最远的那一帧，放在“判定出现”那一帧
  - 配置里没写、或者文件不存在的动画，用程序生成的版本补上（--no-fallback 则跳过）

和 render_fighter.py 一样：正交相机侧面渲染、无抗锯齿、三档卡通着色、内外描边、对齐调色板。
不同的是 FBX 角色的颜色来自模型本身（颜色或贴图），调色板由所有原画的颜色自动聚类得到；
P2 配色 = 把有颜色的部分（皮肤除外）转一个色相。
"""
import colorsys
import json
import math
import os
import sys
import tempfile
import time

import bpy
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import character as C  # noqa: E402
import anims  # noqa: E402
import pixelize as px  # noqa: E402
import render_fighter as proc  # noqa: E402

ROOT = os.path.normpath(os.path.join(HERE, ".."))
EFFECTORS = ["LeftHand", "RightHand", "LeftFoot", "RightFoot"]


def log(*a):
    print(*a, flush=True)


# ---------------------------------------------------------------- 骨骼

def short(name):
    """mixamorig:LeftHand → LeftHand"""
    return name.split(":")[-1]


def group_of_bone(name):
    """骨骼 → 描线用的部位组。角色朝右时，右半身靠近镜头（_n），左半身在远侧（_f）"""
    n = short(name)
    for prefix, side in (("Right", "n"), ("Left", "f")):
        if n.startswith(prefix):
            rest = n[len(prefix):]
            if rest.startswith(("Shoulder", "Arm", "ForeArm", "Hand")):
                return "arm_" + side
            if rest.startswith(("UpLeg", "Leg", "Foot", "Toe")):
                return "leg_" + side
    return "body"


def find_bone(arm, suffix):
    return next((b for b in arm.pose.bones if short(b.name) == suffix), None)


def import_fbx(path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    arm = next((o for o in new if o.type == "ARMATURE"), None)
    meshes = [o for o in new if o.type == "MESH"]
    return arm, meshes, new


# ---------------------------------------------------------------- 角色

class FbxCharacter:
    def __init__(self, path, height_px):
        arm, meshes, objs = import_fbx(path)
        if arm is None or not meshes:
            raise SystemExit("%s 里没有带骨骼的角色模型（Mixamo 下载时要选 With Skin）" % path)
        self.arm, self.meshes, self.objs = arm, meshes, objs
        vl = bpy.context.view_layer
        arm.animation_data_clear()
        for pb in arm.pose.bones:
            pb.matrix_basis = Matrix.Identity(4)
        vl.update()

        # 朝向：脚跟 → 脚尖的方向转到 +X（屏幕右）
        fwd = Vector((0, 0, 0))
        for side in ("Left", "Right"):
            foot, toe = find_bone(arm, side + "Foot"), find_bone(arm, side + "ToeBase")
            if foot and toe:
                fwd += (arm.matrix_world @ toe.head) - (arm.matrix_world @ foot.head)
        fwd.z = 0
        if fwd.length < 1e-6:
            raise SystemExit("找不到脚和脚尖的骨骼（LeftFoot / LeftToeBase），无法判断角色朝向")
        angle = math.atan2(fwd.y, fwd.x)
        arm.matrix_world = Matrix.Rotation(-angle, 4, "Z") @ arm.matrix_world
        vl.update()

        # 位置：骨盆在原点正上方，脚底贴地
        hips = find_bone(arm, "Hips")
        h = arm.matrix_world @ hips.head
        pts = self.mesh_points()
        arm.matrix_world = Matrix.Translation((-h.x, -h.y, -pts[:, 2].min())) @ arm.matrix_world
        vl.update()
        pts = self.mesh_points()
        self.height = float(pts[:, 2].max())
        self.ppu = height_px / self.height
        log("  角色：%s，高 %.2f → %d 像素（每单位 %.1f 像素），朝向修正 %.0f°"
            % (os.path.basename(path), self.height, height_px, self.ppu, math.degrees(-angle)))

        # 材质：每个原材质换成卡通材质；部位编号存在面角的颜色属性里（同一个面不插值，边界干净）
        self.toon = {}
        for ob in meshes:
            mats = []
            for slot in ob.material_slots:
                src = slot.material
                if src is None:
                    src = bpy.data.materials.new("blank")
                mats.append(px.toon_from_material(src))
            if not mats:
                ob.data.materials.append(px.flat_material("blank", (0.6, 0.6, 0.6)))
                mats = [px.toon_from_material(ob.data.materials[0])]
            self.toon[ob.name] = mats
            self._write_group_attribute(ob)
        self.id_mat = px.attribute_material("pix_id", "pix_id")
        self.bone_groups = {}
        for pb in arm.pose.bones:
            self.bone_groups.setdefault(group_of_bone(pb.name), []).append(pb)

    def mesh_points(self):
        dg = bpy.context.evaluated_depsgraph_get()
        pts = []
        for ob in self.meshes:
            ev = ob.evaluated_get(dg)
            me = ev.to_mesh()
            co = np.empty(len(me.vertices) * 3)
            me.vertices.foreach_get("co", co)
            co = co.reshape(-1, 3)
            mw = np.array(ob.matrix_world)
            pts.append(co @ mw[:3, :3].T + mw[:3, 3])
            ev.to_mesh_clear()
        return np.concatenate(pts)

    def _write_group_attribute(self, ob):
        me = ob.data
        names = {vg.index: vg.name for vg in ob.vertex_groups}
        vgroup = np.zeros(len(me.vertices), int)   # 每个顶点：权重最大的那根骨骼所属的组
        order = ["body", "arm_n", "arm_f", "leg_n", "leg_f"]
        for v in me.vertices:
            if v.groups:
                g = max(v.groups, key=lambda e: e.weight)
                vgroup[v.index] = order.index(group_of_bone(names.get(g.group, "")))
        loop_cols = np.zeros((len(me.loops), 4), np.float32)
        loop_vert = np.empty(len(me.loops), int)
        me.loops.foreach_get("vertex_index", loop_vert)
        for poly in me.polygons:
            vs = vgroup[loop_vert[poly.loop_start:poly.loop_start + poly.loop_total]]
            g = np.bincount(vs, minlength=5).argmax()          # 面的组 = 多数顶点的组
            loop_cols[poly.loop_start:poly.loop_start + poly.loop_total] = px.GROUP_ID_COLOR[order[g]] + (1.0,)
        attr = me.color_attributes.get("pix_id") or me.color_attributes.new("pix_id", "FLOAT_COLOR", "CORNER")
        attr.data.foreach_set("color", loop_cols.ravel())

    def set_mode(self, mode):
        for ob in self.meshes:
            for i, slot in enumerate(ob.material_slots):
                slot.material = self.toon[ob.name][i] if mode == "color" else self.id_mat

    def set_visible(self, visible):
        for ob in self.meshes:
            ob.hide_render = not visible

    def copy_pose(self, src_arm, lower_only=False):
        for pb in self.arm.pose.bones:
            if lower_only and not (short(pb.name) == "Hips" or group_of_bone(pb.name).startswith("leg")):
                continue
            s = src_arm.pose.bones.get(pb.name)
            if s is not None:
                pb.matrix_basis = s.matrix_basis.copy()
        bpy.context.view_layer.update()

    def lock_root(self, lock):
        """lock = True：把骨盆水平拉回原点（动作自带的前冲、后退、被打飞的位移去掉），高度不变"""
        if not hasattr(self, "_base_matrix"):
            self._base_matrix = self.arm.matrix_world.copy()
        self.arm.matrix_world = self._base_matrix
        bpy.context.view_layer.update()
        if lock:
            h = self.arm.matrix_world @ find_bone(self.arm, "Hips").head
            self.arm.matrix_world = Matrix.Translation((-h.x, -h.y, 0)) @ self._base_matrix
            bpy.context.view_layer.update()

    def group_depth(self):
        """各部位组的平均纵深（像素），用来决定内描线画在哪一侧"""
        mw = self.arm.matrix_world
        return {g: sum((mw @ pb.head).y for pb in pbs) / len(pbs) * self.ppu for g, pbs in self.bone_groups.items()} \
            | {g: 0.0 for g in C.GROUPS if g not in self.bone_groups}


# ---------------------------------------------------------------- 动作文件

class Clips:
    def __init__(self, folder):
        self.folder = folder
        self.cache = {}

    def get(self, name):
        if name not in self.cache:
            path = os.path.join(self.folder, name)
            arm, meshes, objs = import_fbx(path)
            if arm is None or arm.animation_data is None or arm.animation_data.action is None:
                raise SystemExit("%s 里没有骨骼动画" % path)
            for o in objs:
                o.hide_render = True
            a, b = arm.animation_data.action.frame_range
            self.cache[name] = (arm, int(round(a)), int(round(b)))
        return self.cache[name]


def auto_peak(src_arm, a, b, limb="all"):
    """拳脚伸得最远的那一帧：手脚相对骨盆、和起始姿势比移动最多的一帧。limb = all / hands / feet"""
    sc = bpy.context.scene
    hips = find_bone(src_arm, "Hips")
    names = {"hands": EFFECTORS[:2], "feet": EFFECTORS[2:]}.get(limb, EFFECTORS)
    effs = [e for e in (find_bone(src_arm, n) for n in names) if e]
    base, best = None, (a, -1.0)
    for f in range(a, b + 1):
        sc.frame_set(f)
        h = src_arm.matrix_world @ hips.head
        rel = [(src_arm.matrix_world @ e.head) - h for e in effs]
        if base is None:
            base = rel
        score = max((r - r0).length for r, r0 in zip(rel, base))
        if score > best[1]:
            best = (f, score)
    return best[0]


# ---------------------------------------------------------------- 配置 → 原画列表

def split(total, n):
    base, extra = divmod(total, n)
    return [base + (1 if i < extra else 0) for i in range(n)]


def expand(tag, spec, clips, parent_file=None, parent_lock=False):
    """一个动画的配置 → [(持续游戏帧, 文件, 源帧, 是否锁定位置)]"""
    lock = bool(spec.get("lock", parent_lock))
    if "sequence" in spec:
        out = []
        for sub in spec["sequence"]:
            out += expand(tag, sub, clips, spec.get("file", parent_file), lock)
        return out   # 已经是字典列表
    fname = spec.get("file", parent_file)
    arm, a, b = clips.get(fname)
    if "range" in spec:
        a, b = int(spec["range"][0]), int(spec["range"][1])

    if "peak" in spec:
        if tag not in anims.MOVES:
            raise SystemExit("%s 不是招式，不能用 peak（招式名见 data/greybox_fighter.json）" % tag)
        p = auto_peak(arm, a, b, spec.get("peak_limb", "hands" if "lower" in spec else "all")) if spec["peak"] == "auto" else int(spec["peak"])
        m = anims.MOVES[tag]
        S, act, R = int(m["startup"]), int(m["active"]), int(m["recovery"])
        A, E = S + act - 1, S - 1 + act + R
        # (游戏帧, 源帧)：蓄力两三张 → 判定出现那一帧 = 伸得最远 → 收招三张
        plan = [(1, a), (max(2, round(S * 0.5)), a + (p - a) * 0.55), (S - 1, a + (p - a) * 0.85), (S, p),
                (A + 1, p + (b - p) * 0.15), (A + 1 + round(R * 0.4), p + (b - p) * 0.5), (A + 1 + round(R * 0.75), p + (b - p) * 0.85)]
        keys = []
        for start, src in plan:
            if 1 <= start <= E and (not keys or start > keys[-1][0]):
                keys.append((start, int(round(src))))
        ends = [k[0] for k in keys[1:]] + [E + 1]
        log("  %-13s 判定帧对应源动画第 %d 帧（%s）" % (tag, p, "自动" if spec["peak"] == "auto" else "指定"))
        out = [(e - s, fname, f, lock) for (s, f), e in zip(keys, ends)]
    elif "drawings" in spec:
        n = int(spec["drawings"])
        durs = split(int(spec.get("duration", n * 4)), n)
        out = [(durs[i], fname, int(round(a + (b - a) * i / n)), lock) for i in range(n)]
    elif "at" in spec:
        ts = spec["at"]
        durs = spec.get("durations", [spec.get("duration", 1)] * len(ts))
        out = [(int(d), fname, int(round(a + (b - a) * float(t))), lock) for d, t in zip(durs, ts)]
    else:
        fr = spec.get("frame", "middle")
        f = {"first": a, "last": b, "middle": (a + b) // 2}.get(fr, fr)
        out = [(int(spec.get("duration", 1)), fname, int(f), lock)]
    if spec.get("reverse"):
        out.reverse()
    lower = None
    if "lower" in spec:   # 下半身（骨盆和双腿）用另一个动作的某一帧，上半身用本动作
        lw = spec["lower"]
        larm, la, lb = clips.get(lw["file"])
        fr = lw.get("frame", "middle")
        lower = (lw["file"], int({"first": la, "last": lb, "middle": (la + lb) // 2}.get(fr, fr)))
    return [{"dur": d, "file": f, "frame": fr, "lock": lk, "lower": lower} for d, f, fr, lk in out]


# ---------------------------------------------------------------- 调色板

def build_palette(colors, k, seed=0):
    """所有原画的颜色 → k 个代表色（颜色本来就少于 k 种时直接用原色）"""
    pix = np.concatenate([c[c[..., 3] > 0.5][:, :3] for c in colors]) * 255.0
    uniq = np.unique(np.round(pix).astype(int), axis=0)
    if len(uniq) <= k:
        return uniq.astype(float)
    rng = np.random.default_rng(seed)
    sample = pix[rng.choice(len(pix), min(len(pix), 200000), replace=False)]
    centers = [sample[0]]
    for _ in range(k - 1):                       # 最远点初始化，保证小面积的颜色（比如头带）也有自己的色
        d = np.min([((sample - c) ** 2).sum(1) for c in centers], axis=0)
        centers.append(sample[d.argmax()])
    centers = np.array(centers)
    for _ in range(15):
        lab = ((sample[:, None, :] - centers[None]) ** 2).sum(-1).argmin(1)
        for i in range(k):
            sel = sample[lab == i]
            if len(sel):
                centers[i] = sel.mean(0)
    return np.round(centers)


def hue_shift(rgb, degrees, keep_skin=True):
    out = []
    for r, g, b in rgb:
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        skin = keep_skin and 0.0 <= h <= 0.14 and 0.12 < s < 0.7 and v > 0.35
        if s > 0.2 and not skin:
            h = (h + degrees / 360.0) % 1.0
        out.append([c * 255 for c in colorsys.hsv_to_rgb(h, s, v)])
    return np.array(out)


def luts_for(centers, shift, keep_skin=True):
    n = len(centers)
    luts = {}
    for p, cols in (("p1", centers), ("p2", hue_shift(centers, shift, keep_skin))):
        lut = np.zeros((2 * n + 1, 4), np.uint8)
        lut[:n, :3] = np.clip(cols, 0, 255)
        lut[n:2 * n, :3] = np.clip(cols * 0.5, 0, 255)          # 内描线 = 同色压暗
        lut[2 * n, :3] = px.hex_rgb(C.OUTLINE[p])
        lut[:, 3] = 255
        luts[p] = lut
    return luts


# ---------------------------------------------------------------- 主流程

def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    opts = {"config": os.path.join(HERE, "fbx_anims.json"), "out": os.path.join(ROOT, "art", "fighter"),
            "only": None, "fallback": True}
    i = 0
    while i < len(argv):
        if argv[i] in ("--config", "--out"):
            opts[argv[i][2:]] = os.path.abspath(argv[i + 1])
            i += 1
        elif argv[i] == "--only":
            opts["only"] = argv[i + 1].split(",")
            i += 1
        elif argv[i] == "--no-fallback":
            opts["fallback"] = False
        i += 1
    return opts


def find_character(folder, name):
    if name and name != "auto":
        return os.path.join(folder, name)
    for f in sorted(os.listdir(folder)):
        if f.lower().endswith(".fbx"):
            arm, meshes, objs = import_fbx(os.path.join(folder, f))
            for o in objs:
                bpy.data.objects.remove(o)
            if meshes:
                return os.path.join(folder, f)
    raise SystemExit("%s 里没有带角色模型的 FBX（Mixamo 下载时至少一个要选 With Skin）" % folder)


def main():
    o = parse_args()
    t0 = time.time()
    with open(o["config"], encoding="utf-8") as f:
        cfg = json.load(f)
    folder = cfg.get("folder", "mixamo")
    if not os.path.isabs(folder):
        folder = os.path.join(os.path.dirname(o["config"]), folder)
    if not os.path.isdir(folder):
        raise SystemExit("找不到动作文件夹 %s（把 Mixamo 下载的 FBX 放进去）" % folder)

    sc = bpy.context.scene
    px.clear_scene()
    px.setup_render(sc)
    char = FbxCharacter(find_character(folder, cfg.get("character", "auto")), int(cfg.get("height_px", 78)))
    clips = Clips(folder)

    wanted = [t for t in anims.ANIMS if not o["only"] or t in o["only"]]
    fbx_tags, missing = [], []
    for tag in wanted:
        spec = cfg.get("anims", {}).get(tag)
        files = [s.get("file", spec.get("file")) for s in spec.get("sequence", [spec])] if spec else []
        if spec and all(f and os.path.exists(os.path.join(folder, f)) for f in files):
            fbx_tags.append(tag)
        else:
            missing.append(tag)
    for tag in cfg.get("anims", {}):
        if tag not in anims.ANIMS:
            log("  提示：配置里的 %s 不是游戏用到的动画名，忽略" % tag)

    raw = []   # (tag, index, 持续帧, 颜色图, 编号图, 纵深)
    with tempfile.TemporaryDirectory() as tmp:
        px.setup_camera(sc, char.ppu)
        for tag in fbx_tags:
            drawings = expand(tag, cfg["anims"][tag], clips)
            for i, dw in enumerate(drawings):
                dur = dw["dur"]
                arm, _, _ = clips.get(dw["file"])
                sc.frame_set(dw["frame"])
                char.copy_pose(arm)
                if dw["lower"]:
                    larm, _, _ = clips.get(dw["lower"][0])
                    sc.frame_set(dw["lower"][1])
                    char.copy_pose(larm, lower_only=True)
                char.lock_root(dw["lock"])
                char.set_mode("color")
                color = px.render_rgba(sc, os.path.join(tmp, "c.png"))
                char.set_mode("id")
                ident = px.render_rgba(sc, os.path.join(tmp, "i.png"))
                raw.append((tag, i, dur, color, ident, char.group_depth()))
            log("  %-13s %d 张（FBX）" % (tag, len(drawings)))

        entries = []
        if raw:
            centers = build_palette([r[3] for r in raw], int(cfg.get("palette_size", 24)))
            n = len(centers)
            line_of = np.array([i + n if i < n else i for i in range(2 * n + 1)])
            luts = luts_for(centers, float(cfg.get("p2_hue_shift", 150)), bool(cfg.get("p2_keep_skin", True)))
            log("  调色板：%d 色（另有 %d 个描线色 + 外轮廓）" % (n, n))
            for tag, i, dur, color, ident, depth in raw:
                idx = px.to_index(color, ident, depth, centers, np.arange(n), line_of, 2 * n)
                entries.append({"tag": tag, "index": i, "duration": dur, "origin": C.ORIGIN,
                                "images": {p: px.apply_lut(idx, lut) for p, lut in luts.items()}})

        if missing:
            if o["fallback"]:
                log("  没有 FBX 的动画用程序生成的版本：%s" % " ".join(missing))
                char.set_visible(False)
                objs = proc.build_character()
                entries += proc.render_tags(sc, objs, missing, tmp, log=False)
            else:
                log("  跳过（没有 FBX）：%s" % " ".join(missing))

    # 按游戏里的动画顺序排列
    order = {t: i for i, t in enumerate(anims.ANIMS)}
    entries.sort(key=lambda e: (order[e["tag"]], e["index"]))
    if not o["only"] or "fireball_proj" in o["only"]:
        entries += px.projectile_entries(list(C.PALETTES))
    w, h = px.pack(entries, o["out"])
    log("完成：%d 张原画（FBX %d 张），精灵图 %dx%d，用时 %.1f 秒 → %s"
        % (len(entries), len(raw), w, h, time.time() - t0, o["out"]))


if __name__ == "__main__":
    main()
