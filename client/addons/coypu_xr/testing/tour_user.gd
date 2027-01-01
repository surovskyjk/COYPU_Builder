class_name TourUser
extends RefCounted
## A person who takes VR's tour with a [MockXRInterface] (T-325): they turn their head, point their hands and press the buttons of the
## controllers, and nothing else. What they press on the panel or the card they press with the ray.

const DT := 1.0 / 90.0
const HEAD := Vector3(0.05, 1.65, 0.1)
const HAND_X := 0.25

var rig: XrRig
var mock: MockXRInterface
var tree: SceneTree
## Called after each frame of the rig: the markup tool's own frame, for one.
var after_frame := Callable()
var head := HEAD


func _init(for_rig: XrRig, with_mock: MockXRInterface, in_tree: SceneTree) -> void:
	rig = for_rig
	mock = with_mock
	tree = in_tree


func pointing() -> StringName:
	return rig.input().pointing


func holding() -> StringName:
	return rig.input().holding


func frames(count: int, delta := DT) -> void:
	for i in count:
		rig.advance(delta)
		if after_frame.is_valid():
			after_frame.call()


## Both hands down, their palms turned to neither the head nor anything else.
func rest() -> void:
	for side in XrInput.SIDES:
		var pose := Transform3D(Basis(Vector3.RIGHT, deg_to_rad(-70.0)), Vector3(-0.35 if side == XrInput.LEFT else 0.35, 0.7, -0.05))
		mock.set_hand(side, pose, pose)


func look(yaw_deg: float, pitch_deg: float) -> void:
	mock.set_head(Transform3D(Basis.from_euler(Vector3(deg_to_rad(pitch_deg), deg_to_rad(yaw_deg), 0.0)), head))


## Turns the head to the point `at` of the tracking space.
func look_at(at: Vector3) -> void:
	mock.set_head(Transform3D(Basis.looking_at(at - head, Vector3.UP), head))


func tracking_of(at: PackedFloat64Array) -> Vector3:
	return rig.tour().steps().tracking_of(at)


func hold(side: StringName, button: StringName, seconds := DT) -> void:
	mock.set_button(side, button, true)
	frames(maxi(roundi(seconds / DT), 1))
	mock.set_button(side, button, false)
	frames(1)


func stick(value: Vector2, count := 3) -> void:
	mock.set_axis(pointing(), XrInput.STICK, value)
	frames(count)
	mock.set_axis(pointing(), XrInput.STICK, Vector2.ZERO)
	frames(2)


## The pointing hand before the chest, its ray through the point `at` of the tracking space.
func aim_at(at: Vector3) -> void:
	var from := Vector3(head.x + (HAND_X if pointing() == XrInput.RIGHT else -HAND_X), head.y - 0.4, head.z - 0.25)
	var aim := Transform3D(Basis.looking_at(at - from, Vector3.UP), from)
	mock.set_hand(pointing(), aim, aim)


## Puts the panel away, which would stop the ray on its way to the ground.
func close_panel() -> void:
	if rig.panel().visible:
		hold(holding(), &"by_button")


func pull() -> void:
	hold(pointing(), &"trigger_click")


## Coroutine. The ray on `button` of `surface`, and the trigger. Answers whether the button could be pressed there.
func press_on(surface: XrPointedSurface, button: Button) -> bool:
	await tree.process_frame
	await tree.process_frame
	if button == null or not surface.visible or not button.is_visible_in_tree() or button.disabled:
		return false
	aim_at(surface.point_of(button.get_global_rect().get_center()))
	frames(1)
	if not rig.pointer().is_on(surface):
		return false
	pull()
	rest()
	frames(1)
	return true


func press_card(button_name: String) -> bool:
	return await press_on(rig.tour().card(), rig.tour().card().ui().button(button_name))


func press_action(id: StringName) -> bool:
	return await press_on(rig.tour().card(), rig.tour().card().ui().action_button(id))


## Coroutine. Presses what the panel's hint rings until `button_name` itself was pressed, as a user who follows the orange frame does: it
## opens the panel with its button first when it is closed.
func follow_hint(button_name: String) -> bool:
	var ui := rig.panel().ui()
	if not rig.panel().visible:
		hold(holding(), &"by_button")
	for turn in 8:
		frames(12)
		var hinted := ui.hinted()
		if hinted.is_empty() or not await press_on(rig.panel(), ui.button(hinted)):
			return false
		if hinted == button_name:
			return true
	return false


## Coroutine. Follows the hint to the place at `station_m`, turning the list of the places until it shows.
func follow_to_place(station_m: float) -> bool:
	for turn in 8:
		var wanted := rig.panel().ui().place_button(station_m)
		if wanted.is_empty() or not await follow_hint(wanted):
			return false
		if not wanted in ["PlacesNext", "PlacesBack"]:
			return true
	return false


## Coroutine. Presses `button_name` on the panel, wherever the panel is.
func press_panel(button_name: String) -> bool:
	if not rig.panel().visible:
		hold(holding(), &"by_button")
	rig.panel().ui().reveal(button_name)
	return await press_on(rig.panel(), rig.panel().ui().button(button_name))


## Jumps with the stick to within the arc's reach of the base-relative point `target`: the hand is raised and turned until the arc ends as
## near to it as it can. Answers how far from it the arc ended.
func jump_to(target: PackedFloat64Array) -> float:
	var at := tracking_of(target)
	var from := Vector3(head.x + (HAND_X if pointing() == XrInput.RIGHT else -HAND_X), head.y - 0.4, head.z - 0.25)
	var flat := Vector3(at.x - from.x, 0.0, at.z - from.z).normalized()
	var best := Transform3D()
	var nearest := INF
	for step in 60:
		var pitch := deg_to_rad(-65.0 + step * 2.0)
		var aim := Transform3D(Basis.looking_at(flat * cos(pitch) + Vector3.UP * sin(pitch), Vector3.UP), from)
		var world := rig.tracking_to_world() * aim
		var found := TeleportArc.trace(world.origin, -world.basis.z, XrWalkMode.cast_with_train.bind(rig))
		if not bool(found["valid"]):
			continue
		var miss := (Origin.local_of(target) - (found["hit"] as Dictionary)["position"] as Vector3).length()
		if miss < nearest:
			nearest = miss
			best = aim
	mock.set_hand(pointing(), best, best)
	stick(Vector2(0.0, 1.0))
	rest()
	frames(1)
	return nearest


## Lets the *Well done* of a step pass.
func go_on() -> void:
	frames(ceili(XrTour.DONE_S / DT) + 3)
