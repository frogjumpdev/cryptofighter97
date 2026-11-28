## 读取角色 JSON，校验并转换成游戏内部用的整数数据。
## JSON 里的坐标/速度都以“像素”为单位（可以写小数），这里统一乘以 SUB 变成整数。
extends RefCounted

const C = preload("res://scripts/core/consts.gd")

## 招式级默认值，每个判定框（hitbox）可以单独覆盖
const HIT_DEFAULTS := {
	"damage": 0,
	"hitstun": 0,
	"blockstun": 0,
	"hitstop": 8,
	"guard": "mid",          # mid = 上下段都能防，low = 只能蹲防，high = 只能站防（中段/跳攻击）
	"pushback": 6,           # 命中后对手被推开的距离（像素）
	"pushback_block": 9,     # 被防后对手被推开的距离（像素）
	"chip": 0,               # 被防时的削血
	"knockdown": false,
	"launch": null,          # {"vx": 像素/帧, "vy": 像素/帧}，命中后把对手打飞
}
const STANCES := ["stand", "crouch", "air"]


static func load_character(path: String) -> Dictionary:
	var f := FileAccess.open(path, FileAccess.READ)
	if f == null:
		return {"ok": false, "error": "打不开文件：%s" % path}
	var json := JSON.new()
	if json.parse(f.get_as_text()) != OK:
		return {"ok": false, "error": "%s 第 %d 行 JSON 格式错误：%s" % [path.get_file(), json.get_error_line(), json.get_error_message()]}
	if typeof(json.data) != TYPE_DICTIONARY:
		return {"ok": false, "error": "%s 顶层必须是对象 {}" % path.get_file()}
	var errors := PackedStringArray()
	var data := _build(json.data, errors)
	if errors.size() > 0:
		return {"ok": false, "error": "\n".join(errors)}
	return {"ok": true, "data": data}


static func _px(v) -> int:
	return int(round(float(v) * C.SUB))


static func _box(b: Dictionary) -> Dictionary:
	return {"x": _px(b.get("x", 0)), "y": _px(b.get("y", 0)), "w": _px(b.get("w", 0)), "h": _px(b.get("h", 0))}


static func _build(raw: Dictionary, errors: PackedStringArray) -> Dictionary:
	var d := {}
	d.name = str(raw.get("name", "无名"))
	d.hp = int(raw.get("hp", 1000))
	d.walk_f = _px(raw.get("walk_forward", 2.5))
	d.walk_b = _px(raw.get("walk_back", 2.0))
	var j: Dictionary = raw.get("jump", {})
	d.jump = {
		"prejump": int(j.get("prejump", 4)),
		"vy": _px(j.get("vy", -7.4)),
		"gravity": _px(j.get("gravity", 0.39)),
		"vx_forward": _px(j.get("vx_forward", 2.6)),
		"vx_back": _px(j.get("vx_back", 2.2)),
		"landing": int(j.get("landing", 3)),
	}
	d.gravity = d.jump.gravity

	d.boxes = {}
	var raw_boxes: Dictionary = raw.get("boxes", {})
	for s in STANCES:
		if not raw_boxes.has(s):
			errors.append("boxes 缺少 \"%s\"" % s)
			continue
		var rb: Dictionary = raw_boxes[s]
		var hurt := []
		for b in rb.get("hurt", []):
			hurt.append(_box(b))
		d.boxes[s] = {"hurt": hurt, "push": _box(rb.get("push", {}))}

	d.moves = {}
	d.special_order = []
	d.normal_order = []
	var command_normals := []
	var plain_normals := []
	var raw_moves: Dictionary = raw.get("moves", {})
	for id in raw_moves:
		var m := _build_move(str(id), raw_moves[id], d, errors)
		if m.is_empty():
			continue
		d.moves[id] = m
		if m.motion.size() > 0:
			d.special_order.append(id)       # JSON 里写在前面的必杀技优先级更高
		elif m.dir != 0:
			command_normals.append(id)       # 带方向的特殊普通技（如 6+重拳）优先于普通技
		else:
			plain_normals.append(id)
	d.normal_order = command_normals + plain_normals
	return d


static func _build_move(id: String, r: Dictionary, d: Dictionary, errors: PackedStringArray) -> Dictionary:
	var m := {"id": id, "name": str(r.get("name", id))}
	var inp: Dictionary = r.get("input", {})
	var button := str(inp.get("button", ""))
	if not C.BUTTON_BITS.has(button):
		errors.append("招式 %s：input.button 必须是 LP/LK/HP/HK/P/K 之一（现在是 \"%s\"）" % [id, button])
		return {}
	m.button = button
	m.button_mask = C.BUTTON_BITS[button]
	m.stance = str(inp.get("stance", "stand"))
	if not STANCES.has(m.stance):
		errors.append("招式 %s：input.stance 必须是 stand/crouch/air" % id)
		return {}
	m.dir = int(inp.get("dir", 0))
	m.motion_text = str(inp.get("motion", ""))
	m.motion = []
	for ch in m.motion_text:
		if not "12346789".contains(ch):
			errors.append("招式 %s：motion 只能由 1-9（除 5）组成，如 \"236\"" % id)
			return {}
		m.motion.append([int(ch)])

	for k in ["startup", "active", "recovery"]:
		if not r.has(k):
			errors.append("招式 %s：缺少 %s" % [id, k])
			return {}
	m.startup = int(r.startup)
	m.active = int(r.active)
	m.recovery = int(r.recovery)
	if m.startup < 1 or m.active < 0 or m.recovery < 0:
		errors.append("招式 %s：startup 至少为 1，active/recovery 不能为负" % id)
		return {}
	m.total = m.startup - 1 + m.active + m.recovery
	m.landing = int(r.get("landing", d.jump.landing))
	m.active_from = m.startup
	m.active_to = m.startup + m.active - 1

	var move_defaults := HIT_DEFAULTS.duplicate()
	if m.stance == "air":
		move_defaults.guard = "high"   # 跳攻击默认只能站着防
	for k in HIT_DEFAULTS:
		if r.has(k):
			move_defaults[k] = r[k]

	m.hitboxes = []
	for hb in r.get("hitboxes", []):
		var h := _box(hb)
		var fr: Array = hb.get("frames", [m.active_from, m.active_to])
		h.from = int(fr[0])
		h.to = int(fr[1])
		h.hit_id = int(hb.get("hit", 0))
		for k in HIT_DEFAULTS:
			h[k] = hb.get(k, move_defaults[k])
		h.damage = int(h.damage)
		h.hitstun = int(h.hitstun)
		h.blockstun = int(h.blockstun)
		h.hitstop = int(h.hitstop)
		h.chip = int(h.chip)
		h.pushback = _px(h.pushback)
		h.pushback_block = _px(h.pushback_block)
		h.knockdown = bool(h.knockdown)
		if h.launch != null:
			h.launch = {"vx": _px(h.launch.get("vx", 1.5)), "vy": _px(h.launch.get("vy", -4.0))}
		if not ["mid", "low", "high"].has(h.guard):
			errors.append("招式 %s：guard 必须是 mid/low/high" % id)
		m.hitboxes.append(h)
	m.guard = m.hitboxes[0].guard if m.hitboxes.size() > 0 else move_defaults.guard

	m.hurtboxes = []
	for hb in r.get("hurtboxes", []):
		var h := _box(hb)
		var fr: Array = hb.get("frames", [1, m.total])
		h.from = int(fr[0])
		h.to = int(fr[1])
		m.hurtboxes.append(h)

	var inv: Array = r.get("invuln", [0, 0])
	m.invuln_from = int(inv[0])
	m.invuln_to = int(inv[1])

	# 招式过程中的事件：在第 N 帧设定速度 / 发射飞行道具
	m.events = []
	for e in r.get("velocity", []):
		var ev := {"frame": int(e.get("frame", 1))}
		if e.has("vx"):
			ev.vx = _px(e.vx)
		if e.has("vy"):
			ev.vy = _px(e.vy)
		m.events.append(ev)
	m.requires_no_projectile = false
	if r.has("projectile"):
		var p: Dictionary = r.projectile
		var proj := _box(p)
		proj.vx = _px(p.get("vx", 3.5))
		proj.life = int(p.get("life", 150))
		for k in HIT_DEFAULTS:
			proj[k] = p.get(k, move_defaults[k])
		proj.damage = int(proj.damage)
		proj.hitstun = int(proj.hitstun)
		proj.blockstun = int(proj.blockstun)
		proj.hitstop = int(proj.hitstop)
		proj.chip = int(proj.chip)
		proj.pushback = _px(proj.pushback)
		proj.pushback_block = _px(proj.pushback_block)
		proj.knockdown = bool(proj.knockdown)
		proj.hit_id = 0
		if proj.launch != null:
			proj.launch = {"vx": _px(proj.launch.get("vx", 1.5)), "vy": _px(proj.launch.get("vy", -4.0))}
		m.events.append({"frame": int(p.get("frame", m.startup)), "projectile": proj})
		m.requires_no_projectile = true   # 场上已有自己的飞行道具时不能再发
		m.projectile = proj

	var cancel: Dictionary = r.get("cancel", {})
	var cw: Array = cancel.get("window", [0, -1])
	m.cancel_from = int(cw[0])
	m.cancel_to = int(cw[1])
	m.cancel_into = cancel.get("into", [])

	_compute_frame_advantage(m)
	m.input_text = _input_text(m)
	return m


## 理论帧数：假设在判定出现的第一帧命中。
## 攻击方命中后还要动 (total - 命中帧) 帧，对手要硬直 hitstun / blockstun 帧，差值就是有利帧。
## 多段技按最后一段（hit 编号最大）算；同一段有多个判定框时按最早出现的算。
static func _compute_frame_advantage(m: Dictionary) -> void:
	m.on_hit_text = "-"
	m.on_block_text = "-"
	var first = null
	if m.hitboxes.size() > 0:
		first = m.hitboxes[0]
		for h in m.hitboxes:
			if h.hit_id > first.hit_id or (h.hit_id == first.hit_id and h.from < first.from):
				first = h
	elif m.has("projectile"):
		m.on_hit_text = "飞道具"
		m.on_block_text = "飞道具"
		return
	if first == null:
		return
	if m.stance == "air":
		m.on_hit_text = "看落地"
		m.on_block_text = "看落地"
		return
	var remaining: int = m.total - first.from
	# 带 * 的招式结束时还在空中，实际还要加上落地硬直
	var airborne_mark := ""
	for e in m.events:
		if e.has("vy") and e.vy < 0:
			airborne_mark = "*"
	m.on_block_text = _signed(first.blockstun - remaining) + airborne_mark
	if first.knockdown or first.launch != null:
		m.on_hit_text = "倒地"
	else:
		m.on_hit_text = _signed(first.hitstun - remaining) + airborne_mark


static func _signed(v: int) -> String:
	return ("+%d" % v) if v > 0 else str(v)


static func _input_text(m: Dictionary) -> String:
	var b: String = m.button
	if m.motion_text != "":
		return m.motion_text + b
	if m.stance == "air":
		return "j." + b
	if m.stance == "crouch":
		return "2" + b
	if m.dir != 0:
		return str(m.dir) + b
	return "5" + b
