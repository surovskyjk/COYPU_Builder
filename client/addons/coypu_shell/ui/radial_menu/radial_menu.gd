class_name RadialMenu
extends Control
## The right-click menu (T-274): a ring of up to eight icons around the pointer, chosen by what is under it. The hub names what was hit; an
## item's name, and why it cannot be chosen when it is disabled, shows beside it on hover and focus. An item may open a second ring of its
## children, and the hub then leads back.
##
## The menu knows no feature. Each feature registers a provider ([method register]), which gets a [RadialContext] and answers its items
## ([RadialItems] says what an item is). A feature with a tool that takes the pointer adds a guard ([method add_guard]), and the ring stays
## shut while that tool is in progress.
##
## The menu draws itself and reads the pointer and the keys before the GUI does while it is open, so nothing under it acts. It must
## therefore be the last node of the scene that reads input: the composition root adds it after every editor.

signal opened(context: RadialContext)
signal closed()
## The item `id` was chosen: its action has run.
signal chosen(id: String)

## The opening, from the first drawn frame to the whole ring, in seconds; none with reduced motion.
const OPEN_S := 0.1
const OPEN_FROM_SCALE := 0.82
const ICON_PX := 24.0
const THUMBNAIL_PX := 40.0
const DISABLED_ALPHA := 0.36
const PILL_PAD := Vector2(11.0, 6.0)
const PILL_WRAP_PX := 230.0
const HUB_TEXT_PX := 88.0
## A held button's release chooses only once the pointer has moved this far from where the ring opened.
const HELD_MOVE_PX := 14.0

var _items := RadialItems.new()
var _guards: Array[Callable] = []
var _context: RadialContext
## The rings from the first to the one shown: `{title, items, hovered}`.
var _levels: Array[Dictionary] = []
var _centre := Vector2.ZERO
var _bounds := Rect2()
var _scale := 1.0
var _held := false
var _held_from := Vector2.ZERO
var _held_moved := false
var _pointer := Vector2.ZERO
var _hub_hovered := false
var _progress := 1.0
var _swallow_release := {}  # mouse button -> true: its release belongs to a press the menu took
var _icons := {}  # icon name -> Texture2D: a texture must outlive the frame it is drawn in
var _keys_last := false  # the ring was last moved in with the keys: the next one focuses its first item
## Test seam: `() -> bool`, whether motion is reduced. Empty asks the system.
var _reduced_motion := Callable()


func _init() -> void:
	name = "RadialMenu"
	set_anchors_preset(Control.PRESET_FULL_RECT)
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	visible = false
	set_process(false)


## Adds a provider of items: `(context: RadialContext) -> Array`. See [RadialItems].
func register(provider: Callable) -> void:
	_items.register(provider)


func unregister(provider: Callable) -> void:
	_items.unregister(provider)


## Adds a guard: `() -> bool`, true while a tool that takes the pointer is in progress. The ring does not open then.
func add_guard(guard: Callable) -> void:
	if not _guards.has(guard):
		_guards.append(guard)


## Whether a tool in progress keeps the right click for itself.
func is_guarded() -> bool:
	for guard in _guards:
		if guard.is_valid() and bool(guard.call()):
			return true
	return false


func set_reduced_motion_source(source: Callable) -> void:
	_reduced_motion = source


## Opens the ring for `context` at `at` inside `bounds`, both in this control's coordinates. `held` says the right button that opened it is
## still down: its release then chooses. `from_keys` puts the focus on the first item. False, and nothing opens, while a tool is in
## progress or when no provider has an item.
func open_at(at: Vector2, bounds: Rect2, context: RadialContext, held := false, from_keys := false) -> bool:
	close()
	if context == null or is_guarded():
		return false
	var items := _items.collect(context)
	if items.is_empty():
		return false
	_context = context
	_bounds = bounds
	_scale = RadialLayout.fit_scale(bounds.size)
	_centre = RadialLayout.ring_centre(at, bounds, _scale)
	_held = held
	_held_from = at
	_held_moved = false
	_pointer = at
	_levels = []
	visible = true
	_push(context.title, items, 0 if from_keys else RadialLayout.HUB)
	opened.emit(context)
	return true


func is_open() -> bool:
	return visible and not _levels.is_empty()


func close() -> void:
	if not is_open():
		return
	_levels = []
	_context = null
	_held = false
	visible = false
	set_process(false)
	closed.emit()


func context() -> RadialContext:
	return _context


## The items of the ring shown.
func items() -> Array[Dictionary]:
	if _levels.is_empty():
		return []
	return _levels.back()["items"]


## The item `item_id` of the ring shown, or an empty dictionary.
func item(item_id: String) -> Dictionary:
	for entry in items():
		if String(entry["id"]) == item_id:
			return entry
	return {}


func index_of(item_id: String) -> int:
	var shown := items()
	for index in shown.size():
		if String(shown[index]["id"]) == item_id:
			return index
	return RadialLayout.HUB


## The index of the item under the pointer or the keyboard's focus, or [constant RadialLayout.HUB].
func hovered() -> int:
	return int(_levels.back()["hovered"]) if not _levels.is_empty() else RadialLayout.HUB


## How many rings deep the menu is: 1 for the first, 0 when it is shut.
func depth() -> int:
	return _levels.size()


func centre() -> Vector2:
	return _centre


func ring_scale() -> float:
	return _scale


func hub_text() -> String:
	if _levels.is_empty():
		return ""
	var title := String(_levels.back()["title"])
	if depth() > 1 or _context == null or _context.detail.is_empty():
		return title
	return "%s · %s" % [title, _context.detail.replace("\n", " · ")]


## The text beside the hovered item: its name, and why it cannot be chosen when it is disabled.
func pill_text() -> String:
	var shown := items()
	var index := hovered()
	if index < 0 or index >= shown.size():
		return ""
	var entry := shown[index]
	var why := String(entry.get("why", ""))
	return String(entry["text"]) if RadialItems.is_enabled(entry) or why.is_empty() else "%s\n%s" % [String(entry["text"]), why]


## Chooses the item `index` of the ring shown: opens its own ring, or shuts the menu and runs its action. A disabled item only shows why.
func choose(index: int) -> void:
	var shown := items()
	if index < 0 or index >= shown.size():
		return
	var entry := shown[index]
	_held = false
	_set_hovered(index)
	if not RadialItems.is_enabled(entry):
		queue_redraw()
		return
	if RadialItems.has_children(entry):
		var children := RadialItems.children_of(entry)
		if not children.is_empty():
			_push(String(entry["text"]), children, 0 if _keys_last else RadialLayout.HUB)
		return
	close()
	var action: Variant = entry.get("action")
	if action is Callable and (action as Callable).is_valid():
		(action as Callable).call()
	chosen.emit(String(entry["id"]))


## One ring back; the first ring shuts the menu.
func back() -> void:
	if depth() <= 1:
		close()
		return
	_levels.pop_back()
	_hub_hovered = false
	_animate()


func _push(title: String, ring: Array[Dictionary], focus: int) -> void:
	_keys_last = focus >= 0
	_levels.append({"title": title, "items": ring, "hovered": focus})
	_hub_hovered = false
	_animate()
	_announce()


func _set_hovered(index: int) -> void:
	if _levels.is_empty() or int(_levels.back()["hovered"]) == index:
		return
	_levels.back()["hovered"] = index
	_announce()
	queue_redraw()


## The focused item for a screen reader.
func _announce() -> void:
	accessibility_name = hub_text()
	accessibility_description = pill_text()


func _animate() -> void:
	_progress = 1.0 if is_motion_reduced() else 0.0
	set_process(_progress < 1.0)
	queue_redraw()


func is_motion_reduced() -> bool:
	if _reduced_motion.is_valid():
		return bool(_reduced_motion.call())
	return DisplayServer.accessibility_should_reduce_animation() == 1


func _process(delta: float) -> void:
	_progress = minf(_progress + delta / OPEN_S, 1.0)
	queue_redraw()
	if _progress >= 1.0:
		set_process(false)


func _notification(what: int) -> void:
	# The view changed under the ring: its place means nothing any more.
	if what == NOTIFICATION_RESIZED and is_open():
		close()


# --- the pointer and the keys ---------------------------------------------------------------------------------------

func _input(event: InputEvent) -> void:
	if handle_event(make_input_local(event)) and get_viewport() != null:
		get_viewport().set_input_as_handled()


## An event in this control's coordinates. True when the menu took it, so nothing else sees it.
func handle_event(event: InputEvent) -> bool:
	var button := event as InputEventMouseButton
	if button != null and not button.pressed and _swallow_release.has(button.button_index):
		_swallow_release.erase(button.button_index)
		return true
	if button != null and button.pressed:
		_swallow_release.erase(button.button_index)  # the release never came: this press has one of its own
	if not is_open():
		return false
	if button != null:
		return _on_button(button)
	if event is InputEventMouseMotion:
		_on_motion((event as InputEventMouseMotion).position)
		return true
	if event is InputEventKey:
		return _on_key(event as InputEventKey)
	return false


func _on_motion(at: Vector2) -> void:
	_pointer = at
	if _held and at.distance_to(_held_from) >= HELD_MOVE_PX:
		_held_moved = true
	var hit := RadialLayout.item_at(at, _centre, items().size(), _scale, _held)
	var hub := hit == RadialLayout.HUB
	if hub != _hub_hovered:
		_hub_hovered = hub
		queue_redraw()
	_keys_last = false
	_set_hovered(maxi(hit, RadialLayout.HUB))


func _on_button(button: InputEventMouseButton) -> bool:
	if not button.pressed:
		# The release that ends the press that opened the ring. It is never taken: the view under the ring saw the press.
		if _held and button.button_index == MOUSE_BUTTON_RIGHT:
			_on_motion(button.position)
			var chooses := _held_moved and hovered() >= 0
			_held = false
			if chooses:
				choose(hovered())
		return false
	match button.button_index:
		MOUSE_BUTTON_LEFT:
			_swallow_release[MOUSE_BUTTON_LEFT] = true
			if button.double_click:
				return true  # the second press of a double click must not choose in the ring the first one opened
			_on_motion(button.position)
			var hit := RadialLayout.item_at(button.position, _centre, items().size(), _scale)
			if hit == RadialLayout.HUB:
				back()
			elif hit == RadialLayout.OUTSIDE:
				close()
			else:
				choose(hit)
			return true
		MOUSE_BUTTON_RIGHT:
			_swallow_release[MOUSE_BUTTON_RIGHT] = true
			close()
			return true
	# The wheel and the middle button move the view: the ring goes and the view gets them.
	close()
	return false


func _on_key(key: InputEventKey) -> bool:
	if not key.pressed:
		return false
	var count := items().size()
	match key.keycode:
		KEY_SHIFT, KEY_CTRL, KEY_ALT, KEY_META:
			return false
		KEY_ESCAPE, KEY_MENU, KEY_F10:
			if not key.echo:
				close()
		KEY_RIGHT, KEY_DOWN:
			_focus_step(1, count)
		KEY_LEFT, KEY_UP:
			_focus_step(-1, count)
		KEY_TAB:
			_focus_step(-1 if key.shift_pressed else 1, count)
		KEY_HOME:
			_focus_step(1, count, RadialLayout.HUB)
		KEY_END:
			_focus_step(-1, count, RadialLayout.HUB)
		KEY_ENTER, KEY_KP_ENTER, KEY_SPACE:
			if not key.echo:
				_keys_last = true
				choose(hovered())
		KEY_BACKSPACE:
			if not key.echo:
				back()
		_:
			var digit := digit_of(key.keycode)
			if digit >= 1 and digit <= count and not key.echo:
				_keys_last = true
				choose(digit - 1)
	return true


func _focus_step(step: int, count: int, from: int = hovered()) -> void:
	_keys_last = true
	_hub_hovered = false
	_set_hovered(RadialLayout.walk(from, step, count))


## The digit of a key of the row or of the keypad, or -1.
static func digit_of(keycode: Key) -> int:
	if keycode >= KEY_0 and keycode <= KEY_9:
		return keycode - KEY_0
	if keycode >= KEY_KP_0 and keycode <= KEY_KP_9:
		return keycode - KEY_KP_0
	return -1


# --- drawing --------------------------------------------------------------------------------------------------------

func _draw() -> void:
	if not is_open():
		return
	var eased := 1.0 - pow(1.0 - _progress, 3.0)
	var shown_scale := _scale * lerpf(OPEN_FROM_SCALE, 1.0, eased)
	modulate.a = lerpf(0.25, 1.0, eased)
	draw_set_transform(_centre, 0.0, Vector2.ONE * shown_scale)
	var look := _look()
	_disc(Vector2.ZERO, RadialLayout.PLATE_R, Color(look["surface"], 0.94), look["border"], 16)
	var shown := items()
	var focus := hovered()
	if focus >= 0 and focus < shown.size():
		_draw_sector(focus, shown.size(), look)
	for index in shown.size():
		_draw_button(index, shown[index], index == focus, look)
	_draw_hub(look)
	draw_set_transform(Vector2.ZERO)
	if focus >= 0 and focus < shown.size():
		_draw_pill(focus, shown.size(), shown[focus])


## The colours of the shell's theme: the panel's surface and border, the ink, the accent and a control's fill.
func _look() -> Dictionary:
	var panel := get_theme_stylebox(&"panel", &"PanelContainer") as StyleBoxFlat
	var normal := get_theme_stylebox(&"normal", &"Button") as StyleBoxFlat
	var pressed := get_theme_stylebox(&"pressed", &"Button") as StyleBoxFlat
	var ink := get_theme_color(&"font_color", &"Label")
	var surface := Color(panel.bg_color, 1.0) if panel != null else CoypuLook.dark(&"surface")
	return {
		"surface": surface,
		"border": panel.border_color if panel != null else Color(ink, 0.2),
		"ink": ink,
		"muted": Color(ink, 0.68),
		"danger": CoypuLook.of(self, &"error"),
		"accent": Color(pressed.border_color, 1.0) if pressed != null else CoypuLook.light(&"accent"),
		"button": surface.lerp(ink, 0.07),
		"button_border": Color(normal.border_color, normal.border_color.a * 0.8) if normal != null else Color(ink, 0.2),
	}


## A round plate with a thin rim, and a soft shadow under it when `shadow_px` is given.
func _disc(at: Vector2, radius: float, fill: Color, border: Color, shadow_px := 0) -> void:
	if shadow_px > 0:
		var box := StyleBoxFlat.new()
		box.draw_center = false
		box.set_corner_radius_all(int(ceilf(radius)))
		box.corner_detail = 20
		box.shadow_color = Color(0.0, 0.0, 0.0, 0.3)
		box.shadow_size = shadow_px
		box.shadow_offset = Vector2(0.0, 4.0)
		draw_style_box(box, Rect2(at - Vector2.ONE * radius, Vector2.ONE * radius * 2.0))
	draw_circle(at, radius, fill, true, -1.0, true)
	draw_arc(at, radius - 0.5, 0.0, TAU, 96, border, 1.2, true)


## The hovered item's sector, lightly tinted: the whole of it is the button.
func _draw_sector(index: int, count: int, look: Dictionary) -> void:
	var entry := items()[index]
	if not RadialItems.is_enabled(entry):
		return
	var half := PI / float(count)
	var middle := RadialLayout.angle_of(index, count)
	var inner := RadialLayout.HUB_R
	var width := RadialLayout.PLATE_R - 1.0 - inner
	var tint := Color(look["danger"] if bool(entry.get("danger", false)) else look["accent"], 0.13)
	draw_arc(Vector2.ZERO, inner + width * 0.5, middle - half, middle + half, 48, tint, width, true)


func _draw_button(index: int, entry: Dictionary, focused: bool, look: Dictionary) -> void:
	var count := items().size()
	var at := RadialLayout.button_centre(index, count, Vector2.ZERO)
	var radius := RadialLayout.BUTTON_R
	var enabled := RadialItems.is_enabled(entry)
	var ink: Color = look["ink"]
	var fill: Color = look["button"]
	var border: Color = look["button_border"]
	if enabled and focused:
		fill = look["danger"] if bool(entry.get("danger", false)) else look["accent"]
		border = fill
		ink = look["surface"]
	elif enabled and bool(entry.get("danger", false)):
		ink = (look["danger"] as Color).lerp(ink, 0.25)
	elif not enabled:
		fill = Color(fill, 0.35)
		border = Color(ink, 0.45) if focused else Color(border, border.a * 0.5)
		ink = Color(ink, DISABLED_ALPHA)
	_disc(at, radius, fill, border)
	var icon: Variant = entry.get("icon")
	if icon is Callable:
		icon = (icon as Callable).call() if (icon as Callable).is_valid() else null
	if icon is Texture2D:
		_draw_thumbnail(icon, at, focused, look)
	else:
		var texture := _icon(String(icon)) if icon != null else null
		if texture != null:
			draw_texture_rect(texture, Rect2(at - Vector2.ONE * ICON_PX * 0.5, Vector2.ONE * ICON_PX), false, ink)
		else:
			_draw_letter(String(entry["text"]), at, ink)
	if RadialItems.has_children(entry):
		_draw_arrowhead(RadialLayout.angle_of(index, count), look["accent"] if focused and enabled else look["muted"])


func _icon(icon_name: String) -> Texture2D:
	if not _icons.has(icon_name):
		_icons[icon_name] = Ribbon.load_icon(icon_name) if not icon_name.is_empty() else null
	return _icons[icon_name]


## A picture cut to a disc inside the button, so the button's rim shows round it.
func _draw_thumbnail(texture: Texture2D, at: Vector2, focused: bool, look: Dictionary) -> void:
	var points := PackedVector2Array()
	var uvs := PackedVector2Array()
	for step in 40:
		var direction := Vector2.from_angle(TAU * float(step) / 40.0)
		points.append(at + direction * THUMBNAIL_PX * 0.5)
		uvs.append(Vector2(0.5, 0.5) + direction * 0.5)
	draw_colored_polygon(points, Color.WHITE, uvs, texture)
	draw_arc(at, THUMBNAIL_PX * 0.5, 0.0, TAU, 48, look["accent"] if focused else look["button_border"], 1.5, true)


## An item without an icon shows its first letter.
func _draw_letter(text: String, at: Vector2, ink: Color) -> void:
	var font := get_theme_font(&"font", &"Label")
	var letter := text.left(1).to_upper()
	var width := font.get_string_size(letter, HORIZONTAL_ALIGNMENT_LEFT, -1, 16).x
	draw_string(font, at + Vector2(-width * 0.5, 6.0), letter, HORIZONTAL_ALIGNMENT_LEFT, -1, 16, ink)


## The mark of an item that opens a ring: a small arrowhead outside its button, pointing outwards.
func _draw_arrowhead(angle: float, colour: Color) -> void:
	var outward := Vector2.from_angle(angle)
	var across := outward.orthogonal()
	var tip := outward * (RadialLayout.PLATE_R - 1.5)
	var base := tip - outward * 5.0
	draw_colored_polygon(PackedVector2Array([base + across * 5.5, tip, base - across * 5.5]), colour)
	draw_polyline(PackedVector2Array([base + across * 5.5, tip, base - across * 5.5, base + across * 5.5]), colour, 1.0, true)


func _draw_hub(look: Dictionary) -> void:
	var nested := depth() > 1
	var fill: Color = look["surface"]
	if nested and _hub_hovered:
		fill = fill.lerp(look["accent"], 0.16)
	_disc(Vector2.ZERO, RadialLayout.HUB_R - 4.0, fill, look["border"])
	var title := _paragraph(String(_levels.back()["title"]), 13, HUB_TEXT_PX, 2)
	var detail := _paragraph(_context.detail, 12, HUB_TEXT_PX, 2) if not nested and not _context.detail.is_empty() else null
	var title_h := title.get_size().y
	var total := title_h + (detail.get_size().y + 1.0 if detail != null else 0.0)
	var top := -total * 0.5
	if nested:
		var arrow := _icon("radial_back")
		top = -(total + 18.0) * 0.5
		if arrow != null:
			draw_texture_rect(arrow, Rect2(Vector2(-9.0, top - 2.0), Vector2.ONE * 18.0), false,
				look["accent"] if _hub_hovered else look["muted"])
		top += 18.0
	var left := -HUB_TEXT_PX * 0.5
	title.draw(get_canvas_item(), Vector2(left, top), look["ink"])
	if detail != null:
		detail.draw(get_canvas_item(), Vector2(left, top + title_h + 1.0), look["muted"])


func _paragraph(text: String, font_px: int, width: float, max_lines: int) -> TextParagraph:
	var out := TextParagraph.new()
	out.width = width
	out.alignment = HORIZONTAL_ALIGNMENT_CENTER
	out.max_lines_visible = max_lines
	out.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	out.break_flags = TextServer.BREAK_MANDATORY | TextServer.BREAK_WORD_BOUND | TextServer.BREAK_GRAPHEME_BOUND
	out.add_string(text, get_theme_font(&"font", &"Label"), font_px)
	return out


## The hovered item's name with its digit, and under it why it cannot be chosen.
func _draw_pill(index: int, count: int, entry: Dictionary) -> void:
	var font := get_theme_font(&"font", &"Label")
	var box := StyleBoxFlat.new()
	var themed := get_theme_stylebox(&"panel", &"TooltipPanel") as StyleBoxFlat
	box.bg_color = Color(themed.bg_color, 0.96) if themed != null else CoypuLook.dark(&"surface", 0.96)
	box.border_color = themed.border_color if themed != null else CoypuLook.dark(&"line_strong")
	box.set_border_width_all(1)
	box.set_corner_radius_all(8)
	var ink := get_theme_color(&"font_color", &"TooltipLabel")
	var text := String(entry["text"])
	var digit := str(index + 1)
	var text_size := font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, 14)
	var digit_w := font.get_string_size(digit, HORIZONTAL_ALIGNMENT_LEFT, -1, 12).x
	var inner := Vector2(text_size.x + 10.0 + digit_w, text_size.y)
	var why := String(entry.get("why", "")) if not RadialItems.is_enabled(entry) else ""
	var reason: TextParagraph = null
	if not why.is_empty():
		reason = TextParagraph.new()
		reason.width = PILL_WRAP_PX
		reason.add_string(why, font, 12)
		inner = Vector2(maxf(inner.x, minf(reason.get_size().x, PILL_WRAP_PX)), inner.y + reason.get_size().y + 2.0)
	var rect := RadialLayout.pill_rect(index, count, inner + PILL_PAD * 2.0, _centre, _bounds, _scale)
	draw_style_box(box, rect)
	var at := rect.position + PILL_PAD
	draw_string(font, at + Vector2(0.0, font.get_ascent(14)), text, HORIZONTAL_ALIGNMENT_LEFT, -1, 14, ink)
	draw_string(font, Vector2(rect.end.x - PILL_PAD.x - digit_w, at.y + font.get_ascent(14)), digit, HORIZONTAL_ALIGNMENT_LEFT, -1, 12, Color(ink, 0.55))
	if reason != null:
		reason.draw(get_canvas_item(), at + Vector2(0.0, text_size.y + 2.0), Color(ink, 0.8))
