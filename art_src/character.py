"""角色设计：身体尺寸、各部件的形状/材质、配色。

单位全部是“像素”（和游戏里的判定框一样）：x 向前（屏幕右），y 是纵深（负 = 靠近镜头），z 向上，
原点在脚底中心。站立身高约 78 像素。
"""

# ---------------------------------------------------------------- 骨骼长度
THIGH = 19.5
SHIN = 18.5
ANKLE_H = 3.0        # 脚踝离地高度
UPPER_ARM = 13.0
FOREARM = 12.0
FIST_R = 3.7         # 拳头半径（夸张一点，放大后更好认）
PELVIS_TO_SHOULDER = 22.0
NECK = 3.0
HEAD_UP = 7.5        # 脖子到头中心
HIP_HALF = 4.5       # 左右胯间距的一半
SHOULDER_HALF = 8.5  # 左右肩间距的一半
MAX_STRETCH = 1.35   # 出招时手脚最多可以“拉长”到 1.35 倍（动画里常用的夸张手法）

# ---------------------------------------------------------------- 渲染画布
CANVAS_W = 160
CANVAS_H = 136
ORIGIN = (80, 128)   # 脚底中心在画布里的像素位置

# 光照方向（从左上、靠近镜头的一侧照过来），用来决定亮/中/暗三档
LIGHT = (-0.5, -0.3, 0.8)

# ---------------------------------------------------------------- 材质与配色
# 每种材质 4 个色阶：亮、基础、暗、内描线。P1 / P2 各一套，索引一一对应，方便换色。
MATERIALS = ["gi", "skin", "hair", "band", "belt", "eye"]

PALETTES = {
    "p1": {
        "gi":   ["f4f1ea", "d6d0c4", "a39b8e", "5e574d"],
        "skin": ["f6c9a0", "dc9f72", "ad6c4b", "6e3d2a"],
        "hair": ["5a4336", "3d2c23", "261a15", "120c0a"],
        "band": ["ef5a47", "c23a31", "862420", "4a1210"],
        "belt": ["4a4a58", "30303a", "1e1e26", "0c0c10"],
        "eye":  ["1a1418", "1a1418", "1a1418", "1a1418"],
    },
    "p2": {
        "gi":   ["5b6a94", "3c4870", "283152", "12172b"],
        "skin": ["f6c9a0", "dc9f72", "ad6c4b", "6e3d2a"],
        "hair": ["c45a3c", "943e28", "61271a", "33130c"],
        "band": ["f5cf5a", "d19f2e", "8e6a18", "4a3508"],
        "belt": ["e8e6e0", "bdb8ae", "8a857b", "45413a"],
        "eye":  ["1a1418", "1a1418", "1a1418", "1a1418"],
    },
}
OUTLINE = {"p1": "1c1620", "p2": "0e0d18"}

# 飞行道具（气功弹）的配色：外圈、中圈、内圈、核心
PROJECTILE = {
    "p1": ["1f4fa8", "3f8cf0", "9fd8ff", "ffffff"],
    "p2": ["a8341f", "f06a3f", "ffc99f", "ffffff"],
}

# ---------------------------------------------------------------- 身体部件
# 组（group）用来画内描线：不同组重叠的地方，在“更远”的那一侧描一条暗线，手脚叠在身体上也分得清。
GROUPS = ["body", "arm_n", "arm_f", "leg_n", "leg_f"]   # _n = 靠近镜头的一侧，_f = 远的一侧

# 形状：
#   seg   锥形圆柱，从关节 A 指向关节 B（参数：底部半径、顶部半径，椭圆时为 (rx, ry)）
#   ell   椭球（参数：半径 rx, ry, rz）
#   foot  楔形脚
#   box   长方体（参数：长 宽 高），一端在原点，沿 +x 方向延伸
PARTS = [
    # name          shape   params                              material  group
    ("torso",      "seg",  ((6.0, 8.4), (7.2, 11.0)),            "gi",     "body"),
    ("hips",       "seg",  ((6.8, 9.2), (6.2, 8.6)),            "gi",     "body"),
    ("belt",       "seg",  ((6.6, 8.8), (6.6, 8.8)),            "belt",   "body"),
    ("belt_tail1", "box",  (6.0, 1.6, 0.8),                     "belt",   "body"),
    ("belt_tail2", "box",  (5.0, 1.6, 0.8),                     "belt",   "body"),
    ("neck",       "seg",  (3.0, 2.8),                          "skin",   "body"),
    ("head",       "ell",  (6.0, 5.8, 6.6),                     "skin",   "body"),
    ("hair",       "ell",  (6.2, 6.2, 6.0),                     "hair",   "body"),
    ("spike1",     "seg",  (2.4, 0.2),                          "hair",   "body"),
    ("spike2",     "seg",  (2.2, 0.2),                          "hair",   "body"),
    ("spike3",     "seg",  (2.0, 0.2),                          "hair",   "body"),
    ("band",       "seg",  (6.5, 6.5),                          "band",   "body"),
    ("band_tail1", "box",  (10.0, 2.2, 0.8),                    "band",   "body"),
    ("band_tail2", "box",  (8.0, 2.0, 0.8),                     "band",   "body"),
    ("eye",        "ell",  (0.7, 0.7, 1.1),                     "eye",    "body"),
    ("uarm_n",     "seg",  (4.2, 3.6),                          "gi",     "arm_n"),
    ("farm_n",     "seg",  (3.3, 2.8),                          "skin",   "arm_n"),
    ("fist_n",     "ell",  (FIST_R, FIST_R * 0.95, FIST_R * 0.9), "band", "arm_n"),
    ("uarm_f",     "seg",  (4.2, 3.6),                          "gi",     "arm_f"),
    ("farm_f",     "seg",  (3.3, 2.8),                          "skin",   "arm_f"),
    ("fist_f",     "ell",  (FIST_R, FIST_R * 0.95, FIST_R * 0.9), "band", "arm_f"),
    ("thigh_n",    "seg",  (5.9, 4.8),                          "gi",     "leg_n"),
    ("shin_n",     "seg",  (4.8, 4.2),                          "gi",     "leg_n"),
    ("foot_n",     "foot", (),                                  "skin",   "leg_n"),
    ("thigh_f",    "seg",  (5.9, 4.8),                          "gi",     "leg_f"),
    ("shin_f",     "seg",  (4.8, 4.2),                          "gi",     "leg_f"),
    ("foot_f",     "foot", (),                                  "skin",   "leg_f"),
]
