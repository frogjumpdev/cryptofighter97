## 输入历史缓冲区：保存最近 SIZE 帧的按键状态，负责按键缓冲和搓招识别。
##
## 方向用小键盘记法（以角色朝右为准）：
##   7 8 9
##   4 5 6      6 = 前，4 = 后，2 = 下，236 = 下、前下、前（波动拳）
##   1 2 3
extends RefCounted

const C = preload("res://scripts/core/consts.gd")
const SIZE := 64

var held := PackedInt32Array()
var frame := -1          # 最新一帧的序号
var consumed := {}       # 按钮位 -> 最后一次被招式“用掉”的按下帧，防止一次按键出两招


func _init() -> void:
	held.resize(SIZE)
	held.fill(0)


func push(bits: int) -> void:
	frame += 1
	held[frame % SIZE] = bits


## ago 帧之前按住的按键（ago = 0 是当前帧）
func get_held(ago: int = 0) -> int:
	var f := frame - ago
	if f < 0 or ago >= SIZE:
		return 0
	return held[f % SIZE]


## ago 帧之前“刚按下”的按键
func get_pressed(ago: int = 0) -> int:
	return get_held(ago) & ~get_held(ago + 1)


static func dir_from_bits(bits: int) -> int:
	var h := 0
	if (bits & C.RIGHT) != 0:
		h += 1
	if (bits & C.LEFT) != 0:
		h -= 1
	var v := 0
	if (bits & C.UP) != 0:
		v += 1
	if (bits & C.DOWN) != 0:
		v -= 1
	return 5 + h + 3 * v


## 左右镜像：4<->6, 1<->3, 7<->9
static func mirror_dir(d: int) -> int:
	var col := (d - 1) % 3
	return d + 2 - 2 * col


## ago 帧之前的方向，已换算成“相对朝向”（6 永远是前）
func get_dir(ago: int, facing: int) -> int:
	var d := dir_from_bits(get_held(ago))
	return d if facing > 0 else mirror_dir(d)


## 在最近 window 帧内找 mask 里任一按钮的“未被用掉”的按下。
## 返回 Vector2i(多少帧之前, 按钮位)，找不到时 x = -1。
func find_press(mask: int, window: int) -> Vector2i:
	for ago in range(0, mini(window, SIZE - 1)):
		var p := get_pressed(ago) & mask
		if p == 0:
			continue
		for bit in [C.HK, C.HP, C.LK, C.LP]:
			if (p & bit) != 0 and frame - ago > int(consumed.get(bit, -1)):
				return Vector2i(ago, bit)
	return Vector2i(-1, 0)


func consume(bit: int, ago: int) -> void:
	consumed[bit] = frame - ago


## 搓招识别。seq 例：[[2], [3], [6]] 表示 236。
## 最后一个方向必须出现在 [min_end, max_end] 帧之前，整个指令必须在 MOTION_WINDOW 帧内完成。
## 成功返回“指令完成时刻距今多少帧”（越小越新），失败返回 -1。
func find_motion(seq: Array, facing: int, min_end: int, max_end: int) -> int:
	var n := seq.size()
	for end_ago in range(maxi(0, min_end), mini(max_end, SIZE - 1) + 1):
		if not seq[n - 1].has(get_dir(end_ago, facing)):
			continue
		var cur := end_ago
		var ok := true
		for i in range(n - 2, -1, -1):
			var found := -1
			for ago in range(cur + 1, mini(end_ago + C.MOTION_WINDOW, SIZE - 1) + 1):
				if seq[i].has(get_dir(ago, facing)):
					found = ago
					break
			if found < 0:
				ok = false
				break
			cur = found
		if ok:
			return end_ago
	return -1


func save_state() -> Dictionary:
	return {"held": held.duplicate(), "frame": frame, "consumed": consumed.duplicate()}


func load_state(s: Dictionary) -> void:
	held = s.held.duplicate()
	frame = s.frame
	consumed = s.consumed.duplicate()
