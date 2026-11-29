## 主场景：读键盘/手柄 → 每帧推进对局（固定 60 帧/秒）→ 画灰盒角色、判定框和练习模式界面。
## 这里只负责“表现”，所有游戏逻辑都在 scripts/core/ 里。
##
## 画面按 384×216 的原生像素绘制（一个单位 = 一个像素），引擎再按整数倍放大到浏览器窗口，
## 所以所有坐标都用整数，线框用 1 像素的实心矩形拼，文字只用像素字体的 12px 或其整数倍。
extends Node2D

const C = preload("res://scripts/core/consts.gd")
const Battle = preload("res://scripts/core/battle.gd")
const Fighter = preload("res://scripts/core/fighter.gd")
const MoveData = preload("res://scripts/core/move_data.gd")
const Dummy = preload("res://scripts/core/dummy.gd")
const InputBuffer = preload("res://scripts/core/input_buffer.gd")
const InputSetup = preload("res://scripts/input_setup.gd")
const SpriteSheet = preload("res://scripts/sprite_sheet.gd")

const DATA_PATH := "res://data/greybox_fighter.json"
const FONT_PATH := "res://fonts/fusion-pixel-12px-proportional-zh_hans.otf"
const SPRITE_PATH := "res://art/fighter/fighter.json"   # 3D 转像素生成的精灵图（见 art_src/）
const PALETTES := ["p1", "p2"]
const FS := 12          # 像素字体的设计尺寸。只用 12 / 24 / 36 这样的整数倍才清晰
const LINE := 12        # 行距
const W := C.SCREEN_W
const H := C.SCREEN_H
const ACTIONS := [["up", C.UP], ["down", C.DOWN], ["left", C.LEFT], ["right", C.RIGHT],
	["lp", C.LP], ["lk", C.LK], ["hp", C.HP], ["hk", C.HK]]

var col_player := [Color("4a90e2"), Color("e2574a")]
var col_accent := [Color("b4dcff"), Color("ffc2b5")]
var col_text := Color("dfe3ee")
var col_dim := Color("7d8396")
var col_title := Color("ffd54a")
var col_hurt := Color(0.25, 0.95, 0.4)
var col_hit := Color(1.0, 0.22, 0.28)
var col_push := Color(1.0, 0.85, 0.2)
var col_invuln := Color(0.45, 0.75, 1.0)
var meter_colors := {
	Fighter.Meter.FREE: Color("2c2f3a"), Fighter.Meter.STARTUP: Color("35c46a"),
	Fighter.Meter.ACTIVE: Color("ef4352"), Fighter.Meter.RECOVERY: Color("3b7fe0"),
	Fighter.Meter.STUN: Color("f0c43c"), Fighter.Meter.MOVE: Color("2aa6a0"),
	Fighter.Meter.DOWN: Color("8b5cc9"),
}

var battle: Battle
var load_error := ""
var font: Font
var sheet = null            # 精灵图；没有时退回色块画法

var show_boxes := false     # 判定框（按 1 显示）
var show_help := true
var table_page := -1         # 帧数表：-1 = 关闭，0、1… = 页码（Tab 翻页）
var paused := false
var focus_paused := false    # 浏览器失去焦点（切到别的标签页等）时自动暂停
var step_once := false
var slow := false
var slow_tick := 0
var dummy_mode: int = Dummy.Mode.BLOCK
var saved_state = null
var toast := ""
var toast_time := 0

# 纯表现用（不影响游戏逻辑，不存档）
var sparks := []
var shake := 0
var history := []
var last_bits := 0
var latched := [0, 0]        # 两个逻辑帧之间按下过的键（见 _input）
var combo_show := [{"n": 0, "t": 0}, {"n": 0, "t": 0}]
var _cam_left := 0
var _off := Vector2.ZERO

## 测试/录像用：非空时按顺序代替 P1 的输入
var input_script: Array = []


func _ready() -> void:
	InputSetup.setup()
	font = _load_pixel_font()
	var s = SpriteSheet.load_sheet(SPRITE_PATH)
	if s.ok:
		sheet = s
	else:
		push_warning(s.error + "，改用色块画角色")
	_reload(true)


## 像素字体：关掉抗锯齿、微调和亚像素定位，每个像素都落在整数位置上
func _load_pixel_font() -> Font:
	var f = load(FONT_PATH)
	if not (f is FontFile):
		push_error("找不到像素字体 " + FONT_PATH)
		return ThemeDB.fallback_font
	f.antialiasing = TextServer.FONT_ANTIALIASING_NONE
	f.hinting = TextServer.HINTING_NONE
	f.subpixel_positioning = TextServer.SUBPIXEL_POSITIONING_DISABLED
	f.generate_mipmaps = false
	f.multichannel_signed_distance_field = false
	return f


func _reload(first: bool) -> void:
	var r := MoveData.load_character(DATA_PATH)
	if not r.ok:
		load_error = r.error
		push_error(r.error)
		if not first:
			_toast("招式数据有错误，仍在使用旧数据")
		return
	load_error = ""
	var refill := battle.training_refill if battle != null else true
	battle = Battle.new(r.data, r.data)
	battle.training_refill = refill
	saved_state = null
	history.clear()
	table_page = -1
	if not first:
		_toast("已重新载入招式数据")


func _toast(s: String) -> void:
	toast = s
	toast_time = 120


## 网页里画面失去焦点（切标签页、点了地址栏等）时键盘事件就收不到了，所以自动暂停。
## 网页版发的是 WM_WINDOW_FOCUS_*（画布的 focus/blur），桌面版发的是 APPLICATION_FOCUS_*，两种都处理。
func _notification(what: int) -> void:
	if what == NOTIFICATION_WM_WINDOW_FOCUS_OUT or what == NOTIFICATION_APPLICATION_FOCUS_OUT:
		focus_paused = true
	elif what == NOTIFICATION_WM_WINDOW_FOCUS_IN or what == NOTIFICATION_APPLICATION_FOCUS_IN:
		focus_paused = false


# ---------------------------------------------------------------- 主循环（固定 60 帧）

func _physics_process(_delta: float) -> void:
	if toast_time > 0:
		toast_time -= 1
	if battle == null or focus_paused or (paused and not step_once):
		latched = [0, 0]   # 暂停期间的按键不留到恢复以后
		return
	if slow and not step_once:
		slow_tick += 1
		if slow_tick % 4 != 0:
			return
	step_once = false

	var p1 := _read_player(0)
	if not input_script.is_empty():
		p1 = input_script.pop_front()
	var p2 := _read_player(1) if dummy_mode == Dummy.Mode.HUMAN else Dummy.get_input(battle, 1, dummy_mode)
	latched = [0, 0]
	battle.step(p1, p2)

	_record_history(p1)
	for e in battle.events:
		sparks.append({"x": e.x, "y": e.y, "type": e.type, "heavy": e.heavy, "t": 0})
		if e.heavy and e.type == "hit":
			shake = 8
	for s in sparks:
		s.t += 1
	sparks = sparks.filter(func(s): return s.t < 10)
	if shake > 0:
		shake -= 1
	for i in 2:
		var def: Fighter = battle.fighters[1 - i]
		if def.combo >= 2 and (def.state == Fighter.State.HITSTUN or def.state == Fighter.State.LAUNCHED):
			combo_show[i] = {"n": def.combo, "t": 70}
		elif combo_show[i].t > 0:
			combo_show[i].t -= 1


func _process(_delta: float) -> void:
	queue_redraw()


## 按键事件一到就记下来。浏览器掉帧时，一次短按可能在同一帧里“按下又松开”，
## 只在逻辑帧里查“现在是否按住”会漏掉这次按键（连段会断）。
func _input(event: InputEvent) -> void:
	if event is InputEventMouseMotion or event.is_echo():
		return
	for p in 2:
		var pre := "p%d_" % (p + 1)
		for a in ACTIONS:
			if event.is_action_pressed(pre + a[0]):
				latched[p] |= a[1]


## 本逻辑帧的输入 = 现在按住的键 + 上一逻辑帧之后按下过的键
func _read_player(p: int) -> int:
	var pre := "p%d_" % (p + 1)
	var bits: int = latched[p]
	latched[p] = 0
	for a in ACTIONS:
		if Input.is_action_pressed(pre + a[0]):
			bits |= a[1]
	return bits


func _record_history(bits: int) -> void:
	var f: Fighter = battle.fighters[0]
	var d := InputBuffer.dir_from_bits(bits)
	if f.facing < 0:
		d = InputBuffer.mirror_dir(d)
	var pressed := bits & ~last_bits & (C.LP | C.LK | C.HP | C.HK)
	last_bits = bits
	if not history.is_empty() and history[0].dir == d and pressed == 0:
		history[0].frames += 1
	else:
		history.push_front({"dir": d, "buttons": pressed, "frames": 1})
		if history.size() > 9:
			history.pop_back()


## 练习功能用数字键（功能键 F1~F10 也可以，浏览器里不会触发刷新等默认操作）
func _unhandled_input(event: InputEvent) -> void:
	if not (event is InputEventKey) or not event.pressed or event.echo:
		return
	match event.keycode:
		KEY_1, KEY_F1:
			show_boxes = not show_boxes
		KEY_2, KEY_F2:
			paused = not paused
		KEY_3, KEY_F3:
			paused = true
			step_once = true
		KEY_4, KEY_F4:
			dummy_mode = (dummy_mode + 1) % Dummy.MODE_NAMES.size()
			_toast("P2：" + Dummy.MODE_NAMES[dummy_mode])
		KEY_5, KEY_F5:
			_reload(false)
		KEY_6, KEY_F6:
			if battle != null:
				battle.reset_round()
				history.clear()
		KEY_7, KEY_F7:
			slow = not slow
		KEY_8, KEY_F8:
			if battle != null:
				battle.training_refill = not battle.training_refill
				_toast("自动回血：" + ("开" if battle.training_refill else "关"))
		KEY_9, KEY_F9:
			if battle != null:
				saved_state = battle.save_state()
				_toast("已存档当前局面（0 读档）")
		KEY_0, KEY_F10:
			if battle != null and saved_state != null:
				battle.load_state(saved_state)
				sparks.clear()
		KEY_TAB:
			table_page += 1
			if battle == null or table_page >= _table_page_count():
				table_page = -1
		KEY_H:
			show_help = not show_help
		KEY_ENTER:
			var full := DisplayServer.window_get_mode() == DisplayServer.WINDOW_MODE_FULLSCREEN
			DisplayServer.window_set_mode(DisplayServer.WINDOW_MODE_WINDOWED if full else DisplayServer.WINDOW_MODE_FULLSCREEN)
		KEY_ESCAPE:
			show_help = false
			table_page = -1


# ---------------------------------------------------------------- 绘制：基础工具

func _to_screen(x_sub: int, y_sub: int) -> Vector2:
	return Vector2(floori(x_sub / float(C.SUB)) - _cam_left, C.GROUND_SCREEN_Y + floori(y_sub / float(C.SUB))) + _off


func _rect(r: Rect2i) -> Rect2:
	var a := _to_screen(r.position.x, r.position.y)
	var b := _to_screen(r.end.x, r.end.y)
	return Rect2(a, b - a)


func _local(f: Fighter, x: float, y: float, w: float, h: float) -> Rect2:
	return _rect(f.world_box({"x": int(x * C.SUB), "y": int(y * C.SUB), "w": int(w * C.SUB), "h": int(h * C.SUB)}))


## 1 像素线框（用实心矩形拼，避免线条落在半像素上发虚）
func _outline(r: Rect2, c: Color) -> void:
	if r.size.x < 1 or r.size.y < 1:
		return
	draw_rect(Rect2(r.position.x, r.position.y, r.size.x, 1), c)
	draw_rect(Rect2(r.position.x, r.end.y - 1, r.size.x, 1), c)
	draw_rect(Rect2(r.position.x, r.position.y + 1, 1, r.size.y - 2), c)
	draw_rect(Rect2(r.end.x - 1, r.position.y + 1, 1, r.size.y - 2), c)


func _box(r: Rect2, c: Color, fill_alpha: float) -> void:
	draw_rect(r, Color(c.r, c.g, c.b, fill_alpha))
	_outline(r, c)


## 文字：pos 是基线位置。带 1 像素（放大时按倍数）黑色投影，压在场景上也看得清
func _text(pos: Vector2, s: String, col := Color.WHITE, align := HORIZONTAL_ALIGNMENT_LEFT, width := -1.0, scale := 1) -> void:
	var size := FS * scale
	draw_string(font, pos + Vector2(scale, scale), s, align, width, size, Color(0, 0, 0, 0.85))
	draw_string(font, pos, s, align, width, size, col)


func _text_w(s: String, scale := 1) -> float:
	return font.get_string_size(s, HORIZONTAL_ALIGNMENT_LEFT, -1, FS * scale).x


## 超出宽度的文字截断成“…”
func _fit(s: String, max_w: float) -> String:
	if _text_w(s) <= max_w:
		return s
	while s.length() > 1 and _text_w(s + "…") > max_w:
		s = s.left(-1)
	return s + "…"


func _panel(r: Rect2, alpha := 0.96) -> void:
	draw_rect(r, Color(0.04, 0.04, 0.07, alpha))
	_outline(r, Color("3a3f50"))


## 屏幕中央的提示条
func _banner(y: float, s: String, col := Color.WHITE) -> void:
	var w := _text_w(s) + 12
	draw_rect(Rect2(floorf((W - w) / 2.0), y - 11, w, 15), Color(0, 0, 0, 0.75))
	_text(Vector2(0, y), s, col, HORIZONTAL_ALIGNMENT_CENTER, W)


# ---------------------------------------------------------------- 绘制：场景

func _draw() -> void:
	draw_rect(Rect2(0, 0, W, H), Color("16171d"))
	if battle == null:
		_text(Vector2(6, 16), "招式数据载入失败，修改后按 5 重新载入：", col_hit)
		draw_multiline_string(font, Vector2(6, 32), load_error, HORIZONTAL_ALIGNMENT_LEFT, W - 12, FS, -1, col_text)
		return

	_cam_left = floori(battle.cam_x / float(C.SUB)) - W / 2
	_off = Vector2(randi_range(-1, 1), randi_range(-1, 1)) if shake > 0 else Vector2.ZERO

	_draw_stage()
	for p in battle.projectiles:
		if sheet != null and sheet.has("fireball_proj"):
			var i: int = sheet.index_at("fireball_proj", battle.frame, true)
			sheet.draw(self, PALETTES[p.owner], "fireball_proj", i, _to_screen(p.x, p.y), 1 if p.vx > 0 else -1)
			continue
		var r := _rect(battle._proj_rect(p))
		draw_rect(r.grow(1), Color(1.0, 0.55, 0.15, 0.6))
		draw_rect(r, Color(1.0, 0.85, 0.4))
		draw_rect(r.grow(-3), Color(1.0, 0.97, 0.85))
	for f in battle.fighters:
		_draw_fighter(f)
	if show_boxes:
		for f in battle.fighters:
			_draw_boxes(f)
		for p in battle.projectiles:
			_box(_rect(battle._proj_rect(p)), col_hit, 0.25)
	_draw_sparks()
	_draw_hud()


func _draw_stage() -> void:
	var ground := C.GROUND_SCREEN_Y + _off.y
	# 远景柱子（用来看出镜头在移动）
	for i in range(0, C.STAGE_W + 1, 80):
		var top := _to_screen((i - 10) * C.SUB, -150 * C.SUB)
		draw_rect(Rect2(top.x, top.y, 20, ground - top.y), Color("1e2029"))
	draw_rect(Rect2(0, ground, W, H - ground), Color("23252e"))
	for i in range(0, C.STAGE_W + 1, 32):
		var p := _to_screen(i * C.SUB, 0)
		draw_rect(Rect2(p.x, p.y + 1, 1, 2), Color("33374a"))
	draw_rect(Rect2(0, ground, W, 1), Color("4a4e5c"))
	for wx in [0, C.STAGE_W]:
		var p := _to_screen(wx * C.SUB, 0)
		draw_rect(Rect2(p.x - 1, 0, 2, ground), Color("5a3a3a"))


func _draw_fighter(f: Fighter) -> void:
	var col: Color = col_player[f.index]
	var acc: Color = col_accent[f.index]
	var st := f.state
	var gp := _to_screen(f.x, 0)
	draw_rect(Rect2(gp.x - 13, gp.y - 1, 26, 2), Color(0, 0, 0, 0.45))
	if _draw_fighter_sprite(f):
		return

	if st == Fighter.State.HITSTUN or st == Fighter.State.LAUNCHED:
		if f.hitstop > 0 or f.state_frame < 3:
			col = col.lerp(Color.WHITE, 0.7)
	elif st == Fighter.State.BLOCKSTUN:
		col = col.lerp(Color("7a8090"), 0.35)
	elif st == Fighter.State.KO:
		col = col.lerp(Color("555555"), 0.6)

	if st == Fighter.State.LAUNCHED or st == Fighter.State.KNOCKDOWN or st == Fighter.State.KO:
		draw_rect(_local(f, -26, -12, 52, 12), col)
		draw_rect(_local(f, -40, -14, 14, 13), col.lightened(0.15))
		return

	var hurt: Dictionary = f.data.boxes[f.hurt_stance()].hurt[0]
	var top: float = hurt.y / float(C.SUB)
	var height: float = hurt.h / float(C.SUB)
	var bx: float = hurt.x / float(C.SUB)
	var bw: float = hurt.w / float(C.SUB)
	if st == Fighter.State.PREJUMP or st == Fighter.State.LANDING:
		top += 5    # 下蹲蓄力 / 落地缓冲
		height -= 5
	# 身体 + 头 + 眼睛（眼睛在前方，表示朝向）
	draw_rect(_local(f, bx, top + 14, bw, height - 14), col)
	draw_rect(_local(f, -6, top, 14, 13), col.lightened(0.15))
	draw_rect(_local(f, 4, top + 4, 2, 3), Color("101018"))

	if st == Fighter.State.ATTACK:
		for b in f.current_move().hurtboxes:
			if f.move_frame >= b.from and f.move_frame <= b.to:
				draw_rect(_rect(f.world_box(b)), col.darkened(0.15))
		for h in f.get_hitboxes(true):
			draw_rect(_rect(h.rect), acc)
		if f.is_invuln():
			_outline(_local(f, bx - 2, top - 2, bw + 4, height + 2), Color(1, 1, 1, 0.9))
	var back_held := (f.input.get_held(0) & (C.LEFT if f.facing > 0 else C.RIGHT)) != 0
	if st == Fighter.State.BLOCKSTUN or (f.is_neutral() and f.threatened and back_held):
		draw_rect(_local(f, 10, top + 16, 4, 22), acc)   # 防御姿势：手臂挡在身前


## 角色当前该播哪个动画的哪一张：[动画名, 第几张]，没有对应动画时返回 []
func _sprite_frame(f: Fighter) -> Array:
	var back_held := (f.input.get_held(0) & (C.LEFT if f.facing > 0 else C.RIGHT)) != 0
	var guarding := f.threatened and back_held
	var tag := ""
	var t := 0
	var loop := false
	match f.state:
		Fighter.State.ATTACK:
			tag = f.move_id
			t = f.move_frame - 1
		Fighter.State.IDLE:
			tag = "block" if guarding else "idle"
			t = battle.frame
			loop = true
		Fighter.State.WALK_F:
			tag = "walk_f"
			t = f.state_frame
			loop = true
		Fighter.State.WALK_B:
			tag = "block" if guarding else "walk_b"
			t = f.state_frame
			loop = true
		Fighter.State.CROUCH:
			tag = "block_crouch" if guarding else "crouch"
		Fighter.State.PREJUMP:
			tag = "prejump"
		Fighter.State.AIR:
			# 跳跃：上升 / 最高点 / 下落 三张，按垂直速度选
			tag = "jump"
			if sheet != null and sheet.has(tag):
				return [tag, 0 if f.vy < -200 else (2 if f.vy > 200 else 1)]
		Fighter.State.LANDING:
			tag = "land"
		Fighter.State.FALL:
			tag = "fall"
		Fighter.State.HITSTUN:
			tag = "hit_crouch" if f.stun_crouch else "hit"
			t = f.state_frame
		Fighter.State.BLOCKSTUN:
			tag = "block_crouch" if f.stun_crouch else "block"
		Fighter.State.LAUNCHED:
			tag = "launched"
			if sheet != null and sheet.has(tag):
				return [tag, 0 if f.vy < 0 else 1]
		Fighter.State.KNOCKDOWN:
			tag = "down"
			t = f.state_frame
		Fighter.State.KO:
			tag = "ko"
	if sheet == null or not sheet.has(tag):
		return []
	return [tag, sheet.index_at(tag, t, loop)]


func _draw_fighter_sprite(f: Fighter) -> bool:
	var sf := _sprite_frame(f)
	if sf.is_empty():
		return false
	var mod := Color.WHITE
	match f.state:
		Fighter.State.HITSTUN, Fighter.State.LAUNCHED:
			if f.hitstop > 0 or f.state_frame < 3:
				mod = Color(2.2, 2.2, 2.2)     # 被打中时闪白
		Fighter.State.BLOCKSTUN:
			if f.hitstop > 0:
				mod = Color(0.8, 0.9, 1.3)     # 防御时偏蓝
		Fighter.State.KO:
			mod = Color(0.65, 0.65, 0.7)
	sheet.draw(self, PALETTES[f.index], sf[0], sf[1], _to_screen(f.x, f.y), f.facing, mod)
	return true


func _draw_boxes(f: Fighter) -> void:
	var inv := f.is_invuln()
	for r in f.get_hurtboxes():
		_box(_rect(r), col_invuln if inv else col_hurt, 0.0 if sheet != null else 0.12)
	for h in f.get_hitboxes(true):
		if h.spent:   # 已经打中过的攻击框：暗一点（这一招不会再用它打第二次）
			_box(_rect(h.rect), col_hit.darkened(0.4), 0.12)
		else:
			_box(_rect(h.rect), col_hit, 0.3)
	var pb := f.get_pushbox()
	if pb.has_area():
		_outline(_rect(pb), col_push)
	var o := _to_screen(f.x, f.y)
	draw_rect(Rect2(o.x - 2, o.y, 5, 1), Color.WHITE)
	draw_rect(Rect2(o.x, o.y - 2, 1, 5), Color.WHITE)


## 像素风格的打击火花：8 条射线向外扩散
func _draw_sparks() -> void:
	for s in sparks:
		var c := _to_screen(s.x, s.y)
		var t: int = s.t
		var k: float = 1.0 - t / 10.0
		match s.type:
			"hit":
				var col := Color(1.0, 0.92, 0.5, k)
				var r0 := 2 + t
				var r1 := r0 + (5 if s.heavy else 3)
				for a in 8:
					var dir := Vector2.from_angle(a * PI / 4.0 + 0.3)
					for d in range(r0, r1):
						draw_rect(Rect2((c + dir * d).floor(), Vector2.ONE), col)
			"block":
				var half := 3 + t
				_outline(Rect2(c.x - half, c.y - half, half * 2, half * 2), Color(0.55, 0.85, 1.0, k))
			_:
				draw_circle(c, 2 + t, Color(1, 1, 1, k * 0.7))


# ---------------------------------------------------------------- 绘制：界面（384×216 布局）

func _draw_hud() -> void:
	# 血条
	for i in 2:
		var f: Fighter = battle.fighters[i]
		var bw := 160
		var x := 6 if i == 0 else W - 6 - bw
		draw_rect(Rect2(x - 1, 2, bw + 2, 9), Color(0, 0, 0, 0.8))
		draw_rect(Rect2(x, 3, bw, 7), Color("3a1c1c"))
		var ratio := clampf(float(f.hp) / f.data.hp, 0.0, 1.0)
		var fw := roundi(bw * ratio)
		var hp_col := Color("f2d24b") if ratio > 0.3 else Color("f25b4b")
		draw_rect(Rect2(x + bw - fw if i == 0 else x, 3, fw, 7), hp_col)
		var label := "P%d %s %d" % [i + 1, f.data.name, f.hp]
		_text(Vector2(x, 23), label, col_accent[i], HORIZONTAL_ALIGNMENT_LEFT if i == 0 else HORIZONTAL_ALIGNMENT_RIGHT, -1.0 if i == 0 else float(bw))
		if combo_show[i].t > 0:
			var s := "%d 连击" % combo_show[i].n
			if i == 0:
				_text(Vector2(78, 74), s, col_title, HORIZONTAL_ALIGNMENT_LEFT, -1, 2)
			else:
				_text(Vector2(W - 6 - _text_w(s, 2), 74), s, col_title, HORIZONTAL_ALIGNMENT_LEFT, -1, 2)
	_text(Vector2(166, 11), str(battle.frame), col_dim, HORIZONTAL_ALIGNMENT_CENTER, 52)

	var status := "P2 %s[4]  判定框%s[1]  回血%s[8]" % [
		Dummy.MODE_NAMES[dummy_mode], "开" if show_boxes else "关", "开" if battle.training_refill else "关"]
	if slow:
		status += "  慢放[7]"
	_text(Vector2(0, 36), status, Color("c8ccd8"), HORIZONTAL_ALIGNMENT_CENTER, W)

	_draw_input_history()
	_draw_meter()
	_draw_move_info()

	if battle.winner > -2:
		var t := "K.O." if battle.winner >= 0 else "双 K.O."
		_text(Vector2(0, 100), t, col_title, HORIZONTAL_ALIGNMENT_CENTER, W, 3)
		if battle.winner >= 0:
			_text(Vector2(0, 116), "P%d 胜" % (battle.winner + 1), col_text, HORIZONTAL_ALIGNMENT_CENTER, W)
	if focus_paused:
		_banner(92, "已暂停：点击画面继续", Color.WHITE)
	elif paused:
		_banner(92, "暂停中  3 单步  2 继续", Color.WHITE)
	if toast_time > 0:
		_banner(124, toast, Color.WHITE)
	if load_error != "":
		_banner(50, "数据错误：" + load_error.split("\n")[0], col_hit)

	if table_page >= 0:
		_draw_move_table()
	elif show_help:
		_draw_help()
	else:
		_text(Vector2(W - 6 - _text_w("H 说明  Tab 帧数表"), 48), "H 说明  Tab 帧数表", col_dim)


func _draw_input_history() -> void:
	var y := 50
	_text(Vector2(6, y), "P1 输入", col_dim)
	for e in history:
		y += LINE
		var s := str(e.dir)
		var names := []
		for pair in [[C.LP, "LP"], [C.LK, "LK"], [C.HP, "HP"], [C.HK, "HK"]]:
			if e.buttons & pair[0]:
				names.append(pair[1])
		if not names.is_empty():
			s += "+" + "+".join(names)
		var c := col_text if e.dir != 5 or not names.is_empty() else col_dim
		_text(Vector2(6, y), str(mini(e.frames, 999)), c, HORIZONTAL_ALIGNMENT_RIGHT, 18)
		_text(Vector2(28, y), s, c)


## 帧数条：每帧 3 像素（2 像素色块 + 1 像素间隔），P1 在上 P2 在下
func _draw_meter() -> void:
	var x0 := 6
	var max_cells := (W - 6 - x0) / 3
	for i in 2:
		var row: Array = battle.meter[i]
		var y := 189 + i * 6
		draw_rect(Rect2(1, y, 3, 4), col_player[i])
		var start := maxi(0, row.size() - max_cells)
		for k in range(start, row.size()):
			var code: int = row[k]
			var cx := x0 + (k - start) * 3
			draw_rect(Rect2(cx, y, 2, 4), meter_colors[code & 15])
			if code & 16:
				draw_rect(Rect2(cx, y, 2, 1), Color.WHITE)


func _draw_move_info() -> void:
	var f: Fighter = battle.fighters[0]
	var y := 212
	if f.last_move_id != "" and f.data.moves.has(f.last_move_id):
		var m: Dictionary = f.data.moves[f.last_move_id]
		var s := "%s %s %d/%d/%d " % [m.name, m.input_text, m.startup, m.active, m.recovery]
		if m.on_hit_text == m.on_block_text:
			s += m.on_hit_text          # 飞道具 / 看落地：有利帧取决于距离或落地时机
		else:
			s += "命中%s 被防%s" % [m.on_hit_text, m.on_block_text]
		_text(Vector2(6, y), _fit(s, W - 70), col_text)
	if battle.has_advantage:
		var a := battle.advantage
		var s := "有利 %s" % (("+%d" % a) if a > 0 else str(a))
		_text(Vector2(W - 6 - _text_w(s), y), s, Color("5be38a") if a >= 0 else Color("ff6b6b"))


func _legend_row(pos: Vector2, items: Array) -> void:
	var x := pos.x
	for it in items:
		var c: Color = it[0]
		if it.size() > 2 and it[2] == "line":
			draw_rect(Rect2(x, pos.y - 7, 7, 1), c)
		elif it.size() > 2 and it[2] == "box":
			_box(Rect2(x, pos.y - 8, 7, 7), c, 0.3)
		else:
			draw_rect(Rect2(x, pos.y - 8, 7, 7), c)
		_text(Vector2(x + 10, pos.y), it[1], col_text)
		x += 10 + _text_w(it[1]) + 8


func _draw_help() -> void:
	var r := Rect2(4, 42, W - 8, 146)
	_panel(r)
	var x := r.position.x + 6
	var y := r.position.y + 13
	var lines := [
		["操作（H 关闭此说明）", col_title],
		["P1  WASD 移动  U 轻拳  I 重拳  J 轻脚  K 重脚", col_text],
		["P2  方向键  小键盘 4 轻拳  5 重拳  1 轻脚  2 重脚", col_text],
		["236+拳 波动拳  623+拳 升龙拳  214+脚 旋风腿", col_text],
		["6+重拳 中段肘  2+重脚 扫腿  跳跃中可出空中攻击", col_text],
		["练习功能", col_title],
		["1 判定框  2 暂停  3 单步  4 切换P2  5 重载数据", col_text],
		["6 重置  7 慢放  8 回血  9 存档  0 读档  Tab 帧数表", col_text],
		["回车 全屏    离开页面会自动暂停", col_text],
	]
	for l in lines:
		_text(Vector2(x, y), l[0], l[1])
		y += LINE
	_legend_row(Vector2(x, y), [[col_hurt, "受击框", "box"], [col_hit, "攻击框", "box"], [col_push, "推挤框", "box"], [col_invuln, "无敌", "box"]])
	y += LINE
	_legend_row(Vector2(x, y), [
		[meter_colors[Fighter.Meter.STARTUP], "发生"], [meter_colors[Fighter.Meter.ACTIVE], "持续"],
		[meter_colors[Fighter.Meter.RECOVERY], "硬直"], [meter_colors[Fighter.Meter.STUN], "受击/防御"],
		[meter_colors[Fighter.Meter.MOVE], "跳"], [meter_colors[Fighter.Meter.DOWN], "倒地"], [Color.WHITE, "无敌", "line"]])


# ---------------------------------------------------------------- 帧数表（Tab 翻页）

const TABLE_ROWS := 14
# [表头, x 位置, 最大宽度]，太长的内容会截断成“…”
const TABLE_COLS := [["招式", 0, 84], ["指令", 88, 42], ["发生", 132, 24], ["持续", 158, 24], ["硬直", 184, 24],
	["命中", 210, 38], ["被防", 250, 38], ["伤害", 290, 26], ["防御", 318, 26], ["取消", 346, 24]]


func _table_ids() -> Array:
	var data: Dictionary = battle.fighters[0].data
	return data.special_order + data.normal_order


func _table_page_count() -> int:
	return maxi(1, ceili(_table_ids().size() / float(TABLE_ROWS)))


func _draw_move_table() -> void:
	var data: Dictionary = battle.fighters[0].data
	var r := Rect2(2, 2, W - 4, H - 4)
	_panel(r, 1.0)
	var x := r.position.x + 6
	var pages := _table_page_count()
	_text(Vector2(x, 15), "帧数表 %d/%d   Tab 翻页   改 JSON 后按 5 重载" % [table_page + 1, pages], col_title)
	for k in TABLE_COLS.size():   # 相邻两列用不同深浅，表头挤在一起也容易分辨
		_text(Vector2(x + TABLE_COLS[k][1], 29), TABLE_COLS[k][0], col_dim if k % 2 == 0 else Color("a3b4d8"))
	var guard_names := {"mid": "中", "low": "下段", "high": "中段"}
	var ids := _table_ids()
	var y := 42
	for idx in range(table_page * TABLE_ROWS, mini(ids.size(), (table_page + 1) * TABLE_ROWS)):
		var m: Dictionary = data.moves[ids[idx]]
		var dmg := 0
		for h in m.hitboxes:
			if h.hit_id > 0 or dmg == 0:
				dmg += h.damage
		if m.has("projectile"):
			dmg = m.projectile.damage
		var vals := [m.name, m.input_text, str(m.startup), str(m.active), str(m.recovery), m.on_hit_text, m.on_block_text,
			str(dmg), guard_names.get(m.guard, m.guard), "可" if not m.cancel_into.is_empty() else ""]
		for k in TABLE_COLS.size():
			_text(Vector2(x + TABLE_COLS[k][1], y), _fit(vals[k], TABLE_COLS[k][2]), col_text if k % 2 == 0 else Color("b9cbf2"))
		y += LINE
