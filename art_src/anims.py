"""所有动画：每个动画是若干张“原画”，每张有一个姿势和持续帧数（游戏帧，60 帧 = 1 秒）。

招式动画的节奏直接取自 data/greybox_fighter.json：
    'S'   = 判定出现的那一帧（发生帧）      'S-1' = 前一帧
    'A'   = 最后一个持续帧                  'A+1' = 硬直的第一帧
    'E'   = 招式最后一帧                    'A+0.5r' = 硬直过去一半时
改了招式帧数后重新渲染，动画会自动对齐。拳脚的位置对着判定框摆，打开判定框显示时能看到它们重合。
"""
import json
import os
from collections import OrderedDict

from rig import lerp

_DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "greybox_fighter.json")
with open(_DATA, encoding="utf-8") as f:
    MOVES = json.load(f)["moves"]


def P(base, **kw):
    d = dict(base)
    d.update(kw)
    return d


def timed(move_id, keys):
    """keys: [(起始帧, 姿势)]，起始帧可以是数字或 'S' / 'A+1' / 'E-3' / 'A+0.5r' 这样的写法"""
    m = MOVES[move_id]
    S = int(m["startup"])
    A = S + int(m["active"]) - 1
    R = int(m["recovery"])
    E = S - 1 + int(m["active"]) + R

    def at(spec):
        if isinstance(spec, int):
            return spec
        base = {"S": S, "A": A, "E": E}[spec[0]]
        rest = spec[1:]
        if not rest:
            return base
        if rest.endswith("r"):
            return base + round(float(rest[:-1]) * R)
        return base + int(rest)

    starts = [at(k[0]) for k in keys]
    assert starts[0] == 1, "%s：第一张原画必须从第 1 帧开始" % move_id
    assert all(b > a for a, b in zip(starts, starts[1:])), "%s：起始帧必须递增 %s" % (move_id, starts)
    assert starts[-1] <= E, "%s：最后一张原画超出招式总帧数 %d" % (move_id, E)
    ends = starts[1:] + [E + 1]
    return [(e - s, k[1]) for s, e, k in zip(starts, ends, keys)]


# ---------------------------------------------------------------- 基础姿势
STANCE = dict(
    pelvis=(-1, 37), lean=6, hips_yaw=-35, chest_yaw=-30, head_tilt=2, head_yaw=-20,
    fist_n=(7, 63), fist_f=(15, 64),
    foot_n=(-12, 3, 0), foot_f=(11, 3, 0),
    spin=0, rot=0, band=0,
)
CROUCH = P(STANCE, pelvis=(-2, 17), lean=28, head_tilt=-18, fist_n=(9, 42), fist_f=(16, 45),
           foot_n=(-13, 3, 0), foot_f=(10, 3, 0))
AIR = P(STANCE, pelvis=(0, 42), lean=10, head_tilt=-4, fist_n=(4, 64), fist_f=(13, 66),
        foot_n=(-6, 20, -30), foot_f=(7, 24, -20))
SQUAT = P(STANCE, pelvis=(-1, 29), lean=14, head_tilt=-8, fist_n=(6, 52), fist_f=(13, 54), band=-8)

GUARD_POLE = dict(pole_arm_n=(0.8, -0.3, -0.6), pole_arm_f=(0.8, 0.3, -0.6))
BLOCK = P(STANCE, pelvis=(-3, 35), lean=-2, chest_yaw=-45, head_tilt=8, fist_n=(10, 70), fist_f=(13, 63),
          foot_n=(-13, 3), foot_f=(9, 3), **GUARD_POLE)
BLOCK_CROUCH = P(CROUCH, pelvis=(-3, 16), fist_n=(12, 50), fist_f=(15, 44), head_tilt=-10, **GUARD_POLE)

HIT = P(STANCE, pelvis=(-4, 37), lean=-16, chest_yaw=-20, head_tilt=-22, fist_n=(-9, 54), fist_f=(4, 70),
        foot_n=(-13, 3), foot_f=(9, 3, 20), band=30)
HIT_CROUCH = P(CROUCH, lean=10, head_tilt=-10, fist_n=(-4, 38), fist_f=(6, 50), band=25)

LAUNCH = P(STANCE, pelvis=(0, 40), lean=-10, rot=35, head_tilt=-20, fist_n=(-12, 66), fist_f=(0, 76),
           foot_n=(4, 14, 20), foot_f=(12, 20, 10), band=40)
DOWN = P(STANCE, pelvis=(0, 40), lean=0, hips_yaw=-10, chest_yaw=-10, head_tilt=10,
         fist_n=(-6, 50), fist_f=(10, 70), foot_n=(-3, 3), foot_f=(4, 6, 30), rot=90, shift=(0, -33), band=60)
SIT = P(STANCE, pelvis=(-6, 10), lean=-28, head_tilt=10, fist_n=(-16, 6), fist_f=(-12, 8),
        foot_n=(14, 3, 40), foot_f=(18, 3, 30))

# ---------------------------------------------------------------- 招式的关键姿势
LP_C = P(STANCE, fist_f=(12, 63), lean=7)
LP_E = P(STANCE, pelvis=(1, 37), lean=11, chest_yaw=-12, head_yaw=-10, fist_f=(34, 58, 2), fist_n=(6, 64), band=10)

LK_C = P(STANCE, pelvis=(-3, 38), lean=-4, foot_f=(6, 20, -20), fist_f=(12, 66))
LK_E = P(STANCE, pelvis=(-2, 39), lean=-10, hips_yaw=-20, foot_f=(31, 35, 5), fist_f=(10, 64), fist_n=(2, 60), band=12)

HP_W1 = P(STANCE, pelvis=(-3, 37), lean=3, chest_yaw=-48, fist_n=(1, 61))
HP_W2 = P(STANCE, pelvis=(1, 36), lean=9, chest_yaw=-38, fist_n=(4, 60), foot_f=(15, 3))
HP_S = P(STANCE, pelvis=(6, 36), lean=17, chest_yaw=12, hips_yaw=-10, head_yaw=0, head_tilt=4,
         fist_n=(46, 57, -2), fist_f=(8, 60), foot_f=(16, 3), foot_n=(-10, 3, 25), band=15)

HK_C1 = P(STANCE, pelvis=(0, 38), lean=-4, chest_yaw=-40, foot_n=(-5, 12, -20))
HK_C2 = P(STANCE, pelvis=(2, 39), lean=-14, hips_yaw=-5, chest_yaw=-45, foot_n=(8, 32, -30), foot_f=(7, 3),
          fist_n=(-2, 60), fist_f=(10, 64))
HK_E = P(STANCE, pelvis=(6, 40), lean=-24, hips_yaw=12, chest_yaw=-50, head_tilt=10,
         foot_n=(48, 53, 15, -2), foot_f=(6, 3), fist_n=(-12, 48), fist_f=(0, 60), band=20)

CLP_C = P(CROUCH, fist_f=(14, 46))
CLP_E = P(CROUCH, lean=30, chest_yaw=-14, fist_f=(31, 39), fist_n=(8, 44), band=10)

CLK_C = P(CROUCH, foot_f=(16, 6, 10), lean=24)
CLK_E = P(CROUCH, pelvis=(-3, 17), lean=20, foot_f=(35, 5, 0), fist_f=(14, 42), band=10)

CHP_COIL = P(CROUCH, lean=32, chest_yaw=-40, fist_n=(2, 28))
CHP_S = P(STANCE, pelvis=(2, 36), lean=0, chest_yaw=10, hips_yaw=-20, head_tilt=-18, fist_n=(18, 88, -1),
          fist_f=(6, 54), foot_n=(-13, 3, 20), foot_f=(10, 3), band=-20)

SW_DROP = P(CROUCH, pelvis=(-2, 14), lean=36, fist_f=(8, 12), fist_n=(-4, 28))
SW_CH = P(CROUCH, pelvis=(0, 13), lean=34, hips_yaw=0, chest_yaw=-60, foot_n=(-4, 4), fist_f=(6, 8), fist_n=(-6, 26))
SW_E = P(CROUCH, pelvis=(4, 12), lean=30, hips_yaw=30, chest_yaw=-50, foot_n=(48, 4, -5, -2), foot_f=(-2, 3),
         fist_f=(2, 7), fist_n=(-10, 26), band=20)

JLP_C = P(AIR, fist_f=(11, 62))
JLP_E = P(AIR, lean=18, chest_yaw=-15, fist_f=(25, 50), band=-15)
JLK_C = P(AIR, foot_f=(10, 22, -10))
JLK_E = P(AIR, lean=4, foot_f=(25, 25, -10), foot_n=(-13, 22, -30), band=-15)
JHP_W = P(AIR, chest_yaw=-50, fist_n=(-2, 68), lean=4)
JHP_S = P(AIR, lean=24, chest_yaw=10, fist_n=(33, 43, -1), fist_f=(8, 58), band=-20)
JHK_C = P(AIR, foot_n=(2, 28, -20))
JHK_E = P(AIR, lean=-8, hips_yaw=0, foot_n=(33, 20, -15, -2), foot_f=(-4, 30, -30), fist_n=(-6, 60), fist_f=(4, 66), band=-20)

ELB_1 = P(STANCE, pelvis=(0, 38), lean=2, chest_yaw=-50, fist_n=(0, 76), pole_arm_n=(0.6, -0.4, 1.0))
ELB_HOP = P(STANCE, pelvis=(3, 46), lean=-6, chest_yaw=-45, fist_n=(0, 82), pole_arm_n=(0.7, -0.4, 1.0),
            foot_n=(-8, 12, -20), foot_f=(8, 14, -10), band=-20)
ELB_S = P(STANCE, pelvis=(9, 33), lean=32, chest_yaw=5, head_tilt=8, fist_n=(14, 52), pole_arm_n=(1.0, -0.2, 0.3),
          fist_f=(4, 50), foot_f=(17, 3), foot_n=(-8, 3, 30), band=25)

FB_D = P(STANCE, pelvis=(-4, 35), lean=-4, chest_yaw=-60, hips_yaw=-40, head_yaw=-10,
         fist_n=(-8, 46), fist_f=(-4, 48), foot_f=(13, 3), foot_n=(-13, 3))
FB_CH = P(FB_D, lean=-6, pelvis=(-4, 34.5), band=10)
FB_T = P(STANCE, pelvis=(5, 34), lean=14, chest_yaw=0, hips_yaw=-20, head_yaw=0, head_tilt=-4,
         fist_n=(37, 55, -1), fist_f=(38, 59, 1), foot_f=(16, 3), foot_n=(-11, 3, 25), band=20,
         pole_arm_n=(-0.2, -0.6, -1), pole_arm_f=(-0.2, 0.6, -1))

DP_COIL = P(CROUCH, pelvis=(-1, 24), lean=26, chest_yaw=-45, fist_n=(2, 26), fist_f=(10, 44))
DP_R = P(STANCE, pelvis=(3, 40), lean=0, chest_yaw=20, hips_yaw=-15, head_tilt=-22, fist_n=(15, 90, -1),
         fist_f=(2, 52), foot_n=(-6, 8, -40), foot_f=(6, 18, -30), band=-30)
DP_PK = P(DP_R, pelvis=(2, 42), lean=-6, fist_n=(11, 94, -1), foot_f=(5, 22, -30), foot_n=(-4, 12, -40), band=-40)
FALL = P(AIR, pelvis=(0, 40), lean=14, fist_n=(8, 66), fist_f=(13, 60), foot_n=(-6, 14, -20), foot_f=(4, 18, -10), band=-10)

TS_COIL = P(CROUCH, pelvis=(-1, 26), lean=18, chest_yaw=-50)
TS_CH = P(AIR, pelvis=(0, 46), lean=4, foot_n=(2, 34, -20), foot_f=(-2, 30, -30), fist_n=(-6, 62), fist_f=(10, 66), band=-20)
TS_K = P(STANCE, pelvis=(0, 48), lean=-4, hips_yaw=0, chest_yaw=-10, head_yaw=0, head_tilt=0,
         foot_n=(30, 57, 0, -3), foot_f=(-2, 30, -30), fist_n=(-9, 60), fist_f=(10, 66), band=-30)

# ---------------------------------------------------------------- 动画表
WALK = [
    STANCE,
    P(STANCE, pelvis=(0, 37.5), foot_f=(15, 7, 10), lean=8, band=8),
    P(STANCE, pelvis=(1, 36.5), foot_f=(17, 3), foot_n=(-10, 3), band=10),
    P(STANCE, pelvis=(1, 37.5), foot_n=(-5, 7, 10), foot_f=(14, 3), band=6),
    P(STANCE, pelvis=(0, 36.5), foot_n=(-11, 3), foot_f=(12, 3), band=4),
]
WALK.append(lerp(WALK[-1], STANCE, 0.5))

ANIMS = OrderedDict()
ANIMS["idle"] = [(8, STANCE),
                 (8, P(STANCE, pelvis=(-1, 36.3), fist_n=(7, 62.4), fist_f=(15, 63.4), band=6)),
                 (8, P(STANCE, pelvis=(-1, 35.6), fist_n=(7, 61.8), fist_f=(15, 62.8), band=12)),
                 (8, P(STANCE, pelvis=(-1, 36.3), fist_n=(7, 62.4), fist_f=(15, 63.4), band=6))]
ANIMS["walk_f"] = [(4, p) for p in WALK]
ANIMS["walk_b"] = [(4, P(p, lean=2)) for p in reversed(WALK)]
ANIMS["crouch"] = [(1, CROUCH)]
ANIMS["prejump"] = [(1, SQUAT)]
ANIMS["jump"] = [   # 游戏按垂直速度选：上升 / 最高点 / 下落
    (1, P(AIR, pelvis=(0, 44), foot_n=(-6, 10, -40), foot_f=(6, 14, -30), fist_n=(2, 70), fist_f=(10, 72), band=-25)),
    (1, P(AIR, band=-10)),
    (1, P(AIR, pelvis=(0, 42), foot_n=(-5, 12, -20), foot_f=(7, 10, -10), fist_n=(-2, 62), fist_f=(16, 60), band=20)),
]
ANIMS["land"] = [(1, SQUAT)]
ANIMS["fall"] = [(1, FALL)]
ANIMS["block"] = [(1, BLOCK)]
ANIMS["block_crouch"] = [(1, BLOCK_CROUCH)]
ANIMS["hit"] = [(7, HIT), (7, lerp(HIT, STANCE, 0.5))]
ANIMS["hit_crouch"] = [(7, HIT_CROUCH), (7, lerp(HIT_CROUCH, CROUCH, 0.5))]
ANIMS["launched"] = [(1, LAUNCH),
                     (1, P(LAUNCH, rot=75, fist_n=(-14, 60), fist_f=(-6, 74), foot_n=(10, 18), foot_f=(16, 24)))]
ANIMS["down"] = [(30, DOWN), (5, SIT), (5, P(CROUCH, pelvis=(-2, 20), lean=20))]   # 共 40 帧 = 倒地时间
ANIMS["ko"] = [(1, P(DOWN, fist_n=(-14, 40), fist_f=(16, 74)))]

ANIMS["st_lp"] = timed("st_lp", [(1, lerp(STANCE, LP_C, .6)), ("S-1", lerp(LP_C, LP_E, .5)), ("S", LP_E),
                                 ("A+1", lerp(LP_E, STANCE, .45)), ("A+4", lerp(LP_E, STANCE, .85))])
ANIMS["st_lk"] = timed("st_lk", [(1, lerp(STANCE, LK_C, .5)), (3, LK_C), ("S", LK_E), ("A+1", lerp(LK_E, LK_C, .5)),
                                 ("A+4", LK_C), ("E-3", lerp(LK_C, STANCE, .7))])
ANIMS["st_hp"] = timed("st_hp", [(1, HP_W1), (4, HP_W2), ("S-1", lerp(HP_W2, HP_S, .55)), ("S", HP_S),
                                 ("A+1", lerp(HP_S, HP_W2, .25)), ("A+5", lerp(HP_S, STANCE, .6)),
                                 ("E-6", lerp(HP_S, STANCE, .9))])
ANIMS["st_hk"] = timed("st_hk", [(1, HK_C1), (4, lerp(HK_C1, HK_C2, .5)), (7, HK_C2), ("S-1", lerp(HK_C2, HK_E, .6)),
                                 ("S", HK_E), ("A+1", lerp(HK_E, HK_C2, .3)), ("A+6", HK_C2),
                                 ("E-7", lerp(HK_C2, STANCE, .6))])
ANIMS["cr_lp"] = timed("cr_lp", [(1, CLP_C), ("S-1", lerp(CLP_C, CLP_E, .5)), ("S", CLP_E),
                                 ("A+1", lerp(CLP_E, CROUCH, .5)), ("A+4", CROUCH)])
ANIMS["cr_lk"] = timed("cr_lk", [(1, lerp(CROUCH, CLK_C, .5)), (3, CLK_C), ("S", CLK_E),
                                 ("A+1", lerp(CLK_E, CROUCH, .5)), ("A+4", CROUCH)])
ANIMS["cr_hp"] = timed("cr_hp", [(1, lerp(CROUCH, CHP_COIL, .6)), (3, CHP_COIL), ("S-1", lerp(CHP_COIL, CHP_S, .5)),
                                 ("S", CHP_S), ("A+1", lerp(CHP_S, CHP_COIL, .15)), ("A+6", lerp(CHP_S, CROUCH, .6)),
                                 ("E-6", lerp(CHP_S, CROUCH, .9))])
ANIMS["cr_hk"] = timed("cr_hk", [(1, lerp(CROUCH, SW_DROP, .6)), (4, SW_CH), ("S-2", lerp(SW_CH, SW_E, .6)),
                                 ("S", SW_E), ("A+1", P(SW_E, foot_n=(36, 4, -5, -4))),
                                 ("A+8", lerp(SW_CH, CROUCH, .5)), ("E-8", CROUCH)])
ANIMS["j_lp"] = timed("j_lp", [(1, JLP_C), ("S", JLP_E), ("A+1", lerp(JLP_E, AIR, .5))])
ANIMS["j_lk"] = timed("j_lk", [(1, JLK_C), ("S", JLK_E), ("A+1", lerp(JLK_E, AIR, .5))])
ANIMS["j_hp"] = timed("j_hp", [(1, lerp(AIR, JHP_W, .6)), (4, JHP_W), ("S", JHP_S), ("A+1", lerp(JHP_S, AIR, .5))])
ANIMS["j_hk"] = timed("j_hk", [(1, lerp(AIR, JHK_C, .5)), (5, JHK_C), ("S", JHK_E), ("A+1", lerp(JHK_E, AIR, .5))])
ANIMS["cmd_6hp"] = timed("cmd_6hp", [(1, lerp(STANCE, ELB_1, .5)), (5, ELB_1), (10, ELB_HOP), (15, lerp(ELB_HOP, ELB_S, .5)),
                                     ("S", ELB_S), ("A+1", lerp(ELB_S, CROUCH, .3)), ("A+7", lerp(ELB_S, STANCE, .6)),
                                     ("E-4", lerp(ELB_S, STANCE, .9))])
ANIMS["fireball"] = timed("fireball", [(1, lerp(STANCE, FB_D, .5)), (4, FB_D), (8, FB_CH), (11, lerp(FB_CH, FB_T, .4)),
                                       ("S", FB_T), ("A+1", lerp(FB_T, FB_D, .08)), ("A+12", lerp(FB_T, STANCE, .45)),
                                       ("A+22", lerp(FB_T, STANCE, .85))])
ANIMS["dp"] = timed("dp", [(1, DP_COIL), (3, lerp(DP_COIL, DP_R, .5)), ("S", DP_R), (8, lerp(DP_R, DP_PK, .6)),
                           ("A+1", DP_PK), ("A+8", lerp(DP_PK, FALL, .5)), ("A+16", FALL)])
_spin = [(7, P(TS_K, spin=35, band=-10))] + [(9 + 2 * i, P(TS_K, spin=-60 * i, band=-30 + 10 * (i % 2))) for i in range(7)]
ANIMS["tatsu"] = timed("tatsu", [(1, TS_COIL), (4, TS_CH)] + _spin +
                       [(23, P(TS_CH, pelvis=(0, 40))), (28, lerp(CROUCH, STANCE, .3)), (32, lerp(CROUCH, STANCE, .8))])
