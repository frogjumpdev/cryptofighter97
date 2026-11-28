## 全局常量。
## 所有游戏逻辑都用整数（定点数）计算：同样的输入永远得到同样的结果，
## 以后做回滚网战（GGPO 一类）时可以直接存档/读档整个对局状态。
extends RefCounted

const SUB := 100               # 1 像素 = 100 子像素（定点数精度）

const SCREEN_W := 384          # 内部分辨率（像素）。整个游戏按这个分辨率画，再按整数倍放大到浏览器窗口
const SCREEN_H := 216
const GROUND_SCREEN_Y := 184   # 地面在屏幕上的 y（内部像素）

const STAGE_W := 640           # 舞台宽度（像素）
const WALL_MARGIN := 16        # 角色中心离墙 / 屏幕边缘的最小距离

const INPUT_BUFFER := 3        # 按键缓冲帧数：硬直结束前 N 帧内按下的键会在第一个可行动帧生效
const MOTION_WINDOW := 18      # 一个指令（如 236）从第一个方向到最后一个方向的最大帧数
const MOTION_LATE := 8         # 指令完成后最多再过多少帧按键仍然算数
const KNOCK_FRAMES := 8        # 受击/防御后退被分摊到多少帧
const KNOCKDOWN_FRAMES := 40   # 倒地多少帧后起身
const REFILL_DELAY := 60       # 练习模式：离开连段多少帧后回满血

# 输入位（每帧一个 int）
const UP := 1
const DOWN := 2
const LEFT := 4
const RIGHT := 8
const LP := 16   # 轻拳（KOF 的 A）
const LK := 32   # 轻脚（B）
const HP := 64   # 重拳（C）
const HK := 128  # 重脚（D）

const BUTTON_BITS := {"LP": LP, "LK": LK, "HP": HP, "HK": HK, "P": LP | HP, "K": LK | HK}
const BUTTON_LABELS := {"LP": "轻拳", "LK": "轻脚", "HP": "重拳", "HK": "重脚", "P": "拳", "K": "脚"}
