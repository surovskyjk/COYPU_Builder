class_name ViewClearance
extends RefCounted
## Which parts of the 3D view a floating panel covers (T-199 item 1). The shell's floating cards are translucent in Sandbox, so a 2D
## overlay drawn in the view (a label, a marker, the plan's furniture) shows through a card laid over it. Each such overlay asks this
## class for the rectangles the shell's [method UiShell.view_exclusions] reports, and draws nothing inside them. The rectangles are in the
## view's own pixels, the same space an overlay of the view draws in.

const SHELL_GROUP := &"ui_shell"
## The nodes that know what of the 3D scene stands before the view's own camera (`view_cover() -> Array[Rect2]`): the driver's desk and the walls of the cab.
const COVER_GROUP := &"view_cover"


## Where an overlay of the view draws nothing: under the panels, and over the cab's desk and walls.
static func blocked(from: Node) -> Array[Rect2]:
	var rects := panels(from)
	rects.append_array(before_view(from))
	return rects


## What of the scene stands before the camera, in the view's pixels. A name or a mark lies on something behind it, so it is not drawn there.
static func before_view(from: Node) -> Array[Rect2]:
	var rects: Array[Rect2] = []
	if from != null and from.is_inside_tree():
		for node in from.get_tree().get_nodes_in_group(COVER_GROUP):
			rects.append_array(node.call(&"view_cover"))
	return rects


## The rectangles the floating panels and open windows cover over the view, in the view's pixels. Empty when no shell is in the tree, so an
## overlay drawn alone (a test, or Engineering's docked layout with nothing over the view) keeps everything it draws.
static func panels(from: Node) -> Array[Rect2]:
	var rects: Array[Rect2] = []
	if from == null or not from.is_inside_tree():
		return rects
	var shell := from.get_tree().get_first_node_in_group(SHELL_GROUP)
	if shell == null or not shell.has_method(&"view_exclusions"):
		return rects
	for rect: Variant in shell.call(&"view_exclusions"):
		rects.append(rect as Rect2)
	return rects


## The screen offset, in view pixels from the view's centre (right and down positive), that puts a fly-to's target at the centre of the
## view's free rectangle (T-199 item 1). Zero when no shell is in the tree or nothing covers the view.
static func framing_offset_px(from: Node) -> Vector2:
	if from == null or not from.is_inside_tree():
		return Vector2.ZERO
	var shell := from.get_tree().get_first_node_in_group(SHELL_GROUP)
	if shell == null or not shell.has_method(&"framing_offset_px"):
		return Vector2.ZERO
	return shell.call(&"framing_offset_px") as Vector2


## Whether `rect` touches none of `covered`.
static func rect_clear(rect: Rect2, covered: Array[Rect2]) -> bool:
	for cover: Rect2 in covered:
		if cover.intersects(rect):
			return false
	return true


## Whether `point` lies in none of `covered`.
static func point_clear(point: Vector2, covered: Array[Rect2]) -> bool:
	for cover: Rect2 in covered:
		if cover.has_point(point):
			return false
	return true
