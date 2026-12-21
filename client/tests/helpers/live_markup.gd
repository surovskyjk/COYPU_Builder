class_name LiveMarkup
extends RefCounted
## What the live VR review suites share (T-239, T-241 B): waiting for the backend, opening a built project with its base point,
## clearing the topics, a noise picture for the eye seams, and a markup made with the right hand of a [MockXRInterface].

const POLL_STEP_SEC := 0.05


## Coroutine. Waits until the backend is ready, at most `timeout_sec`; answers whether it is.
static func wait_ready(timeout_sec: float) -> bool:
	var tree := Engine.get_main_loop() as SceneTree
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and elapsed < timeout_sec:
		await tree.create_timer(POLL_STEP_SEC).timeout
		elapsed += POLL_STEP_SEC
	return Backend.state() == Backend.State.READY


## Coroutine. Opens the project at `path` and moves [Origin]'s base point to the project's. Answers the base point (E, N, H), or an
## empty array when the project did not open.
static func open_project(path: String, timeout_sec: float) -> PackedFloat64Array:
	var opened := await Backend.request("project.open", {"path": path}, timeout_sec)
	if opened.type != "res":
		push_warning("LiveMarkup: %s did not open: %s" % [path.get_file(), opened.error])
		return PackedFloat64Array()
	var project := await Backend.request("project.get", {})
	var base: Dictionary = project.result.get("base_point", {}) if project.result.get("base_point") != null else {}
	var point := PackedFloat64Array([float(base.get("easting", 0.0)), float(base.get("northing", 0.0)), float(base.get("height", 0.0))])
	if not Origin.is_at(point[0], point[1], point[2]):
		Origin.set_base_point(point[0], point[1], point[2])
	return point


## Coroutine. Deletes every review topic of the open project.
static func clear_topics() -> void:
	var listed := await Backend.request("review.list", {})
	var ids: Array = []
	for item: Variant in listed.result.get("topics", []):
		ids.append(String(item.get("id", "")))
	if not ids.is_empty():
		await Backend.request("review.delete", {"ids": ids})


static func noise(width: int, height: int) -> Image:
	return Image.create_from_data(width, height, false, Image.FORMAT_RGB8, Crypto.new().generate_random_bytes(width * height * 3))


static func sha256(bytes: PackedByteArray) -> String:
	var hashing := HashingContext.new()
	hashing.start(HashingContext.HASH_SHA256)
	hashing.update(bytes)
	return hashing.finish().hex_encode()


static func distance(a: Variant, b: Variant) -> float:
	return sqrt((float(a[0]) - float(b[0])) ** 2 + (float(a[1]) - float(b[1])) ** 2 + (float(a[2]) - float(b[2])) ** 2)


## The right hand's aim pose in tracking space: held at `hand_at` (tracking space) and pointing at `target` (float64, base-relative).
static func aim_pose(rig: XrRig, target: PackedFloat64Array, hand_at: Vector3) -> Transform3D:
	var hand := rig.tracking_to_world() * hand_at
	var local := (rig.basis.inverse() * (Origin.local_of(target) - hand)).normalized()
	return Transform3D(Basis.looking_at(local, Vector3.UP), hand_at)


## Markup on, the right hand aimed at `target` (float64, base-relative), one pull of the trigger, then `category` and `text_key` on the
## page: the markup is ready for Save.
static func mark(rig: XrRig, mock: MockXRInterface, tool: XrMarkupTool, target: PackedFloat64Array, hand_at: Vector3, dt: float,
		category: String, text_key: String) -> void:
	rig.panel().ui().button("Markup").pressed.emit()
	var aim := aim_pose(rig, target, hand_at)
	mock.set_hand(XrInput.RIGHT, aim, aim)
	rig.advance(dt)
	mock.set_button(XrInput.RIGHT, &"trigger_click", true)
	rig.advance(dt)
	tool.update()
	mock.set_button(XrInput.RIGHT, &"trigger_click", false)
	rig.advance(dt)
	tool.update()
	var page := rig.panel().ui().markup_page()
	page.button_of(category).pressed.emit()
	page.button_of(text_key).pressed.emit()


## Coroutine. Save on the markup page; answers the new topic's id, or "" when the markup failed.
static func save(rig: XrRig, tool: XrMarkupTool) -> String:
	rig.panel().ui().markup_page().button("Save").pressed.emit()
	return await tool.finished
