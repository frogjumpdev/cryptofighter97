## 自动截图（需要有显示环境）：
##   godot --path . --script res://tests/screenshot.gd -- <输出目录>
## 按预定的输入序列操作 P1，在指定帧截图，用来检查画面。
extends SceneTree

const C = preload("res://scripts/core/consts.gd")
const Dummy = preload("res://scripts/core/dummy.gd")

var out_dir := "user://shots"
var main


func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	if args.size() > 0:
		out_dir = args[0]
	DirAccess.make_dir_recursive_absolute(out_dir)
	_run()


func _run() -> void:
	main = load("res://main.tscn").instantiate()
	root.add_child(main)
	if not main.is_node_ready():
		await main.ready
	main.set_physics_process(false)   # 等输入序列准备好再开始，避免启动时的追帧吃掉前几帧

	var R := C.RIGHT
	var L := C.LEFT
	var D := C.DOWN
	var seq := []
	seq += _repeat(R, 22)              # 1-22   前进
	seq.append(C.HP)                   # 23     站重拳（假人自动防御）
	seq += _repeat(0, 40)              # 24-63
	seq += _repeat(L, 21)              # 64-84  后退拉开距离
	seq += [D, D | R, R | C.LP]        # 85-87  236P 波动拳
	seq += _repeat(0, 53)              # 88-140
	seq += _repeat(R, 30)              # 141-170 前进
	seq += [D, D | R | C.LP]           # 171-172 升龙拳（170 的 6 + 171 的 2 + 172 的 3）
	seq += _repeat(0, 80)
	main.input_script = seq

	await _until(4)
	await _shot("01_start")
	main.show_help = false
	main.show_boxes = true   # 截图里显示判定框，方便检查美术和判定是否对齐
	await _until(31)
	await _shot("02_block_hitstop")
	await _until(63)
	await _shot("03_frame_meter")
	await _until(104)
	await _shot("04_fireball")
	main.dummy_mode = Dummy.Mode.STAND
	await _until(177)
	await _shot("05_dp_hit")
	await _until(196)
	await _shot("06_dp_launch")
	main.table_page = 0
	await _until(200)
	await _shot("07_move_table")
	quit()


func _repeat(bits: int, n: int) -> Array:
	var a := []
	for i in n:
		a.append(bits)
	return a


func _until(target: int) -> void:
	main.set_physics_process(true)
	while main.battle.frame < target:
		await physics_frame
	main.set_physics_process(false)


func _shot(name: String) -> void:
	await RenderingServer.frame_post_draw
	var img := root.get_texture().get_image()
	# 画面是 384×216 原生像素，按 3 倍最近邻放大保存（和浏览器里整数倍放大的效果一样）
	img.resize(img.get_width() * 3, img.get_height() * 3, Image.INTERPOLATE_NEAREST)
	img.save_png(out_dir.path_join(name + ".png"))
	print("截图：", name, "  第 ", main.battle.frame, " 帧")
