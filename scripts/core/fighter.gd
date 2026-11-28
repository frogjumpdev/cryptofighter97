## 一个角色的全部状态与逻辑（状态机）。
## 只保存整数/字符串/布尔，save_state() 可以完整存档，用于练习模式读档和以后的回滚网战。
##
## 坐标系：x 向右为正，y 向上为负，y = 0 是地面。单位是子像素（1 像素 = C.SUB）。
## 招式数据里的 x 以“角色前方”为正，朝左时自动镜像。
extends RefCounted

const C = preload("res://scripts/core/consts.gd")
const InputBuffer = preload("res://scripts/core/input_buffer.gd")

enum State { IDLE, WALK_F, WALK_B, CROUCH, PREJUMP, AIR, LANDING, ATTACK, FALL, HITSTUN, BLOCKSTUN, LAUNCHED, KNOCKDOWN, KO }

const STATE_NAMES := {
	State.IDLE: "站立", State.WALK_F: "前进", State.WALK_B: "后退", State.CROUCH: "下蹲",
	State.PREJUMP: "起跳", State.AIR: "空中", State.LANDING: "落地", State.ATTACK: "出招",
	State.FALL: "下落", State.HITSTUN: "受击硬直", State.BLOCKSTUN: "防御硬直",
	State.LAUNCHED: "被打飞", State.KNOCKDOWN: "倒地", State.KO: "K.O.",
}

## 帧数条（frame meter）里的分类
enum Meter { FREE, STARTUP, ACTIVE, RECOVERY, STUN, MOVE, DOWN }

const SAVE_KEYS := [
	"x", "y", "vx", "vy", "facing", "state", "state_frame", "move_id", "move_frame", "last_move_id",
	"hp", "stun", "stun_crouch", "hitstop", "hits_mask", "contact", "knock_vx", "knock_left",
	"air_attack_used", "jump_dir", "combo", "queued_move", "landing_left", "projectile_count",
]

var data: Dictionary
var index := 0
var input := InputBuffer.new()

var x := 0
var y := 0
var vx := 0
var vy := 0
var facing := 1
var state: int = State.IDLE
var state_frame := 0
var move_id := ""
var move_frame := 0
var last_move_id := ""
var hp := 1000
var stun := 0
var stun_crouch := false
var hitstop := 0
var hits_mask := 0          # 当前招式已经命中过的 hit_id（每个 hit_id 只能打中一次）
var contact := ""           # 当前招式是否已接触："hit" / "block" / ""
var knock_vx := 0
var knock_left := 0
var air_attack_used := false
var jump_dir := 8
var combo := 0              # 作为防守方被连了几下
var queued_move := ""       # 顿帧（hitstop）期间输入的取消，顿帧结束后立刻出招
var landing_left := 0
var projectile_count := 0

# 每帧临时数据（不存档，每帧由 battle 重新计算）
var spawn_requests := []
var knock_dx := 0
var threatened := false     # 对手正在出招/飞行道具接近：按后不会后退，而是原地防御（近身防御）


func setup(char_data: Dictionary, idx: int) -> void:
	data = char_data
	index = idx


func reset(start_x_px: int, face: int) -> void:
	x = start_x_px * C.SUB
	y = 0
	vx = 0
	vy = 0
	facing = face
	state = State.IDLE
	state_frame = 0
	move_id = ""
	move_frame = 0
	hp = data.hp
	stun = 0
	hitstop = 0
	hits_mask = 0
	contact = ""
	knock_vx = 0
	knock_left = 0
	combo = 0
	queued_move = ""
	landing_left = 0
	projectile_count = 0


func current_move() -> Dictionary:
	return data.moves.get(move_id, {})


func is_neutral() -> bool:
	return state <= State.CROUCH


func is_airborne() -> bool:
	return y < 0


func is_invuln() -> bool:
	if state == State.ATTACK:
		var m := current_move()
		return move_frame >= m.invuln_from and move_frame <= m.invuln_to and m.invuln_to > 0
	return false


# ---------------------------------------------------------------- 每帧逻辑

func tick() -> void:
	spawn_requests.clear()
	knock_dx = 0
	if hitstop > 0:
		hitstop -= 1
		# 顿帧期间也接受取消输入，顿帧结束后第一帧出招
		if state == State.ATTACK and queued_move == "":
			queued_move = _find_cancel()
		return

	state_frame += 1
	match state:
		State.ATTACK:
			if queued_move != "":
				var q := queued_move
				queued_move = ""
				_start_move(q)
			else:
				move_frame += 1
				var c := _find_cancel()
				if c != "":
					_start_move(c)
				elif move_frame > current_move().total:
					_end_move()
		State.HITSTUN, State.BLOCKSTUN:
			if stun > 0:
				stun -= 1
			else:
				state = State.IDLE
		State.PREJUMP:
			var d := input.get_dir(0, facing)
			if d >= 7:
				jump_dir = d
			if state_frame >= data.jump.prejump:
				_takeoff()
		State.LANDING:
			if landing_left > 0:
				landing_left -= 1
			else:
				state = State.IDLE
		State.KNOCKDOWN:
			if state_frame >= C.KNOCKDOWN_FRAMES:
				_set_state(State.IDLE)

	if is_neutral() or (state == State.AIR and not air_attack_used):
		_neutral_actions()
	_apply_move_events()
	_physics()


func _set_state(s: int) -> void:
	state = s
	state_frame = 0


func _neutral_actions() -> void:
	var airborne := is_airborne()
	var mv := "" if airborne else _find_special([])
	if mv == "":
		mv = _find_normal(airborne, [])
	if mv != "":
		_start_move(mv)
		return
	if airborne:
		return
	var d := input.get_dir(0, facing)
	var next := State.IDLE
	if d >= 7:
		jump_dir = d
		_set_state(State.PREJUMP)
		return
	elif d <= 3:
		next = State.CROUCH
	elif d == 6:
		next = State.WALK_F
	elif d == 4:
		next = State.IDLE if threatened else State.WALK_B
	if next != state:
		_set_state(next)


## 必杀技识别。allowed 非空时只在这些招式里找（用于取消）。
func _find_special(allowed: Array) -> String:
	var best := ""
	var best_end := 9999
	var best_press := Vector2i(-1, 0)
	for id in data.special_order:
		var m: Dictionary = data.moves[id]
		if allowed.size() > 0 and not _allowed(allowed, id, m):
			continue
		if m.requires_no_projectile and projectile_count > 0:
			continue
		var press := input.find_press(m.button_mask, C.INPUT_BUFFER)
		if press.x < 0:
			continue
		var end := input.find_motion(m.motion, facing, press.x - 2, press.x + C.MOTION_LATE)
		# 多个指令同时成立时（如 前走接 236 也包含 623），取最后完成的那个
		if end >= 0 and end < best_end:
			best = id
			best_end = end
			best_press = press
	if best != "":
		input.consume(best_press.y, best_press.x)
	return best


func _find_normal(airborne: bool, allowed: Array) -> String:
	if airborne and air_attack_used:
		return ""
	var d := input.get_dir(0, facing)
	var stance := "air" if airborne else ("crouch" if d <= 3 else "stand")
	for bit in [C.HK, C.HP, C.LK, C.LP]:
		var press := input.find_press(bit, C.INPUT_BUFFER)
		if press.x < 0:
			continue
		for id in data.normal_order:
			var m: Dictionary = data.moves[id]
			if (m.button_mask & bit) == 0 or m.stance != stance:
				continue
			if m.dir != 0 and m.dir != d:
				continue
			if allowed.size() > 0 and not _allowed(allowed, id, m):
				continue
			input.consume(bit, press.x)
			return id
	return ""


func _allowed(allowed: Array, id: String, m: Dictionary) -> bool:
	if allowed.has(id):
		return true
	return allowed.has("special") and m.motion.size() > 0


## 取消：当前招式已接触（命中或被防）且处在取消窗口内时，可以取消成 cancel.into 里的招式
func _find_cancel() -> String:
	var m := current_move()
	if contact == "" or m.cancel_into.is_empty():
		return ""
	if move_frame < m.cancel_from or move_frame > m.cancel_to:
		return ""
	var c := _find_special(m.cancel_into)
	if c == "":
		c = _find_normal(is_airborne(), m.cancel_into)
	return c


func _start_move(id: String) -> void:
	var m: Dictionary = data.moves[id]
	move_id = id
	last_move_id = id
	move_frame = 1
	hits_mask = 0
	contact = ""
	queued_move = ""
	if m.stance == "air":
		air_attack_used = true
	else:
		vx = 0
	_set_state(State.ATTACK)


func _end_move() -> void:
	var m := current_move()
	move_id = ""
	if is_airborne():
		_set_state(State.AIR if m.stance == "air" else State.FALL)
		landing_left = m.landing
	else:
		_set_state(State.IDLE)


func _apply_move_events() -> void:
	if state != State.ATTACK:
		return
	for e in current_move().events:
		if e.frame != move_frame:
			continue
		if e.has("vx"):
			vx = e.vx * facing
		if e.has("vy"):
			vy = e.vy
		if e.has("projectile"):
			spawn_requests.append(e.projectile)


func _takeoff() -> void:
	var col := (jump_dir - 1) % 3   # 0 = 后跳, 1 = 垂直跳, 2 = 前跳
	match col:
		0:
			vx = -data.jump.vx_back * facing
		1:
			vx = 0
		2:
			vx = data.jump.vx_forward * facing
	vy = data.jump.vy
	air_attack_used = false
	_set_state(State.AIR)


func _physics() -> void:
	match state:
		State.WALK_F:
			x += data.walk_f * facing
		State.WALK_B:
			x -= data.walk_b * facing
		State.ATTACK, State.AIR, State.FALL, State.LAUNCHED:
			x += vx
	if knock_left > 0:
		knock_dx = knock_vx
		x += knock_vx
		knock_left -= 1
	if y < 0 or vy < 0:
		y += vy
		vy += data.gravity
		if y >= 0:
			_land()


func _land() -> void:
	y = 0
	vy = 0
	match state:
		State.AIR, State.FALL:
			vx = 0
			_start_landing(landing_left if state == State.FALL else data.jump.landing)
		State.ATTACK:
			if current_move().stance == "air":
				vx = 0
				_start_landing(data.jump.landing)
				move_id = ""
			else:
				vx = 0
		State.LAUNCHED:
			vx = 0
			_set_state(State.KO if hp <= 0 else State.KNOCKDOWN)
		_:
			vx = 0


func _start_landing(frames: int) -> void:
	if frames <= 0:
		_set_state(State.IDLE)
		return
	_set_state(State.LANDING)
	landing_left = frames - 1


# ---------------------------------------------------------------- 判定框

## 把角色本地坐标的框（前方为正）转成世界坐标 Rect2i
func world_box(b: Dictionary) -> Rect2i:
	var left: int = x + b.x if facing > 0 else x - b.x - b.w
	return Rect2i(left, y + b.y, b.w, b.h)


func hurt_stance() -> String:
	if is_airborne():
		return "air"
	if state == State.CROUCH:
		return "crouch"
	if state == State.ATTACK and current_move().stance == "crouch":
		return "crouch"
	if (state == State.HITSTUN or state == State.BLOCKSTUN) and stun_crouch:
		return "crouch"
	return "stand"


## 受击框（不考虑无敌，无敌在 is_invuln 里判断）
func get_hurtboxes() -> Array:
	if state == State.LAUNCHED or state == State.KNOCKDOWN or state == State.KO:
		return []
	var out := []
	for b in data.boxes[hurt_stance()].hurt:
		out.append(world_box(b))
	if state == State.ATTACK:
		for b in current_move().hurtboxes:
			if move_frame >= b.from and move_frame <= b.to:
				out.append(world_box(b))
	return out


## 当前帧有效的攻击框：[{rect, hb, spent}]
## include_spent = true 时也返回已经打中过的框（只用于画面显示，spent = true）
func get_hitboxes(include_spent := false) -> Array:
	var out := []
	if state != State.ATTACK:
		return out
	for hb in current_move().hitboxes:
		if move_frame < hb.from or move_frame > hb.to:
			continue
		var spent: bool = (hits_mask & (1 << hb.hit_id)) != 0
		if include_spent or not spent:
			out.append({"rect": world_box(hb), "hb": hb, "spent": spent})
	return out


func get_pushbox() -> Rect2i:
	if state == State.LAUNCHED:
		return Rect2i()
	var s := "crouch" if state == State.KNOCKDOWN or state == State.KO else hurt_stance()
	return world_box(data.boxes[s].push)


# ---------------------------------------------------------------- 命中处理

## 被攻击。attacker_side：攻击来自哪一边（+1 = 右边）。返回 "hit" 或 "block"。
func receive_hit(hb: Dictionary, attacker_side: int) -> String:
	var bits := input.get_held(0)
	var crouching := (bits & C.DOWN) != 0 and (bits & C.UP) == 0
	if _can_block(hb.guard, attacker_side, bits, crouching):
		_set_state(State.BLOCKSTUN)
		stun = hb.blockstun
		stun_crouch = crouching
		hp = maxi(0, hp - hb.chip)
		hitstop = maxi(hitstop, hb.hitstop)
		_start_knock(-attacker_side, hb.pushback_block)
		combo = 0
		move_id = ""
		queued_move = ""
		return "block"

	var in_combo := state == State.HITSTUN or state == State.LAUNCHED
	combo = combo + 1 if in_combo else 1
	# 连段伤害修正：第 3 下开始每下 -10%，最低 50%
	var scale := clampi(100 - 10 * (combo - 2), 50, 100)
	hp = maxi(0, hp - hb.damage * scale / 100)
	hitstop = maxi(hitstop, hb.hitstop)
	var was_crouch := hurt_stance() == "crouch"
	move_id = ""
	queued_move = ""
	knock_left = 0
	if is_airborne() or hb.knockdown or hb.launch != null or hp <= 0:
		var l = hb.launch if hb.launch != null else {"vx": 150, "vy": -400}
		if not is_airborne() and hb.launch == null:
			l = {"vx": 100, "vy": -250}   # 地面扫倒：小幅弹起后倒地
		_set_state(State.LAUNCHED)
		vx = -attacker_side * l.vx
		vy = l.vy
		if y == 0:
			y = -1   # 离地，交给重力
	else:
		_set_state(State.HITSTUN)
		stun = hb.hitstun
		stun_crouch = was_crouch
		vx = 0
		_start_knock(-attacker_side, hb.pushback)
	return "hit"


func _can_block(guard: String, attacker_side: int, bits: int, crouching: bool) -> bool:
	if is_airborne():
		return false
	if state == State.BLOCKSTUN:
		pass   # 防御硬直中自动继续防御（只需要站/蹲对）
	elif is_neutral():
		var away := C.LEFT if attacker_side > 0 else C.RIGHT
		if (bits & away) == 0 or (bits & (C.LEFT | C.RIGHT)) == (C.LEFT | C.RIGHT):
			return false
	else:
		return false
	match guard:
		"low":
			return crouching
		"high":
			return not crouching
	return true


func _start_knock(dir: int, distance: int) -> void:
	knock_vx = dir * distance / C.KNOCK_FRAMES
	knock_left = C.KNOCK_FRAMES


## 攻击方：自己的攻击框打中了（或被防了）
func on_contact(hb: Dictionary, result: String, add_hitstop: bool) -> void:
	hits_mask |= 1 << hb.hit_id
	contact = result
	if add_hitstop:
		hitstop = maxi(hitstop, hb.hitstop)


# ---------------------------------------------------------------- 调试 / 帧数条

func meter_code() -> int:
	match state:
		State.ATTACK:
			var m := current_move()
			if move_frame < m.active_from:
				return Meter.STARTUP
			if move_frame <= m.active_to:
				return Meter.ACTIVE
			return Meter.RECOVERY
		State.FALL:
			return Meter.RECOVERY
		State.HITSTUN, State.BLOCKSTUN:
			return Meter.STUN
		State.PREJUMP, State.AIR, State.LANDING:
			return Meter.MOVE
		State.LAUNCHED, State.KNOCKDOWN, State.KO:
			return Meter.DOWN
	return Meter.FREE


func save_state() -> Dictionary:
	var s := {}
	for k in SAVE_KEYS:
		s[k] = get(k)
	s.input = input.save_state()
	return s


func load_state(s: Dictionary) -> void:
	for k in SAVE_KEYS:
		set(k, s[k])
	input.load_state(s.input)
