## 读取 Aseprite 格式（json-array）的精灵图：一张大图 + 一个 JSON。
## 每个动画是一个 frameTag，每张原画有自己的持续时间（毫秒，换算成游戏帧）。
## 多套配色（P1 / P2）共用同一个 JSON，只是图片不同。
extends RefCounted

var tags := {}        # 动画名 -> {"frames": [{src, offset, size, dur}], "total": 总帧数}
var textures := {}    # 配色名 -> Texture2D
var ok := false
var error := ""


static func load_sheet(json_path: String):
	var s = new()
	s._load(json_path)
	return s


func _load(json_path: String) -> void:
	var f := FileAccess.open(json_path, FileAccess.READ)
	if f == null:
		error = "找不到精灵图数据 " + json_path
		return
	var json := JSON.new()
	if json.parse(f.get_as_text()) != OK:
		error = "精灵图 JSON 格式错误：" + json.get_error_message()
		return
	var d: Dictionary = json.data
	var meta: Dictionary = d.get("meta", {})
	var dir := json_path.get_base_dir()
	var images: Dictionary = meta.get("palettes", {"p1": meta.get("image", "")})
	for p in images:
		var tex = load(dir.path_join(images[p]))
		if tex is Texture2D:
			textures[p] = tex
	if textures.is_empty():
		error = "找不到精灵图图片"
		return
	var frames: Array = d.get("frames", [])
	var default_origin: Dictionary = meta.get("origin", {"x": 0, "y": 0})
	for t in meta.get("frameTags", []):
		var origin: Dictionary = t.get("origin", default_origin)
		var list := []
		var total := 0
		for i in range(int(t["from"]), int(t["to"]) + 1):
			var fr: Dictionary = frames[i]
			var r: Dictionary = fr["frame"]
			var sss: Dictionary = fr["spriteSourceSize"]
			# Aseprite 存的是毫秒，换回 60 帧/秒的游戏帧
			var dur := maxi(1, roundi(float(fr.get("duration", 100)) * 60.0 / 1000.0))
			list.append({
				"src": Rect2(r["x"], r["y"], r["w"], r["h"]),
				"offset": Vector2(int(sss["x"]) - int(origin["x"]), int(sss["y"]) - int(origin["y"])),
				"dur": dur,
			})
			total += dur
		tags[t["name"]] = {"frames": list, "total": total}
	ok = true


func has(tag: String) -> bool:
	return tags.has(tag)


func total_frames(tag: String) -> int:
	return tags[tag].total if tags.has(tag) else 0


## 第 t 帧（从 0 开始）该显示第几张原画。loop = 循环播放，否则停在最后一张
func index_at(tag: String, t: int, loop := false) -> int:
	var a: Dictionary = tags[tag]
	if loop:
		t = posmod(t, a.total)
	var acc := 0
	for i in a.frames.size():
		acc += a.frames[i].dur
		if t < acc:
			return i
	return a.frames.size() - 1


func frame_count(tag: String) -> int:
	return tags[tag].frames.size() if tags.has(tag) else 0


## 在 pos（角色原点：脚底中心，屏幕像素）画一张原画。facing = -1 时左右翻转
func draw(ci: CanvasItem, palette: String, tag: String, index: int, pos: Vector2, facing: int, modulate := Color.WHITE) -> void:
	var fr: Dictionary = tags[tag].frames[index]
	var tex: Texture2D = textures.get(palette, textures.values()[0])
	ci.draw_set_transform(pos, 0.0, Vector2(facing, 1))
	ci.draw_texture_rect_region(tex, Rect2(fr.offset, fr.src.size), fr.src, modulate)
	ci.draw_set_transform(Vector2.ZERO, 0.0, Vector2.ONE)
