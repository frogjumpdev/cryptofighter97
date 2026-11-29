## 输入测试（不需要画面）：
##   godot --headless --path . --script res://tests/input_tap_test.gd
## 浏览器掉帧时，一次很短的点按可能在同一帧里“按下又松开”。
## 这里在同一帧内注入按下 + 松开事件，检查游戏仍然能收到这次按键。
extends SceneTree

var main
var failures := 0


func _initialize() -> void:
	_run()


func _run() -> void:
	main = load("res://main.tscn").instantiate()
	root.add_child(main)
	if not main.is_node_ready():
		await main.ready
	main.show_help = false
	for i in 5:
		await physics_frame

	await _check_tap(KEY_U, "st_lp", "同一帧内按下又松开轻拳（U）")
	for i in 40:
		await physics_frame
	await _check_tap(KEY_K, "st_hk", "同一帧内按下又松开重脚（K）")

	print("\n输入测试：%s" % ("全部通过" if failures == 0 else "%d 项失败" % failures))
	quit(1 if failures > 0 else 0)


func _key(code: Key, pressed: bool) -> void:
	var e := InputEventKey.new()
	e.physical_keycode = code
	e.pressed = pressed
	Input.parse_input_event(e)


func _check_tap(code: Key, expected_move: String, desc: String) -> void:
	await process_frame
	_key(code, true)
	_key(code, false)
	for i in 3:
		await physics_frame
	var got: String = main.battle.fighters[0].last_move_id
	if got == expected_move:
		print("  通过：", desc)
	else:
		failures += 1
		print("  失败：%s —— 应出 %s，实际最后一招是 \"%s\"" % [desc, expected_move, got])
