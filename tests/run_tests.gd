## 逻辑测试（不需要画面）：
##   godot --headless --path . --script res://tests/run_tests.gd
## 验证：发生帧、有利帧与帧数表一致、搓招识别、无敌、上下段、取消、连段、确定性（存档/读档）等。
extends SceneTree

const C = preload("res://scripts/core/consts.gd")
const Battle = preload("res://scripts/core/battle.gd")
const Fighter = preload("res://scripts/core/fighter.gd")
const MoveData = preload("res://scripts/core/move_data.gd")
const Dummy = preload("res://scripts/core/dummy.gd")

const R := C.RIGHT
const L := C.LEFT
const D := C.DOWN
const U := C.UP

var data: Dictionary
var passes := 0
var failures := 0


func _initialize() -> void:
	var r := MoveData.load_character("res://data/greybox_fighter.json")
	if not r.ok:
		print("载入失败：", r.error)
		quit(1)
		return
	data = r.data

	test_startup()
	test_advantage_matches_table()
	test_motions()
	test_dp_invuln()
	test_high_low()
	test_cancel_into_special()
	test_chain()
	test_projectile_limit()
	test_jump()
	test_pushbox()
	test_ko_and_reset()
	test_determinism()
	test_bad_json()
	test_art_in_sync()

	print("\n%d 通过, %d 失败" % [passes, failures])
	quit(1 if failures > 0 else 0)


func check(cond: bool, msg: String) -> void:
	if cond:
		passes += 1
	else:
		failures += 1
		print("  失败: ", msg)


## 把两人放在离右墙不远处（P2 背靠墙，按后不会后退），间距 dist 像素
func make(dist := 36, near_wall := false) -> Battle:
	var b := Battle.new(data, data)
	b.training_refill = false
	var right_x := 600 if near_wall else 340
	b.fighters[0].x = (right_x - dist) * C.SUB
	b.fighters[1].x = right_x * C.SUB
	b.cam_x = clampi((b.fighters[0].x + b.fighters[1].x) / 2, C.SCREEN_W * C.SUB / 2, (C.STAGE_W - C.SCREEN_W / 2) * C.SUB)
	return b


## inputs: 每帧 P1 的输入数组；p2 是常量或 Callable(battle) -> int
func play(b: Battle, inputs: Array, p2 = 0, extra := 0) -> void:
	for i in inputs.size() + extra:
		var i1: int = inputs[i] if i < inputs.size() else 0
		var i2: int = p2.call(b) if p2 is Callable else p2
		b.step(i1, i2)


func block_dummy(b) -> int:
	return Dummy.get_input(b, 1, Dummy.Mode.BLOCK)


func first_event_frame(b: Battle, inputs: Array, type: String, p2 = 0, max_frames := 120) -> int:
	for i in max_frames:
		var i1: int = inputs[i] if i < inputs.size() else 0
		var i2: int = p2.call(b) if p2 is Callable else p2
		b.step(i1, i2)
		for e in b.events:
			if e.type == type:
				return b.frame
	return -1


# ------------------------------------------------------------------------------

func test_startup() -> void:
	print("发生帧：第 N 帧出判定")
	for id in ["st_lp", "st_lk", "st_hp", "st_hk", "cr_lp", "cr_lk", "cr_hp", "cr_hk"]:
		var m: Dictionary = data.moves[id]
		var held := D if m.stance == "crouch" else 0
		var b := make(36)
		var f := first_event_frame(b, [held | m.button_mask & (C.LP | C.LK | C.HP | C.HK)] + [held, held, held, held, held, held, held, held, held, held, held], "hit")
		check(f == m.startup, "%s 应在第 %d 帧命中，实际 %d" % [id, m.startup, f])


func test_advantage_matches_table() -> void:
	print("实测有利帧 == 帧数表理论值（被防 / 命中）")
	for id in ["st_lp", "st_lk", "st_hp", "st_hk", "cr_lp", "cr_lk", "cr_hp"]:
		var m: Dictionary = data.moves[id]
		var held := D if m.stance == "crouch" else 0
		var press: int = held | m.button_mask
		for mode in ["block", "hit"]:
			var b := make(36)
			var inputs := [press]
			for i in 12:
				inputs.append(held)
			play(b, inputs, block_dummy if mode == "block" else 0, 90)
			var expected: String = m.on_block_text if mode == "block" else m.on_hit_text
			var got := ("+%d" % b.advantage) if b.advantage > 0 else str(b.advantage)
			check(b.has_advantage and got == expected, "%s %s：表 %s，实测 %s" % [id, mode, expected, got if b.has_advantage else "无"])


func test_motions() -> void:
	print("搓招识别")
	var cases := [
		["236P = 波动拳", [D, D, D | R, D | R, R, R | C.LP], "fireball"],
		["前走接 236P 仍是波动拳（不误出升龙）", [R, R, R, R, R, R, D, D, D | R, D | R, R | C.LP], "fireball"],
		["623P = 升龙拳", [R, R, D, D, D | R, D | R | C.HP], "dp"],
		["6323P（键盘常见搓法）= 升龙拳", [R, R | D, D, R | D | C.LP], "dp"],
		["214K = 旋风腿", [D, D, D | L, L | C.LK], "tatsu"],
		["6+重拳 = 中段", [R | C.HP], "cmd_6hp"],
		["2+重脚 = 扫腿", [D | C.HK], "cr_hk"],
		["间隔太久的 236 不算", [D, D | R, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, R | C.LP], "st_lp"],
	]
	for c in cases:
		var b := make(100)
		play(b, c[1])
		check(b.fighters[0].move_id == c[2], "%s：实际出招 \"%s\"" % [c[0], b.fighters[0].move_id])
	# 朝左时方向镜像
	var b2 := make(100)
	b2.fighters[0].x = 400 * C.SUB
	b2.fighters[1].x = 300 * C.SUB
	b2.step(0, 0)
	play(b2, [D, D | L, L | C.LP])
	check(b2.fighters[0].move_id == "fireball", "朝左时 214 方向（↓↙←）应为波动拳，实际 \"%s\"" % b2.fighters[0].move_id)


func test_dp_invuln() -> void:
	print("升龙无敌：和对手的重拳同时出，升龙赢")
	var b := make(36)
	play(b, [R, D, D | R | C.LP], func(bb): return C.HP if bb.frame == 0 else 0, 40)
	check(b.fighters[0].hp == 1000 and b.fighters[1].hp < 1000, "P1 血 %d，P2 血 %d" % [b.fighters[0].hp, b.fighters[1].hp])


func test_high_low() -> void:
	print("上中下段")
	var stand_block := R
	var crouch_block := R | D
	var cases := [
		["下段 vs 站防 = 命中", D | C.LK, stand_block, "hit"],
		["下段 vs 蹲防 = 防住", D | C.LK, crouch_block, "block"],
		["中段 vs 蹲防 = 命中", R | C.HP, crouch_block, "hit"],
		["中段 vs 站防 = 防住", R | C.HP, stand_block, "block"],
		["普通技 vs 蹲防 = 防住", C.HP, crouch_block, "block"],
	]
	for c in cases:
		var b := make(34, true)
		var held: int = c[1] & (D | R)
		var inputs := [c[1]]
		for i in 25:
			inputs.append(held)
		var got := ""
		for i in inputs.size():
			b.step(inputs[i], c[2])
			for e in b.events:
				if got == "":
					got = e.type
		check(got == c[3], "%s：实际 %s" % [c[0], got])


func test_cancel_into_special() -> void:
	print("取消：站重拳命中后搓 236P（在顿帧中输入）")
	var b := make(36)
	var inputs := [C.HP, 0, 0, 0, 0, 0, 0, 0, D, D | R, R | C.LP]
	play(b, inputs, 0, 40)
	check(b.fighters[0].last_move_id == "fireball", "最后出的招应为波动拳，实际 %s" % b.fighters[0].last_move_id)
	check(b.fighters[1].combo == 2, "应为 2 连击，实际 %d" % b.fighters[1].combo)


func test_chain() -> void:
	print("连打：蹲轻脚 → 蹲轻脚 → 蹲轻拳")
	var b := make(30, true)
	var inputs := []
	for i in 40:
		var bits := D
		if i == 0 or i == 9 or i == 18:
			bits |= C.LK if i < 18 else C.LP
		inputs.append(bits)
	play(b, inputs)
	check(b.fighters[1].combo == 3, "应为 3 连击，实际 %d" % b.fighters[1].combo)


func test_projectile_limit() -> void:
	print("飞行道具：场上已有自己的波动拳时不能再发")
	var b := make(200)
	b.fighters[1].x = 620 * C.SUB
	play(b, [D, D | R, R | C.LP], 0, 50)
	check(b.projectiles.size() == 1, "第一发应在场上，实际 %d 个" % b.projectiles.size())
	play(b, [D, D | R, R | C.LP], 0, 5)
	check(b.fighters[0].last_move_id != "fireball" or b.fighters[0].move_id == "", "第二次 236P 不应出波动拳")
	check(b.projectiles.size() <= 1, "场上不应超过 1 个波动拳")


func test_jump() -> void:
	print("跳跃：起跳 4 帧，约 38 帧落地，高度约 70 像素")
	var b := make(150)
	var min_y := 0
	var land_frame := -1
	var takeoff := -1
	b.step(U, 0)
	for i in 80:
		b.step(0, 0)
		var f: Fighter = b.fighters[0]
		if f.y < 0 and takeoff < 0:
			takeoff = b.frame
		min_y = mini(min_y, f.y)
		if takeoff > 0 and f.y == 0 and land_frame < 0:
			land_frame = b.frame
	check(takeoff == 5, "第 5 帧离地（前 4 帧是起跳准备），实际 %d" % takeoff)
	check(absi(min_y / C.SUB + 70) <= 3, "最高约 70 像素，实际 %d" % (-min_y / C.SUB))
	check(absi(land_frame - takeoff - 38) <= 2, "滞空约 38 帧，实际 %d" % (land_frame - takeoff))


func test_pushbox() -> void:
	print("推挤框：一直往前走也不会穿过对手")
	var b := make(60)
	var ok := true
	for i in 120:
		b.step(R, 0)
		if b.fighters[0].get_pushbox().intersects(b.fighters[1].get_pushbox()):
			ok = false
	check(ok, "推挤框发生了重叠")
	check(b.fighters[0].x < b.fighters[1].x, "P1 应仍在 P2 左边")


func test_ko_and_reset() -> void:
	print("K.O. 与回合重置")
	var b := make(36)
	b.fighters[1].hp = 10
	play(b, [C.HP], 0, 10)
	check(b.winner == 0, "P1 应获胜，winner = %d" % b.winner)
	play(b, [], 0, 200)
	check(b.winner == -2 and b.fighters[1].hp == 1000, "应已开始新回合")


func test_determinism() -> void:
	print("确定性：读档后重放同样的输入，结果完全一致")
	var rng := RandomNumberGenerator.new()
	rng.seed = 12345
	var inputs := []
	for i in 900:
		inputs.append([rng.randi() & 255, rng.randi() & 255])
	var b := make(80)
	var saved := {}
	for i in inputs.size():
		if i == 300:
			saved = b.save_state()
		b.step(inputs[i][0], inputs[i][1])
	var h1 := b.state_hash()
	b.load_state(saved)
	for i in range(300, inputs.size()):
		b.step(inputs[i][0], inputs[i][1])
	check(b.state_hash() == h1, "读档重放后状态不一致")
	var b2 := make(80)
	for i in inputs.size():
		b2.step(inputs[i][0], inputs[i][1])
	check(b2.state_hash() == h1, "两次从头运行结果不一致")


func test_bad_json() -> void:
	print("数据校验：写错的招式会报出清楚的错误")
	var path := "user://bad_test.json"
	var f := FileAccess.open(path, FileAccess.WRITE)
	f.store_string('{"boxes": {}, "moves": {"x": {"input": {"button": "LX"}, "startup": 3, "active": 1, "recovery": 1}}}')
	f.close()
	var r := MoveData.load_character(path)
	check(not r.ok and r.error.contains("LX"), "应报 button 错误，实际：%s" % r.get("error", "无"))


func test_art_in_sync() -> void:
	print("美术：每个招式的动画长度 = 招式总帧数（不一致只提示，不算失败）")
	var f := FileAccess.open("res://art/fighter/fighter.json", FileAccess.READ)
	if f == null:
		print("  提示：没有 art/fighter/fighter.json，游戏会用色块画角色")
		return
	var d: Dictionary = JSON.parse_string(f.get_as_text())
	var frames: Array = d.frames
	var totals := {}
	for t in d.meta.frameTags:
		var sum := 0
		for i in range(int(t["from"]), int(t["to"]) + 1):
			sum += maxi(1, roundi(float(frames[i].duration) * 60.0 / 1000.0))
		totals[t.name] = sum
	var stale := []
	for id in data.moves:
		var m: Dictionary = data.moves[id]
		if not totals.has(id):
			stale.append("%s（没有动画）" % id)
		elif totals[id] != m.total:
			stale.append("%s（动画 %d 帧 / 招式 %d 帧）" % [id, totals[id], m.total])
	if stale.is_empty():
		print("  动画与招式数据一致")
	else:
		print("  提示：以下招式的动画和帧数对不上，请用 Blender 重新渲染（见 art_src/README.md）：")
		for x in stale:
			print("    ", x)
	for tag in ["idle", "walk_f", "walk_b", "crouch", "jump", "hit", "block", "down", "ko", "fireball_proj"]:
		check(totals.has(tag), "缺少基础动画 " + tag)
