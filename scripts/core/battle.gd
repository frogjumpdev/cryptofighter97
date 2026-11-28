## 一场对局：两个角色 + 飞行道具 + 镜头 + 帧数条。
## step() 每调用一次 = 游戏前进 1 帧（1/60 秒），和渲染完全分开。
extends RefCounted

const C = preload("res://scripts/core/consts.gd")
const Fighter = preload("res://scripts/core/fighter.gd")

const METER_LEN := 150

var fighters: Array = []
var projectiles: Array = []      # [{owner, x, y, vx, w, h, life, hb}]
var frame := 0
var cam_x := 0                   # 镜头中心（子像素）
var round_over := 0              # >0 时为 K.O. 后的倒计时
var winner := -2                 # -2 = 进行中, -1 = 平局, 0/1 = 胜者
var training_refill := true      # 练习模式：脱离连段后自动回满血

# 帧数条 & 有利帧测量
var meter: Array = [[], []]
var meter_active := false
var idle_count := 0
var last_busy: Array = [-1, -1]
var seq_contact := false
var advantage := 0
var has_advantage := false
var free_frames: Array = [0, 0]

# 本帧发生的事件（命中/防御/抵消），给渲染层做特效用，不存档
var events: Array = []


func _init(data_p1: Dictionary, data_p2: Dictionary) -> void:
	for i in 2:
		var f := Fighter.new()
		f.setup(data_p1 if i == 0 else data_p2, i)
		fighters.append(f)
	reset_round()


func reset_round() -> void:
	fighters[0].reset(C.STAGE_W / 2 - 50, 1)
	fighters[1].reset(C.STAGE_W / 2 + 50, -1)
	projectiles.clear()
	cam_x = C.STAGE_W * C.SUB / 2
	round_over = 0
	winner = -2
	meter = [[], []]
	meter_active = false
	has_advantage = false


func step(input_p1: int, input_p2: int) -> void:
	frame += 1
	events.clear()
	var a: Fighter = fighters[0]
	var b: Fighter = fighters[1]
	a.input.push(input_p1)
	b.input.push(input_p2)

	# 双方都处于顿帧（hitstop）的帧不计入帧数条
	var frozen: bool = a.hitstop > 0 and b.hitstop > 0

	# 1. 各自的状态机（出招、移动、受击硬直倒数……）
	_update_threat()
	a.tick()
	b.tick()

	# 2. 飞行道具
	for f in fighters:
		for req in f.spawn_requests:
			projectiles.append({
				"owner": f.index,
				"x": f.x + req.x * f.facing,   # 飞行道具的 x/y 是中心点
				"y": f.y + req.y,
				"vx": req.vx * f.facing,
				"w": req.w, "h": req.h, "life": req.life, "hb": req,
			})
	for p in projectiles:
		p.x += p.vx
		p.life -= 1
	projectiles = projectiles.filter(func(p): return p.life > 0 and p.x > -C.SCREEN_W * C.SUB and p.x < (C.STAGE_W + C.SCREEN_W) * C.SUB)

	# 3. 场地边界、推挤框、朝向、镜头
	_clamp_with_corner_push(a, b)
	_clamp_with_corner_push(b, a)
	_resolve_push()
	for f in fighters:
		var o: Fighter = fighters[1 - f.index]
		if f.is_neutral() and f.x != o.x:
			f.facing = 1 if o.x > f.x else -1
	cam_x = clampi((a.x + b.x) / 2, C.SCREEN_W * C.SUB / 2, (C.STAGE_W - C.SCREEN_W / 2) * C.SUB)

	# 4. 命中判定
	_collide()
	for f in fighters:
		f.projectile_count = 0
	for p in projectiles:
		fighters[p.owner].projectile_count += 1

	# 5. 回合 / 练习模式
	_round_logic()
	_update_meter(frozen)


## 近身防御：对手的攻击还没结束、或对方飞行道具正在飞过来时，按后 = 原地防御而不是后退
func _update_threat() -> void:
	for f in fighters:
		var o: Fighter = fighters[1 - f.index]
		var t := false
		if o.state == Fighter.State.ATTACK:
			var m := o.current_move()
			t = not m.hitboxes.is_empty() and o.move_frame <= m.active_to and absi(o.x - f.x) < 150 * C.SUB
		for p in projectiles:
			if p.owner != f.index and absi(p.x - f.x) < 150 * C.SUB and signi(f.x - p.x) == signi(p.vx):
				t = true
		f.threatened = t


# ---------------------------------------------------------------- 边界与推挤

func _bounds() -> Vector2i:
	var half := C.SCREEN_W * C.SUB / 2
	var lo := maxi(C.WALL_MARGIN * C.SUB, cam_x - half + C.WALL_MARGIN * C.SUB)
	var hi := mini((C.STAGE_W - C.WALL_MARGIN) * C.SUB, cam_x + half - C.WALL_MARGIN * C.SUB)
	return Vector2i(lo, hi)


## 把角色限制在场地/屏幕内。如果是被打退时撞墙，剩下的后退距离转给攻击方（角落推开）。
func _clamp_with_corner_push(f: Fighter, other: Fighter) -> void:
	var bd := _bounds()
	var before := f.x
	f.x = clampi(f.x, bd.x, bd.y)
	var blocked := before - f.x
	if f.knock_dx != 0 and blocked != 0 and signi(blocked) == signi(f.knock_dx):
		var transfer := blocked if absi(blocked) <= absi(f.knock_dx) else f.knock_dx
		other.x = clampi(other.x - transfer, bd.x, bd.y)


func _resolve_push() -> void:
	var a: Fighter = fighters[0]
	var b: Fighter = fighters[1]
	for _i in 2:
		var ra := a.get_pushbox()
		var rb := b.get_pushbox()
		if not ra.has_area() or not rb.has_area() or not ra.intersects(rb):
			return
		var overlap := mini(ra.end.x, rb.end.x) - maxi(ra.position.x, rb.position.x)
		var a_left := a.x < b.x or (a.x == b.x and a.facing > 0)
		var left: Fighter = a if a_left else b
		var right: Fighter = b if a_left else a
		var bd := _bounds()
		if left.x <= bd.x:
			right.x += overlap
		elif right.x >= bd.y:
			left.x -= overlap
		else:
			left.x -= overlap / 2
			right.x += overlap - overlap / 2
		left.x = clampi(left.x, bd.x, bd.y)
		right.x = clampi(right.x, bd.x, bd.y)


# ---------------------------------------------------------------- 命中判定

func _collide() -> void:
	# 飞行道具互相抵消
	var removed := {}
	for i in projectiles.size():
		for j in range(i + 1, projectiles.size()):
			var p: Dictionary = projectiles[i]
			var q: Dictionary = projectiles[j]
			if p.owner != q.owner and _proj_rect(p).intersects(_proj_rect(q)):
				removed[i] = true
				removed[j] = true
				events.append({"type": "clash", "x": (p.x + q.x) / 2, "y": (p.y + q.y) / 2, "heavy": false})

	# 先收集所有命中，再统一结算，这样双方同一帧打中对方就是“相杀”
	var hits := []
	for ai in 2:
		var att: Fighter = fighters[ai]
		var def: Fighter = fighters[1 - ai]
		if def.is_invuln():
			continue
		var hurts := def.get_hurtboxes()
		for h in att.get_hitboxes():
			var spot = _first_overlap(h.rect, hurts)
			if spot != null:
				hits.append({"att": att, "def": def, "hb": h.hb, "spot": spot, "proj": false})
				break
	for i in projectiles.size():
		if removed.has(i):
			continue
		var p: Dictionary = projectiles[i]
		var def: Fighter = fighters[1 - p.owner]
		if def.is_invuln():
			continue
		var spot = _first_overlap(_proj_rect(p), def.get_hurtboxes())
		if spot != null:
			removed[i] = true
			hits.append({"att": fighters[p.owner], "def": def, "hb": p.hb, "spot": spot, "proj": true, "vx": p.vx})

	for h in hits:
		var att: Fighter = h.att
		var def: Fighter = h.def
		var side: int
		if h.proj:
			side = -signi(h.vx)
		elif att.x != def.x:
			side = 1 if att.x > def.x else -1
		else:
			side = -att.facing
		var result := def.receive_hit(h.hb, side)
		if not h.proj:
			att.on_contact(h.hb, result, true)
		seq_contact = true
		events.append({"type": result, "x": h.spot.x, "y": h.spot.y, "heavy": h.hb.hitstop >= 10})

	if not removed.is_empty():
		var kept := []
		for i in projectiles.size():
			if not removed.has(i):
				kept.append(projectiles[i])
		projectiles = kept


func _proj_rect(p: Dictionary) -> Rect2i:
	return Rect2i(p.x - p.w / 2, p.y - p.h / 2, p.w, p.h)


## 返回第一个重叠区域的中心点（用来放打击火花），没有重叠返回 null
func _first_overlap(r: Rect2i, list: Array):
	for o in list:
		if r.intersects(o):
			var c := r.intersection(o)
			return Vector2i(c.position.x + c.size.x / 2, c.position.y + c.size.y / 2)
	return null


# ---------------------------------------------------------------- 回合 & 练习模式

func _round_logic() -> void:
	if round_over > 0:
		round_over -= 1
		if round_over == 0:
			reset_round()
		return
	var dead := [fighters[0].hp <= 0, fighters[1].hp <= 0]
	if dead[0] or dead[1]:
		winner = -1 if dead[0] and dead[1] else (1 if dead[0] else 0)
		round_over = 150
		return
	if not training_refill:
		return
	for f in fighters:
		var in_combo: bool = f.state == Fighter.State.HITSTUN or f.state == Fighter.State.LAUNCHED or f.state == Fighter.State.KNOCKDOWN
		free_frames[f.index] = 0 if in_combo else free_frames[f.index] + 1
		if free_frames[f.index] >= C.REFILL_DELAY:
			f.hp = f.data.hp


## 帧数条：从任一方离开自由状态开始记录，双方都恢复自由 20 帧后结束。
## 有利帧 = 对手最后一个不能动的帧 - 自己最后一个不能动的帧（以 P1 视角）。
func _update_meter(frozen: bool) -> void:
	var busy := [not fighters[0].is_neutral(), not fighters[1].is_neutral()]
	if not meter_active:
		if not (busy[0] or busy[1]):
			return
		meter_active = true
		meter = [[], []]
		last_busy = [-1, -1]
		idle_count = 0
		seq_contact = false
	if not frozen:   # 顿帧不计入帧数条（和《街霸6》一致）
		for i in 2:
			var code: int = fighters[i].meter_code()
			if fighters[i].is_invuln():
				code |= 16
			meter[i].append(code)
			if meter[i].size() > METER_LEN:
				meter[i].pop_front()
	for i in 2:
		if busy[i]:
			last_busy[i] = frame
	if busy[0] or busy[1]:
		idle_count = 0
		return
	idle_count += 1
	if idle_count == 1 and seq_contact and last_busy[0] >= 0 and last_busy[1] >= 0:
		advantage = last_busy[1] - last_busy[0]
		has_advantage = true
	if idle_count >= 20:
		meter_active = false


# ---------------------------------------------------------------- 存档 / 读档（练习模式 & 将来的回滚网战）

func save_state() -> Dictionary:
	return {
		"frame": frame, "cam_x": cam_x, "round_over": round_over, "winner": winner,
		"projectiles": projectiles.duplicate(true),
		"fighters": [fighters[0].save_state(), fighters[1].save_state()],
		"meter": meter.duplicate(true), "meter_active": meter_active, "idle_count": idle_count,
		"last_busy": last_busy.duplicate(), "seq_contact": seq_contact,
		"advantage": advantage, "has_advantage": has_advantage, "free_frames": free_frames.duplicate(),
	}


func load_state(s: Dictionary) -> void:
	frame = s.frame
	cam_x = s.cam_x
	round_over = s.round_over
	winner = s.winner
	projectiles = s.projectiles.duplicate(true)
	for i in 2:
		fighters[i].load_state(s.fighters[i])
	meter = s.meter.duplicate(true)
	meter_active = s.meter_active
	idle_count = s.idle_count
	last_busy = s.last_busy.duplicate()
	seq_contact = s.seq_contact
	advantage = s.advantage
	has_advantage = s.has_advantage
	free_frames = s.free_frames.duplicate()


## 用来验证确定性：同样的状态 + 同样的输入，哈希必须一致
func state_hash() -> int:
	var s := save_state()
	s.erase("meter")
	return var_to_str(s).hash()
