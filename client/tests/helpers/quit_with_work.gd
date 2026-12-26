extends SceneTree
## A program that quits while a worker's task is under way, or done and not yet waited for (see `test_quit_with_work.gd`). The argument after
## `--` names whose task it is. Exit code 0 when the engine ended well, 3 for an unknown name.


func _initialize() -> void:
	await process_frame  # the root is in the tree from the first frame on
	match OS.get_cmdline_user_args()[0]:
		"image_done":
			_begin(func() -> Image: return Image.create_empty(4, 4, false, Image.FORMAT_L8))
			for frame in 20:
				await process_frame
		"image_under_way":
			_begin(func() -> Image:
				OS.delay_msec(300)
				return Image.create_empty(4, 4, false, Image.FORMAT_L8))
		"material":
			_decode()
		"drawing":
			_digest()
		_:
			quit(3)
			return
	quit(0)


## The classes are loaded here, by path: this script is compiled before the autoloads they name are there.
func _begin(make: Callable) -> void:
	load("res://addons/coypu_viewport/view_looks/worker_image.gd").new(make).start()


func _decode() -> void:
	var noise := FastNoiseLite.new()
	var picture := noise.get_image(1536, 1536).save_png_to_buffer()
	var store: RefCounted = load("res://addons/coypu_viewport/view_looks/texture_store.gd").new()
	store.set_request(func(_method: String, _params: Dictionary) -> RefCounted:
		var envelope: RefCounted = load("res://addons/coypu_core/ipc/envelope.gd").new()
		envelope.type = "res"
		envelope.result = {"parts": 1}
		envelope.blobs = {"data": picture}
		return envelope)
	store.image_of("0", "colour")


func _digest() -> void:
	var path := "user://quit_with_work.dxf"
	var file := FileAccess.open(path, FileAccess.WRITE)
	var bytes := PackedByteArray()
	bytes.resize(32 * 1024 * 1024)
	file.store_buffer(bytes)
	file.close()
	var files: Node = load("res://addons/coypu_shell/ui/layers_panel/dxf_files.gd").new()
	root.add_child(files)
	files._state_of(PackedStringArray([path]), [""])
