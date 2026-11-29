"""骨骼求解：把一个“姿势”换算成每个身体部件的位置和朝向。

姿势只需要写关键点（单位：像素，原点在脚底中心，x 向前，z 向上）：
    pelvis      (x, z)          骨盆中心
    lean        度               上身前倾（负数 = 后仰）
    hips_yaw    度               胯的朝向（负数 = 正面转向镜头）
    chest_yaw   度               胸口朝向（出拳时转过去，让手臂向前伸）
    head_tilt   度               低头（负数 = 抬头）
    head_yaw    度
    fist_n / fist_f   (x, z[, y])        近侧 / 远侧拳头的位置
    foot_n / foot_f   (x, z[, pitch[, y]])  近侧 / 远侧脚踝的位置，pitch = 脚尖上翘角度
    pole_arm_n ...    (x, y, z)  手肘 / 膝盖弯曲方向的提示（可选）
    spin        度               整个人绕竖直轴旋转（旋风腿）
    rot         度               整个人在画面内旋转（正数 = 向后倒，用于被打飞、倒地）
    band        度               头带飘动角度

手和脚用两节骨骼的 IK 算出肘、膝的位置；够不着目标时会自动把手脚拉长（最多 MAX_STRETCH 倍）。
只依赖 numpy，可以脱离 Blender 单独测试。
"""
import math
import numpy as np

import character as C


def v(*a):
    return np.array(a, dtype=float)


def norm(x):
    n = np.linalg.norm(x)
    return x / n if n > 1e-9 else x


def Rz(deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def Ry(deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def frame(up, fwd):
    """以 up 为 z 轴、fwd（去掉与 up 平行的分量）为 x 轴的右手坐标系"""
    z = norm(up)
    x = fwd - np.dot(fwd, z) * z
    if np.linalg.norm(x) < 1e-6:
        x = np.array([1.0, 0, 0]) if abs(z[0]) < 0.9 else np.array([0, 0, 1.0])
        x = x - np.dot(x, z) * z
    x = norm(x)
    return np.column_stack([x, np.cross(z, x), z])


def mat(R, t, scale_z=1.0):
    m = np.eye(4)
    m[:3, :3] = R
    m[:3, 2] *= scale_z
    m[:3, 3] = t
    return m


def seg(a, b, fwd_hint):
    """从 a 指向 b 的部件（网格沿 +z 方向、长度为 1）"""
    d = b - a
    length = max(np.linalg.norm(d), 1e-3)
    return mat(frame(d, fwd_hint), a, length)


def ik(root, target, a, b, pole):
    d_vec = target - root
    d = np.linalg.norm(d_vec)
    stretch = 1.0
    reach = (a + b) * 0.995
    if d > reach:
        stretch = min(d / reach, C.MAX_STRETCH)
        a, b, reach = a * stretch, b * stretch, reach * stretch
    clamped = d > reach + 1e-6
    d = min(max(d, abs(a - b) + 1e-3), reach)
    direction = norm(d_vec)
    along = (a * a - b * b + d * d) / (2 * d)
    h = math.sqrt(max(a * a - along * along, 0.0))
    p = norm(pole - np.dot(pole, direction) * direction)
    mid = root + direction * along + p * h
    end = root + direction * d
    return mid, end, stretch, clamped


def solve(pose, warn=None):
    """返回 (parts, depth, joints)：parts = {部件名: 4x4 矩阵}，depth = {组: 平均纵深}"""
    g = pose.get
    P = v(g("pelvis")[0], 0, g("pelvis")[1])
    lean = g("lean", 0.0)
    hips_yaw = g("hips_yaw", -30.0)
    chest_yaw = g("chest_yaw", -30.0)
    up = v(0, 0, 1)

    spine = Ry(lean) @ up
    hips_R = frame(Ry(lean * 0.3) @ up, Rz(hips_yaw) @ v(1, 0, 0))
    chest_R = frame(spine, Rz(chest_yaw) @ v(1, 0, 0))
    S = P + spine * C.PELVIS_TO_SHOULDER
    head_up = Ry(lean + g("head_tilt", 0.0)) @ up
    head_R = frame(head_up, Rz(g("head_yaw", -20.0)) @ v(1, 0, 0))
    neck_base = S + spine * 0.5
    neck_top = neck_base + head_up * C.NECK
    H = neck_top + head_up * C.HEAD_UP + head_R @ v(0.6, 0, 0)

    J = {"pelvis": P, "chest": S, "head": H}
    parts = {}
    parts["torso"] = seg(P + spine * 1.5, S + spine * 0.5, chest_R[:, 0])
    parts["hips"] = seg(P - hips_R[:, 2] * 5.5, P + hips_R[:, 2] * 2.0, hips_R[:, 0])
    parts["belt"] = seg(P + spine * 1.6, P + spine * 4.0, chest_R[:, 0])
    belt_front = P + spine * 2.6 + chest_R @ v(5.4, -1.5, 0)
    for i, (dy, ang) in enumerate([(-0.8, 12), (0.9, -6)]):
        d = norm(-spine + chest_R[:, 0] * math.tan(math.radians(ang)) * 0.6)
        parts["belt_tail%d" % (i + 1)] = mat(frame(chest_R[:, 0], d), belt_front + chest_R @ v(0, dy, 0))
    parts["neck"] = seg(neck_base, neck_top, head_R[:, 0])
    parts["head"] = mat(head_R, H)
    parts["hair"] = mat(head_R, H + head_R @ v(-1.3, 0, 1.1))
    for name, base, d, length in [
        ("spike1", v(-2.8, 0, 4.6), v(-0.55, 0, 0.85), 6.0),
        ("spike2", v(-4.8, 0, 1.6), v(-0.95, 0, 0.3), 6.5),
        ("spike3", v(-4.3, 0, -2.4), v(-0.9, 0, -0.45), 5.0),
    ]:
        a = H + head_R @ base
        parts[name] = seg(a, a + head_R @ norm(d) * length, head_R[:, 0])
    parts["band"] = seg(H + head_R @ v(-0.4, 0, 1.0), H + head_R @ v(-0.4, 0, 3.0), head_R[:, 0])
    band_root = H + head_R @ v(-6.2, 0, 2.0)
    sway = g("band", 0.0)
    for i, (ang, dy) in enumerate([(28 + sway, -1.0), (48 + sway * 1.3, 1.2)]):
        d = head_R @ v(-math.cos(math.radians(ang)), 0, -math.sin(math.radians(ang)))
        parts["band_tail%d" % (i + 1)] = mat(frame(head_R[:, 1], d), band_root + head_R @ v(0, dy, 0))
    parts["eye"] = mat(head_R, H + head_R @ v(5.0, -2.3, 0.4))

    # ---- 手臂（_n = 近侧，_f = 远侧）
    for side, sgn in (("n", -1), ("f", 1)):
        sh = S + chest_R @ v(0, sgn * C.SHOULDER_HALF, -1.0)
        t = g("fist_" + side)
        target = v(t[0], t[2] if len(t) > 2 else sh[1] * 0.45, t[1])
        direction = norm(target - sh)
        wrist_target = target - direction * (C.FIST_R * 0.9)
        pole = v(*g("pole_arm_" + side, (-0.35, 0.45 * sgn, -1.0)))
        elbow, wrist, st, clamped = ik(sh, wrist_target, C.UPPER_ARM, C.FOREARM, pole)
        if clamped and warn is not None:
            warn.append("fist_%s 够不着（差 %.1f 像素）" % (side, np.linalg.norm(wrist_target - wrist)))
        fdir = norm(wrist - elbow)
        fist = wrist + fdir * (C.FIST_R * 0.9)
        parts["uarm_" + side] = seg(sh, elbow, chest_R[:, 0])
        parts["farm_" + side] = seg(elbow, wrist, chest_R[:, 0])
        parts["fist_" + side] = mat(frame(np.cross(fdir, chest_R[:, 1]) + 1e-3, fdir), fist)
        J.update({"shoulder_" + side: sh, "elbow_" + side: elbow, "fist_" + side: fist})

    # ---- 腿
    for side, sgn in (("n", -1), ("f", 1)):
        hip = P + hips_R @ v(0, sgn * C.HIP_HALF, -2.0)
        t = g("foot_" + side)
        pitch = t[2] if len(t) > 2 else 0.0
        target = v(t[0], t[3] if len(t) > 3 else hip[1], t[1])
        pole = v(*g("pole_leg_" + side, (1.0, 0.25 * sgn, 0.8)))   # 膝盖朝前上方（蹲下时不会顶进地面）
        knee, ankle, st, clamped = ik(hip, target, C.THIGH, C.SHIN, pole)
        if clamped and warn is not None:
            warn.append("foot_%s 够不着（差 %.1f 像素）" % (side, np.linalg.norm(target - ankle)))
        foot_yaw = g("foot_yaw_" + side, hips_yaw * 0.5)
        foot_R = Rz(foot_yaw) @ Ry(-pitch)
        parts["thigh_" + side] = seg(hip, knee, hips_R[:, 0])
        parts["shin_" + side] = seg(knee, ankle, hips_R[:, 0])
        parts["foot_" + side] = mat(foot_R, ankle)
        J.update({"hip_" + side: hip, "knee_" + side: knee, "ankle_" + side: ankle})

    # ---- 整体旋转：绕骨盆，先 spin（竖直轴）再 rot（画面内）
    G = Ry(-g("rot", 0.0)) @ Rz(g("spin", 0.0))
    if not np.allclose(G, np.eye(3)) or g("shift"):
        shift = v(g("shift", (0, 0))[0], 0, g("shift", (0, 0))[1])
        T = np.eye(4)
        T[:3, :3] = G
        T[:3, 3] = P + shift - G @ P
        parts = {k: T @ m for k, m in parts.items()}
        J = {k: G @ (p - P) + P + shift for k, p in J.items()}

    depth = {
        "body": (J["pelvis"][1] + J["chest"][1] + J["head"][1]) / 3,
        "arm_n": (J["shoulder_n"][1] + J["elbow_n"][1] + J["fist_n"][1]) / 3,
        "arm_f": (J["shoulder_f"][1] + J["elbow_f"][1] + J["fist_f"][1]) / 3,
        "leg_n": (J["hip_n"][1] + J["knee_n"][1] + J["ankle_n"][1]) / 3,
        "leg_f": (J["hip_f"][1] + J["knee_f"][1] + J["ankle_f"][1]) / 3,
    }
    return parts, depth, J


def lerp(a, b, t):
    """两个姿势之间插值（数值、元组逐项插值）"""
    out = {}
    for k in set(a) | set(b):
        va, vb = a.get(k, b.get(k)), b.get(k, a.get(k))
        if isinstance(va, (tuple, list)):
            n = min(len(va), len(vb))
            out[k] = tuple(va[i] + (vb[i] - va[i]) * t for i in range(n))
        else:
            out[k] = va + (vb - va) * t
    return out
