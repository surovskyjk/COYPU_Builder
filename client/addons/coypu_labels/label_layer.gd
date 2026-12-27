class_name LabelLayer
extends Control
## The names in the 3D view (T-275): each a small rounded card on a leader that stands on its place, of a constant size on the screen. The
## layer lies over the view's viewport as the checks' overlay does, so it draws in the 3D view and in the plan view, in both looks.
##
## **Which labels show.** The candidates ([method set_items]) are looked at a slice a frame, so a frame's cost does not grow with their
## number: a cycle scans them against the camera, sorts what is in view (the selected one first, then the more important, then the nearer),
## and takes them in that order while their cards touch neither each other nor a floating panel, at most [constant LIMIT]. A label that is
## shown has the better of one that is not ([constant SHOWN_BONUS], and the smaller gap), so two of about the same rank do not take turns.
## In the driver's cab nothing of a label lies over the desk or the walls ([method ViewClearance.before_view]): it goes at once, without fading.
## A label behind the terrain ([method set_occlusion]) or beyond its distance ([constant DISTANCE_M], by importance) is not taken. What is
## taken fades in, what is not fades out. While the camera stands still and nothing fades, the layer does nothing.
##
## **How they are drawn.** The shown labels are canvas items that are only moved each frame: all cards and leaders are drawn from
## [LabelArt]'s one texture, the texts from the theme font's, so the layer adds three batches. The places are projected from float64
## anchors through [method Origin.local_of].

const LIMIT := 60
const SCAN_PER_FRAME := 128
const SOLVE_PER_FRAME := 24
## At most so many texts are shaped in one frame, and one sight line is cast against the terrain every so many frames.
const SHAPE_PER_FRAME := 4
const RAY_EVERY_FRAMES := 2
const FADE_S := 0.22
## A label comes in this long after it is taken, when the one it replaces has gone.
const FADE_IN_DELAY_S := 0.16
const SHOWN_BONUS := 0.3
const STORED_BONUS := 0.35
const SELECTED_BONUS := 10.0
const GAP_NEW_PX := 9.0
const GAP_SHOWN_PX := 3.0
## How far a label of importance 1, 2 and 3 is seen, and the part of that distance from which it pales.
const DISTANCE_M: Array[float] = [1500.0, 4500.0, 15000.0]
const PALE_FROM := 0.7
const PALE_ALPHA := 0.6
const LEADER_MIN_PX := 14.0
const LEADER_MAX_PX := 84.0
const TEXT_MAX_PX := 240.0
const FONT_PX := 13
const DETAIL_PX := 11
const PAD := Vector2(8.0, 4.0)
const DOT_PX := 8.0
const TEXT_COLOUR := Color(0.96, 0.97, 0.98)
const DETAIL_COLOUR := Color(0.72, 0.76, 0.8)
const LEADER_COLOUR := Color(0.95, 0.96, 0.97, 0.9)
const LEADER_SHADE := Color(0.05, 0.06, 0.08, 0.45)
## A sight line that meets the terrain within this of the label's top still reaches it.
const SIGHT_SLACK_M := 2.0
## A sight line is cast again when the camera has moved by this part of the label's distance.
const SIGHT_MOVED := 0.03

enum Phase { IDLE, SCAN, SOLVE }


## One label on the screen: its canvas items and its fade.
class Slot:
	extends RefCounted

	var item: LabelItem
	var index := -1  # in the layer's candidates; -1 when it is no longer one
	var alpha := 0.0
	var drawn_alpha := -1.0
	var delay := 0.0
	var wanted := false
	var selected := false
	var rect := Rect2()  # the card, view pixels
	var lift := -1.0  # the leader's length now drawn
	var anchor := Vector2.ZERO
	var base: RID
	var leader: RID
	var card: RID
	var title: RID
	var detail: RID


var _camera_source := Callable()
var _occlusion: TerrainOcclusion
var _items: Array[LabelItem] = []
var _local := PackedVector3Array()  # the render-space place of each candidate
var _reach := PackedFloat32Array()
var _rank := PackedFloat32Array()
var _off := PackedByteArray()  # 1: its category is hidden
var _sizes := PackedVector2Array()  # the card's size; zero until its text is shaped
var _lines: Array = []  # [title TextLine, detail TextLine or null] of each candidate shaped
var _sight := PackedByteArray()  # 0 not known, 1 seen, 2 behind the terrain
var _sight_from := PackedVector3Array()
var _slot_of := {}  # key -> Slot
var _free: Array[Slot] = []
var _parents: Array[RID] = []
var _phase := Phase.IDLE
var _cursor := 0
var _order := PackedFloat64Array()
var _taken := {}  # candidate index -> true
var _taken_rects: Array[Rect2] = []
var _taken_leaders: Array[Rect2] = []  # T-301: a leader keeps clear of the other cards, as the cards do of each other
var _blocked: Array[Rect2] = []
var _before: Array[Rect2] = []  # what stands before the camera: the cab round it
var _dirty := true
var _fading := false
var _selected_key := ""
var _camera_seen := Projection()
var _size_seen := Vector2.ZERO
var _to_clip := Projection()
var _eye := Vector3.ZERO
var _up_px := false  # whether a height stands up on the screen: not in a plan view
var _flat_distance := 0.0  # the distance an orthographic view stands for
var _rays := PackedInt32Array()  # the candidates whose sight line is to be cast, one a frame
var _ray_wanted := {}
var _ray_wait := 0
var _shapes_left := 0
var _at_foot := Vector2.ZERO
var _at_rect := Rect2()
var _at_lift := 0.0
var _at_distance := 0.0
var _frame_usec := 0


func _init() -> void:
	name = "LabelLayer"
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	for i in 3:  # the cards, the titles, the second lines: one parent each, so that each is drawn in one go
		var parent := RenderingServer.canvas_item_create()
		RenderingServer.canvas_item_set_parent(parent, get_canvas_item())
		RenderingServer.canvas_item_set_draw_index(parent, i)
		_parents.append(parent)
	for i in LIMIT:
		_free.append(_new_slot())


func _notification(what: int) -> void:
	if what != NOTIFICATION_PREDELETE:
		return
	for slot: Slot in _free + _slot_of.values():
		for rid: RID in [slot.leader, slot.card, slot.base, slot.title, slot.detail]:
			RenderingServer.free_rid(rid)
	for parent: RID in _parents:
		RenderingServer.free_rid(parent)


## Takes the labels' distances for the present drawing distance (T-340).
func follow_draw_distance() -> void:
	for i in _items.size():
		_reach[i] = DrawDistance.limit(DISTANCE_M[clampi(_items[i].importance, 1, 3) - 1])
	_dirty = true


func _ready() -> void:
	add_to_group(DrawDistance.FOLLOWERS)
	Origin.origin_shifted.connect(_on_origin_shifted)


## `camera_source` returns the view's active [Camera3D].
func setup(camera_source: Callable) -> void:
	_camera_source = camera_source


## The terrain that hides what lies behind it, or null.
func set_occlusion(occlusion: TerrainOcclusion) -> void:
	_occlusion = occlusion


## The labels that may show. One that was shown under the same key stays where it is.
func set_items(items: Array[LabelItem]) -> void:
	var known := {}
	for i in _items.size():
		known[_items[i].key] = i
	var sizes := _sizes
	var lines := _lines
	var sight := _sight
	var sight_from := _sight_from
	var before := _items
	var count := items.size()
	_items = items
	_sizes = PackedVector2Array()
	_sizes.resize(count)
	_lines = []
	_lines.resize(count)
	_sight = PackedByteArray()
	_sight.resize(count)
	_sight_from = PackedVector3Array()
	_sight_from.resize(count)
	_reach.resize(count)
	_rank.resize(count)
	_off.resize(count)
	for slot: Slot in _slot_of.values():
		slot.index = -1
	for i in count:
		var item := items[i]
		var importance := clampi(item.importance, 1, 3)
		_reach[i] = DrawDistance.limit(DISTANCE_M[importance - 1])
		_rank[i] = importance + item.bias + (STORED_BONUS if item.select_kind == SelectionState.KIND_LABEL else 0.0)
		var old := int(known.get(item.key, -1))
		var same_text := old >= 0 and before[old].text == item.text and before[old].detail == item.detail
		if same_text:
			_sizes[i] = sizes[old]
			_lines[i] = lines[old]
		if old >= 0 and before[old].position == item.position:
			_sight[i] = sight[old]
			_sight_from[i] = sight_from[old]
		var slot: Slot = _slot_of.get(item.key)
		if slot != null:
			var redraw := not same_text or before[old].colour != item.colour
			slot.index = i
			slot.item = item
			if redraw:
				_shape(i)
				_draw_slot(slot)
	_rays.clear()
	_ray_wanted.clear()
	_on_origin_shifted(Vector3.ZERO)
	refresh_visibility()


func items() -> Array[LabelItem]:
	return _items


## Reads the Layers panel's switches again: the group's, and each category's.
func refresh_visibility() -> void:
	var layers := Session.layers()
	var group := layers.is_visible("labels")
	var shown := {}
	for category: String in LabelItem.CATEGORIES:
		shown[category] = group and layers.is_visible(LabelItem.layer_id(category))
	for i in _items.size():
		_off[i] = 0 if shown.get(_items[i].category, group) else 1
	_restart()


## The label that is selected, by key, or "": it is shown before every other, and its card is marked.
func set_selected(key: String) -> void:
	if key == _selected_key:
		return
	_selected_key = key
	for slot: Slot in _slot_of.values():
		var selected := slot.item.key == key
		if selected != slot.selected:
			slot.selected = selected
			if slot.index >= 0:
				_draw_slot(slot)
	_restart()


## The labels on the screen that are not on their way out, by key.
func shown_keys() -> PackedStringArray:
	var out := PackedStringArray()
	for slot: Slot in _slot_of.values():
		if slot.wanted:
			out.append(slot.item.key)
	return out


## The card of each label on the screen that is not on its way out, by key, in view pixels.
func shown_rects() -> Dictionary:
	var out := {}
	for slot: Slot in _slot_of.values():
		if slot.wanted:
			out[slot.item.key] = slot.rect
	return out


func alpha_of(key: String) -> float:
	var slot: Slot = _slot_of.get(key)
	return maxf(slot.alpha, 0.0) if slot != null else 0.0


## Where the label's leader stands, in view pixels, or null when it is not on the screen.
func anchor_of(key: String) -> Variant:
	var slot: Slot = _slot_of.get(key)
	return slot.anchor if slot != null else null


## The label whose card is at `at` (view pixels), or null.
func pick(at: Vector2) -> LabelItem:
	if not is_visible_in_tree():
		return null
	for slot: Slot in _slot_of.values():
		if slot.wanted and slot.alpha > 0.3 and slot.rect.grow(2.0).has_point(at):
			return slot.item
	return null


## Whether the layer has settled: the cycle is done and nothing fades.
func is_settled() -> bool:
	return _phase == Phase.IDLE and not _dirty and not _fading and _rays.is_empty()


## What the last frame cost, in microseconds.
func frame_usec() -> int:
	return _frame_usec


func _process(delta: float) -> void:
	var from := Time.get_ticks_usec()
	if is_visible_in_tree() and _camera_source.is_valid():
		step(delta, _camera_source.call())
	_frame_usec = Time.get_ticks_usec() - from


## One frame: a slice of the cycle, then the shown labels' places and fades.
func step(delta: float, camera: Camera3D) -> void:
	if camera == null or camera is XRCamera3D or not camera.is_inside_tree() or size.x < 1.0:
		return
	var frame := camera.get_camera_projection() * Projection(camera.global_transform.affine_inverse())
	var moved := frame != _camera_seen or size != _size_seen
	if not moved and not _dirty and not _fading and _phase == Phase.IDLE and _rays.is_empty():
		return
	if moved:
		_camera_seen = frame
		_size_seen = size
		_to_clip = frame
		_eye = camera.global_position
		var flat := camera.projection == Camera3D.PROJECTION_ORTHOGONAL
		_flat_distance = camera.size if flat else 0.0
		_up_px = absf(camera.global_transform.basis.z.y) < 0.996
		_dirty = true
	_shapes_left = SHAPE_PER_FRAME
	_ray_wait -= 1
	if _ray_wait <= 0 and not _rays.is_empty():
		_ray_wait = RAY_EVERY_FRAMES
		var next := _rays[0]
		_rays.remove_at(0)
		_ray_wanted.erase(next)
		_cast_sight(next)
	match _phase:
		Phase.IDLE:
			if _dirty:
				_dirty = false
				_phase = Phase.SCAN
				_cursor = 0
				_order.clear()
				_scan()
		Phase.SCAN:
			_scan()
		Phase.SOLVE:
			_solve()
	if moved or _fading or not _slot_of.is_empty():
		_move_slots(delta)


func _restart() -> void:
	_dirty = true
	_phase = Phase.IDLE


func _on_origin_shifted(delta: Vector3) -> void:
	_local.resize(_items.size())
	for i in _items.size():
		_local[i] = Origin.local_of(_items[i].position)
	for i in _sight_from.size():
		_sight_from[i] -= delta
	_restart()


# --- the cycle ------------------------------------------------------------------------------------------------------

func _scan() -> void:
	var end := mini(_cursor + SCAN_PER_FRAME, _items.size())
	for i in range(_cursor, end):
		if _off[i] == 1:
			continue
		var p := _local[i]
		var clip := _to_clip * Vector4(p.x, p.y, p.z, 1.0)
		var w := clip.w
		if w <= 0.01 or absf(clip.x) > w * 1.02 or absf(clip.y) > w * 1.02:
			continue
		var distance := _flat_distance if _flat_distance > 0.0 else w
		var key := _items[i].key
		var shown := _is_wanted(key)
		var part := distance / _reach[i]
		var selected := key == _selected_key
		if part > (1.08 if shown else 1.0) and not selected:
			continue
		var score := _rank[i] - minf(part, 1.0) + (SHOWN_BONUS if shown else 0.0) + (SELECTED_BONUS if selected else 0.0)
		# One number holds the rank and the index, so the engine sorts them without a callback.
		_order.append(floorf((20.0 - score) * 1.0e5) * 1.0e6 + i)
	_cursor = end
	if _cursor < _items.size():
		return
	_order.sort()
	_phase = Phase.SOLVE
	_cursor = 0
	_taken.clear()
	_taken_rects.clear()
	_taken_leaders.clear()
	_blocked = ViewClearance.panels(self)
	_before = ViewClearance.before_view(self)


func _solve() -> void:
	var end := mini(_cursor + SOLVE_PER_FRAME, _order.size())
	while _cursor < end and _taken.size() < LIMIT:
		var i := int(fmod(_order[_cursor], 1.0e6))
		if _sizes[i] == Vector2.ZERO:
			if _shapes_left <= 0:
				return
			_shapes_left -= 1
			_shape(i)
		if _project(i):
			var rect := _at_rect
			var gap := GAP_SHOWN_PX if _is_wanted(_items[i].key) else GAP_NEW_PX
			var leader := leader_rect(_at_foot, _at_lift)
			if _is_free(rect, leader, gap) and _looks_out(rect, leader):
				var sight := _sight_of(i)
				if sight == 1 or _items[i].key == _selected_key:
					_taken[i] = true
				if sight != 2 or _items[i].key == _selected_key:
					_taken_rects.append(rect)  # a label whose sight line waits keeps its room
					_taken_leaders.append(leader)
		_cursor += 1
	if _cursor < _order.size() and _taken.size() < LIMIT:
		return
	_settle_slots()
	_phase = Phase.IDLE


## The strip a leader of length `lift` covers above its place `foot`, in view pixels.
static func leader_rect(foot: Vector2, lift: float) -> Rect2:
	return Rect2(foot.round() - Vector2(1.5, lift), Vector2(3.0, lift))


func _is_free(rect: Rect2, leader: Rect2, gap: float) -> bool:
	if not Rect2(Vector2.ZERO, size).encloses(rect) or not ViewClearance.rect_clear(rect, _blocked):
		return false
	var wide := rect.grow(gap)
	for other: Rect2 in _taken_rects:
		if other.intersects(wide) or other.intersects(leader):
			return false
	for other: Rect2 in _taken_leaders:
		if other.intersects(rect):
			return false
	return true


## Whether neither the card nor the leader with its place lies over what stands before the camera.
func _looks_out(rect: Rect2, leader: Rect2) -> bool:
	return _before.is_empty() or ViewClearance.rect_clear(rect, _before) and ViewClearance.rect_clear(leader.grow(DOT_PX * 0.5), _before)


func _is_wanted(key: String) -> bool:
	var slot: Slot = _slot_of.get(key)
	return slot != null and slot.wanted


## 1 when the camera sees the label's place, 2 when the terrain hides it, 0 when that is not known yet: its sight line then waits its turn,
## and so does one cast from too far away from where the camera is now.
func _sight_of(i: int) -> int:
	if _occlusion == null:
		return 1
	var known := _sight[i]
	var distance := _eye.distance_to(_local[i])
	if (known == 0 or _eye.distance_to(_sight_from[i]) > SIGHT_MOVED * distance) and not _ray_wanted.has(i):
		_ray_wanted[i] = true
		_rays.append(i)
	return known


## Casts the sight line of candidate `i` against the terrain, to the top of the label.
func _cast_sight(i: int) -> void:
	var top := _local[i] + Vector3(0.0, maxf(_items[i].height_m, 1.0), 0.0)
	var way := top - _eye
	var distance := way.length()
	var before := _sight[i]
	if _flat_distance > 0.0 or distance <= SIGHT_SLACK_M:
		_sight[i] = 1
	else:
		_sight[i] = 2 if _occlusion.hit_t(_eye, way / distance, distance - SIGHT_SLACK_M) != INF else 1
	_sight_from[i] = _eye
	if _sight[i] != before:
		_dirty = true


## Gives every label taken a slot, and lets the others go.
func _settle_slots() -> void:
	for slot: Slot in _slot_of.values():
		slot.wanted = slot.index >= 0 and _taken.has(slot.index)
	for i: int in _taken:
		var key := _items[i].key
		if _slot_of.has(key):
			continue
		if _free.is_empty():
			_dirty = true  # a label on its way out holds the slot: the next cycle finds it free
			break
		var slot: Slot = _free.pop_back()
		slot.item = _items[i]
		slot.index = i
		slot.alpha = 0.0
		slot.drawn_alpha = -1.0
		slot.delay = FADE_IN_DELAY_S
		slot.wanted = true
		slot.selected = key == _selected_key
		_slot_of[key] = slot
		_draw_slot(slot)
	_fading = true


# --- the shown labels -----------------------------------------------------------------------------------------------

## Puts the place of candidate `i` on the screen into [member _at_foot], [member _at_rect], [member _at_lift] and [member _at_distance].
## False when it is behind the camera. (Members, not a result: it runs for every shown label in every frame.)
func _project(i: int) -> bool:
	var p := _local[i]
	var clip := _to_clip * Vector4(p.x, p.y, p.z, 1.0)
	if clip.w <= 0.01:
		return false
	_at_foot = Vector2(clip.x / clip.w * 0.5 + 0.5, 0.5 - clip.y / clip.w * 0.5) * size
	var lift := LEADER_MIN_PX
	if _up_px:
		var top := _to_clip * Vector4(p.x, p.y + _items[i].height_m, p.z, 1.0)
		if top.w > 0.01:
			lift = clampf(_at_foot.y - (0.5 - top.y / top.w * 0.5) * size.y, LEADER_MIN_PX, LEADER_MAX_PX)
	var box := _sizes[i]
	_at_lift = roundf(lift)
	_at_rect = Rect2(_at_foot.round() - Vector2(roundf(box.x * 0.5), _at_lift + box.y), box)
	_at_distance = _flat_distance if _flat_distance > 0.0 else clip.w
	return true


func _move_slots(delta: float) -> void:
	_fading = false
	var gone: Array[String] = []
	if not _slot_of.is_empty():
		_before = ViewClearance.before_view(self)
	for key: String in _slot_of:
		var slot: Slot = _slot_of[key]
		var seen := slot.index >= 0 and _project(slot.index)
		if slot.wanted and slot.index >= 0:
			if slot.delay > 0.0:
				slot.delay -= delta
				_fading = true
			elif slot.alpha < 1.0:
				slot.alpha = minf(slot.alpha + delta / FADE_S, 1.0)
				_fading = _fading or slot.alpha < 1.0
		else:
			slot.alpha -= delta / FADE_S
			_fading = true
		if slot.alpha <= 0.0 and not slot.wanted or not seen and slot.index >= 0 or seen and not _looks_out(_at_rect, leader_rect(_at_foot, _at_lift)):
			gone.append(key)
			continue
		var pale := 1.0
		if seen:
			slot.anchor = _at_foot
			slot.rect = _at_rect
			var part := _at_distance / _reach[slot.index]
			if part > PALE_FROM:
				pale = lerpf(1.0, PALE_ALPHA, minf((part - PALE_FROM) / (1.0 - PALE_FROM), 1.0))
			_place_slot(slot)
		var alpha := smoothstep(0.0, 1.0, slot.alpha) * pale
		if absf(alpha - slot.drawn_alpha) > 0.004:
			slot.drawn_alpha = alpha
			var tint := Color(1.0, 1.0, 1.0, alpha)
			RenderingServer.canvas_item_set_modulate(slot.base, tint)
			RenderingServer.canvas_item_set_modulate(slot.title, tint)
			RenderingServer.canvas_item_set_modulate(slot.detail, tint)
	for key: String in gone:
		_release(key)


func _place_slot(slot: Slot) -> void:
	var foot := slot.anchor.round()
	var corner := slot.rect.position
	RenderingServer.canvas_item_set_transform(slot.base, Transform2D(0.0, foot))
	if slot.lift != _at_lift:
		slot.lift = _at_lift
		RenderingServer.canvas_item_set_transform(slot.leader, Transform2D(Vector2.RIGHT, Vector2(0.0, _at_lift), Vector2(0.0, -_at_lift)))
		RenderingServer.canvas_item_set_transform(slot.card, Transform2D(0.0, corner - foot))
	RenderingServer.canvas_item_set_transform(slot.title, Transform2D(0.0, corner))
	if not slot.item.detail.is_empty():
		RenderingServer.canvas_item_set_transform(slot.detail, Transform2D(0.0, corner))


func _release(key: String) -> void:
	var slot: Slot = _slot_of[key]
	_slot_of.erase(key)
	for rid: RID in [slot.base, slot.leader, slot.card, slot.title, slot.detail]:
		RenderingServer.canvas_item_clear(rid)
	slot.item = null
	slot.index = -1
	slot.wanted = false
	_free.append(slot)
	_dirty = true


func _new_slot() -> Slot:
	var slot := Slot.new()
	slot.base = RenderingServer.canvas_item_create()
	RenderingServer.canvas_item_set_parent(slot.base, _parents[0])
	slot.leader = RenderingServer.canvas_item_create()
	RenderingServer.canvas_item_set_parent(slot.leader, slot.base)
	RenderingServer.canvas_item_set_draw_behind_parent(slot.leader, true)
	slot.card = RenderingServer.canvas_item_create()
	RenderingServer.canvas_item_set_parent(slot.card, slot.base)
	slot.title = RenderingServer.canvas_item_create()
	RenderingServer.canvas_item_set_parent(slot.title, _parents[1])
	slot.detail = RenderingServer.canvas_item_create()
	RenderingServer.canvas_item_set_parent(slot.detail, _parents[2])
	return slot


# --- the drawing ----------------------------------------------------------------------------------------------------

## Shapes the texts of candidate `i` and measures its card.
func _shape(i: int) -> void:
	var item := _items[i]
	var title := _line(item.text, FONT_PX)
	var detail: TextLine = null if item.detail.is_empty() else _line(item.detail, DETAIL_PX)
	_lines[i] = [title, detail]
	var wide := title.get_size().x + _text_left(item)
	var high := title.get_size().y
	if detail != null:
		wide = maxf(wide, detail.get_size().x + _text_left(item))
		high += detail.get_size().y - 1.0
	_sizes[i] = Vector2(ceilf(wide + PAD.x), ceilf(high + 2.0 * PAD.y))


func _line(text: String, font_px: int) -> TextLine:
	var line := TextLine.new()
	line.add_string(text, get_theme_default_font(), font_px)
	if line.get_size().x > TEXT_MAX_PX:
		line.width = TEXT_MAX_PX
		line.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	return line


## Where the text starts in the card: after the category's dot, which a kilometre has not.
static func _text_left(item: LabelItem) -> float:
	return PAD.x if item.category == LabelItem.KM else PAD.x + DOT_PX + 5.0


func _draw_slot(slot: Slot) -> void:
	var item := slot.item
	slot.lift = -1.0
	var art := LabelArt.texture().get_rid()
	for rid: RID in [slot.base, slot.leader, slot.card, slot.title, slot.detail]:
		RenderingServer.canvas_item_clear(rid)
	var box := _sizes[slot.index]
	_patch(slot.leader, Rect2(-1.5, 0.0, 3.0, 1.0), LabelArt.SOLID, Vector2.ZERO, LEADER_SHADE, art)
	_patch(slot.leader, Rect2(-0.5, 0.0, 1.0, 1.0), LabelArt.SOLID, Vector2.ZERO, LEADER_COLOUR, art)
	_patch(slot.base, Rect2(-4.0, -4.0, 8.0, 8.0), LabelArt.DISC, Vector2.ZERO, item.colour, art)
	_patch(slot.card, Rect2(Vector2.ZERO, box), LabelArt.PLATE_SELECTED if slot.selected else LabelArt.PLATE, LabelArt.PLATE_MARGIN, Color.WHITE, art)
	var lines: Array = _lines[slot.index]
	var title: TextLine = lines[0]
	var detail: TextLine = lines[1]
	var left := _text_left(item)
	if item.category != LabelItem.KM:
		var middle := PAD.y + title.get_size().y * 0.5
		_patch(slot.card, Rect2(PAD.x - 1.0, middle - DOT_PX * 0.5, DOT_PX, DOT_PX), LabelArt.DISC, Vector2.ZERO, item.colour, art)
	title.draw(slot.title, Vector2(left, PAD.y), DETAIL_COLOUR if item.category == LabelItem.KM else TEXT_COLOUR)
	if detail != null:
		detail.draw(slot.detail, Vector2(left, PAD.y + title.get_size().y - 1.0), DETAIL_COLOUR)


## Everything of a card is a nine-patch of the one texture, also what does not stretch, so that the renderer keeps it in one batch.
static func _patch(to: RID, rect: Rect2, source: Rect2, margin: Vector2, tint: Color, art: RID) -> void:
	RenderingServer.canvas_item_add_nine_patch(to, rect, source, art, margin, margin, RenderingServer.NINE_PATCH_STRETCH, RenderingServer.NINE_PATCH_STRETCH, true, tint)
