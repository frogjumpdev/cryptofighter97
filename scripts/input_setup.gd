## 在运行时注册按键（不用在编辑器里一个个配置）。想改键就改这里。
##
## P1：WASD 移动，U 轻拳  I 重拳  J 轻脚  K 重脚      （上排拳、下排脚；左轻、右重）
## P2：方向键移动，小键盘 4 轻拳  5 重拳  1 轻脚  2 重脚
## 手柄：第 1 个手柄给 P1，第 2 个给 P2。十字键/左摇杆移动，X 轻拳 Y 重拳 A 轻脚 B 重脚（Xbox 布局）
extends RefCounted

const KEYS := [
	{"up": KEY_W, "down": KEY_S, "left": KEY_A, "right": KEY_D, "lp": KEY_U, "hp": KEY_I, "lk": KEY_J, "hk": KEY_K},
	{"up": KEY_UP, "down": KEY_DOWN, "left": KEY_LEFT, "right": KEY_RIGHT, "lp": KEY_KP_4, "hp": KEY_KP_5, "lk": KEY_KP_1, "hk": KEY_KP_2},
]
const PAD_BUTTONS := {
	"up": JOY_BUTTON_DPAD_UP, "down": JOY_BUTTON_DPAD_DOWN, "left": JOY_BUTTON_DPAD_LEFT, "right": JOY_BUTTON_DPAD_RIGHT,
	"lp": JOY_BUTTON_X, "hp": JOY_BUTTON_Y, "lk": JOY_BUTTON_A, "hk": JOY_BUTTON_B,
}
const PAD_AXES := {
	"up": [JOY_AXIS_LEFT_Y, -1.0], "down": [JOY_AXIS_LEFT_Y, 1.0],
	"left": [JOY_AXIS_LEFT_X, -1.0], "right": [JOY_AXIS_LEFT_X, 1.0],
}


static func setup() -> void:
	for p in 2:
		for name in KEYS[p]:
			var action := "p%d_%s" % [p + 1, name]
			if InputMap.has_action(action):
				continue
			InputMap.add_action(action, 0.5)
			var k := InputEventKey.new()
			k.physical_keycode = KEYS[p][name]
			InputMap.action_add_event(action, k)
			var b := InputEventJoypadButton.new()
			b.device = p
			b.button_index = PAD_BUTTONS[name]
			InputMap.action_add_event(action, b)
			if PAD_AXES.has(name):
				var m := InputEventJoypadMotion.new()
				m.device = p
				m.axis = PAD_AXES[name][0]
				m.axis_value = PAD_AXES[name][1]
				InputMap.action_add_event(action, m)
