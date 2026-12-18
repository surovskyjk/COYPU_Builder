class_name ContextPicker
extends Node
## The picking of the context scene (T-155, Part A; moved out of [ContextField] by the T-155 review, decision 9). A left click
## without a drag selects the object under the cursor among the field's visible tiles, and a click on empty ground clears the
## selection. The selected object's tile is tinted through the field (decision 7).
##
## The picker only observes the input and never consumes an event, so the cameras keep every button. A press is recorded only
## over the 3D view (`_unhandled_input`, so a panel that takes a press keeps it). Every release is seen (`_input`), whether a
## panel consumed it or not, and clears the press: a release that a panel took cannot leave the picker armed.

## A press and a release this close (in pixels) are a click; a drag is left to the cameras.
const CLICK_SLOP_PX := 4.0

## A click at a screen point (a press and a release within the slop). The picker selects the object under it.
signal clicked(screen: Vector2)

var _field: ContextField
var _pressed := false
var _press_at := Vector2.ZERO


func setup(field: ContextField) -> void:
	_field = field
	clicked.connect(_click)


func _unhandled_input(event: InputEvent) -> void:
	var button := _left_button(event)
	if button != null and button.pressed:
		press(button.position)


func _input(event: InputEvent) -> void:
	var button := _left_button(event)
	if button != null and not button.pressed:
		release(button.position)


## A left press at `screen`, over the 3D view.
func press(screen: Vector2) -> void:
	_pressed = true
	_press_at = screen


## A left release at `screen`: a click when the press was recorded and the pointer moved no more than the slop. Always clears
## the press.
func release(screen: Vector2) -> void:
	var was_pressed := _pressed
	_pressed = false
	if was_pressed and screen.distance_to(_press_at) <= CLICK_SLOP_PX:
		clicked.emit(screen)


## The object under the screen point `screen`, as `{info, key, object, instance}`: its summary with `kind` and `source_name`, the key of
## its tile, its object index, and whether it is a tree (`instance`) rather than a surface. Empty when nothing visible is under the point. The nearest hit counts; a surface whose material
## has no key is picked too.
func hit_at(screen: Vector2) -> Dictionary:
	var camera := _field.pick_camera()
	if camera == null or not is_instance_valid(camera):
		return {}
	return hit_ray(camera.project_ray_origin(screen), camera.project_ray_normal(screen))


## The object the ray from `from` along `direction` (render space) meets first among the field's visible tiles, as [method hit_at]
## answers, with `t`, the distance along the ray: the pick of the desktop's view ray, and of VR's pointer (T-238 A).
func hit_ray(from: Vector3, direction: Vector3) -> Dictionary:
	var best := {}
	var best_t := INF
	var tiles := _field.attached_tiles()
	for key: Vector3i in tiles.keys():
		var tile: ContextTile = tiles[key]
		if not tile.visible:
			continue
		var hit := tile.pick(from, direction)
		if not hit.is_empty() and float(hit["t"]) < best_t:
			best_t = float(hit["t"])
			best = {"tile": tile, "key": key, "object": int(hit["object"]), "instance": bool(hit.get("instance", false))}
	if best.is_empty():
		return {}
	var picked: ContextTile = best["tile"]
	var summary := picked.object_summary(int(best["object"]))
	if summary.is_empty():
		return {}
	var info := summary.duplicate(true)
	info["kind"] = picked.kind
	info["source_name"] = source_name_of(String(summary.get("source_id", "")))
	return {"info": info, "key": best["key"], "object": best["object"], "instance": best["instance"], "t": best_t}


func _click(screen: Vector2) -> void:
	var found := hit_at(screen)
	if found.is_empty():
		Session.selection().clear()
		_field.clear_highlight()
		return
	Session.select_context_object(found["info"])
	_field.set_highlight(found["key"], String(found["info"].get("id", "")))


## The name of the source `source_id` (T-156 B1), shared by the picker and the field; empty when the source is not listed.
static func source_name_of(source_id: String) -> String:
	for source: Dictionary in Session.sources():
		if String(source.get("id", "")) == source_id:
			return String(source.get("name", ""))
	return ""


static func _left_button(event: InputEvent) -> InputEventMouseButton:
	if not (event is InputEventMouseButton):
		return null
	var button := event as InputEventMouseButton
	if button.button_index != MOUSE_BUTTON_LEFT:
		return null
	return button
