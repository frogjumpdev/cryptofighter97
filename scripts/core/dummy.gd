## 练习模式的假人（P2）。直接读取对局状态生成输入，所以“自动防御”永远防得住。
extends RefCounted

const C = preload("res://scripts/core/consts.gd")
const Fighter = preload("res://scripts/core/fighter.gd")

enum Mode { STAND, CROUCH, BLOCK, JUMP, HUMAN }
const MODE_NAMES := ["站着不动", "一直蹲着", "自动防御", "连续跳跃", "玩家 2 操作"]


static func get_input(battle, idx: int, mode: int) -> int:
	match mode:
		Mode.CROUCH:
			return C.DOWN
		Mode.JUMP:
			return C.UP
		Mode.BLOCK:
			return _block_input(battle, idx)
	return 0


static func _block_input(battle, idx: int) -> int:
	var me: Fighter = battle.fighters[idx]
	var opp: Fighter = battle.fighters[1 - idx]
	var guard := ""
	if opp.state == Fighter.State.ATTACK:
		var m := opp.current_move()
		if not m.hitboxes.is_empty() and opp.move_frame <= m.active_to + 1:
			guard = m.guard
	if guard == "":
		for p in battle.projectiles:
			if p.owner != idx:
				guard = "mid"
	if guard == "":
		return 0
	var away := C.RIGHT if opp.x < me.x else C.LEFT
	if opp.x == me.x:
		away = C.RIGHT if opp.facing > 0 else C.LEFT
	# 下段蹲防，中段/上段站防
	return (away | C.DOWN) if guard == "low" else away
