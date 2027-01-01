class_name SideCards
extends RefCounted
## The one placer of the side cards (T-214 B, contract 10, F229): the panels another addon shows beside the shell's own, the library and
## the quantities beside the Layers panel, the review topics and the cross-section beside the Inspector. An addon adds its card once
## ([method add]) and says when it is shown ([method set_shown]); [UiShell] places every card on each layout, so no card places itself and
## no card's width is matched by hand to another's.
##
## - **Docked** (Engineering), a side's shown cards stack in its column under the column's own panel, in their order. The panel keeps the
##   smallest top share the shown cards ask for, and the cards share the rest equally. A card may ask for a wider column
##   ([method docked_width]): the column widens while it is shown, as far as the 3D view keeps [constant DOCKED_VIEW_MIN_W] and the
##   bottom panel under it its least width.
## - **Floating** (Sandbox), a side's shown cards stack in one column of cards: right of the Layers card for the left side, left of the
##   Inspector card for the right side, from the cards' top down to the timeline pill. Each card keeps its own width up to its column's;
##   when the two columns want more than the room between the shell's cards, each keeps its least width and the rest is shared in
##   proportion to what each wants beyond it. The heights are shared the same way down the column.
##
## Either way no two cards overlap, and none overlaps the shell's own panels unless the window is too small for the cards' least sizes.
## A card's owner may adjust it after it is placed (a card folded to its header) through the `placed` callback of [method add].

## A card was shown or hidden, or asked to be placed again: the shell lays out.
signal changed()

## The column a card stacks in: beside the Layers panel, or beside the Inspector. (Not `Side`, which is Godot's own enum.)
enum Column { LEFT, RIGHT }

const GAP_PX := 8.0
## Docked, a card that widens its column leaves the 3D view at least this wide.
const DOCKED_VIEW_MIN_W := 560.0
const DEFAULT_KEEP := 0.4
const DEFAULT_SIZE := Vector2(360.0, 480.0)
const DEFAULT_MIN := Vector2(240.0, 160.0)

var _cards: Array[Dictionary] = []


## Adds the card `dock` under `id` on `side`, hidden. `spec` may give: `order` (int, the place in its column, top first), `keep` (the share
## of a docked column its own panel keeps while this card is shown), `size` (the floating card's wanted size), `min_size` (its least
## width and height), `docked_width` (the docked column's wanted width while it is shown; 0 for the column's own) and `placed` (a Callable
## `(rect: Rect2, floating: bool, shown: bool)` called after each layout). Adding an `id` again replaces it.
func add(id: StringName, dock: DockPanel, side: Column, spec := {}) -> void:
	remove(id)
	_cards.append({
		"id": id, "dock": dock, "side": side, "order": int(spec.get("order", 0)), "keep": float(spec.get("keep", DEFAULT_KEEP)),
		"size": spec.get("size", DEFAULT_SIZE), "min_size": spec.get("min_size", DEFAULT_MIN),
		"docked_width": float(spec.get("docked_width", 0.0)), "placed": spec.get("placed", Callable()), "shown": false,
	})


func remove(id: StringName) -> void:
	for index in _cards.size():
		if _cards[index]["id"] == id:
			_cards.remove_at(index)
			return


func has(id: StringName) -> bool:
	return not _card(id).is_empty()


## Shows or hides the card `id`, and lays out again; an unknown id does nothing.
func set_shown(id: StringName, shown: bool) -> void:
	var card := _card(id)
	if card.is_empty():
		return
	card["shown"] = shown
	changed.emit()


func is_shown(id: StringName) -> bool:
	return bool(_card(id).get("shown", false))


## Lays out again, as after a card's owner changed what it wants (a card folded or opened).
func request_layout() -> void:
	changed.emit()


## The shown cards of `side`, in their order.
func shown(side: Column) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for card: Dictionary in _cards:
		if card["side"] == side and bool(card["shown"]) and is_instance_valid(card["dock"]):
			out.append(card)
	out.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return int(a["order"]) < int(b["order"]))
	return out


## The docked width of `side`'s column: `base`, or wider while a shown card asks for more, but never above `limit`.
func docked_width(side: Column, base: float, limit: float) -> float:
	var wanted := base
	for card: Dictionary in shown(side):
		wanted = maxf(wanted, float(card["docked_width"]))
	return maxf(base, minf(wanted, limit))


## Docked: the cards of `side` go into `slot` under `main`, the column's own panel, by anchors.
func place_docked(side: Column, slot: Control, main: Control, opacity: float, radius_px: int) -> void:
	var cards := shown(side)
	main.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	var keep := 1.0
	for card: Dictionary in cards:
		keep = minf(keep, float(card["keep"]))
	if not cards.is_empty():
		main.anchor_bottom = keep
		main.offset_bottom = 0.0
	for index in cards.size():
		var dock := cards[index]["dock"] as DockPanel
		_adopt(dock, slot, false, opacity, radius_px)
		dock.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
		dock.anchor_top = keep + (1.0 - keep) * float(index) / float(cards.size())
		dock.anchor_bottom = keep + (1.0 - keep) * float(index + 1) / float(cards.size())
		dock.offset_top = 0.0
		dock.offset_bottom = 0.0
	_hide_others(side, false, opacity, radius_px)
	for card: Dictionary in cards:
		_notify(card, (card["dock"] as DockPanel).get_rect(), false)


## Floating: the cards of both sides go into `layer`, the left column from `left_x` rightwards and the right column leftwards to `right_x`,
## from `top` down to `bottom` (the top of the timeline pill, less the gap). The left column starts `left_drop`
## lower.
func place_floating(layer: Control, left_x: float, right_x: float, top: float, bottom: float, opacity: float, radius_px: int,
		left_drop := 0.0) -> void:
	var left := shown(Column.LEFT)
	var right := shown(Column.RIGHT)
	var widths := column_widths(_wanted_width(left), _least_width(left), _wanted_width(right), _least_width(right), right_x - left_x, GAP_PX)
	for side: Column in [Column.LEFT, Column.RIGHT]:
		var cards := left if side == Column.LEFT else right
		var column_w := widths.x if side == Column.LEFT else widths.y
		var wanted: Array[float] = []
		var least: Array[float] = []
		for card: Dictionary in cards:
			wanted.append((card["size"] as Vector2).y)
			least.append((card["min_size"] as Vector2).y)
		var y := top + (left_drop if side == Column.LEFT else 0.0)
		var heights := stack_heights(wanted, least, bottom - y, GAP_PX)
		for index in cards.size():
			var card := cards[index]
			var dock := card["dock"] as DockPanel
			var w := minf((card["size"] as Vector2).x, column_w)
			var x := left_x if side == Column.LEFT else right_x - w
			_adopt(dock, layer, true, opacity, radius_px)
			dock.set_anchors_preset(Control.PRESET_TOP_LEFT)
			dock.position = Vector2(x, y)
			dock.size = Vector2(w, heights[index])
			y += heights[index] + GAP_PX
		_hide_others(side, true, opacity, radius_px)
		for card: Dictionary in cards:
			_notify(card, (card["dock"] as DockPanel).get_rect(), true)


## The widths of the two floating columns in `room`: each as wanted when both fit with `gap` between them; else each keeps its least
## width and the rest of the room is shared in proportion to what each wants beyond it; below the least widths, in proportion to them. An
## empty column (wanted 0) takes nothing, and a lone column is as wide as it wants, up to the room.
static func column_widths(wanted_left: float, least_left: float, wanted_right: float, least_right: float, room: float, gap: float) -> Vector2:
	if wanted_left <= 0.0 or wanted_right <= 0.0:
		return Vector2(minf(wanted_left, maxf(room, 0.0)), minf(wanted_right, maxf(room, 0.0)))
	var free := maxf(room - gap, 0.0)
	if wanted_left + wanted_right <= free:
		return Vector2(wanted_left, wanted_right)
	var low_left := minf(least_left, wanted_left)
	var low_right := minf(least_right, wanted_right)
	if low_left + low_right >= free:
		var share := low_left / (low_left + low_right) if low_left + low_right > 0.0 else 0.5
		return Vector2(free * share, free * (1.0 - share))
	var spare := free - low_left - low_right
	var beyond_left := wanted_left - low_left
	var beyond_right := wanted_right - low_right
	var share := beyond_left / (beyond_left + beyond_right) if beyond_left + beyond_right > 0.0 else 0.5
	return Vector2(low_left + spare * share, low_right + spare * (1.0 - share))


## The heights of a column's cards in `room`, `gap` apart: each as wanted when all fit; else each keeps its least height and the rest is
## shared in proportion to what each wants beyond it; below the least heights, in proportion to them. A lone card keeps its least height
## even when the room is shorter.
static func stack_heights(wanted: Array[float], least: Array[float], room: float, gap: float) -> Array[float]:
	var out: Array[float] = []
	if wanted.is_empty():
		return out
	var lows: Array[float] = []
	var want_all := 0.0
	var low_all := 0.0
	var tallest_low := 0.0
	for index in wanted.size():
		var low := minf(least[index], wanted[index])
		lows.append(low)
		want_all = want_all + wanted[index]
		low_all = low_all + low
		tallest_low = maxf(tallest_low, low)
	var free := maxf(room, tallest_low) - gap * float(wanted.size() - 1)
	if want_all <= free:
		return wanted.duplicate()
	if low_all >= free:
		for low: float in lows:
			out.append(maxf(free, 0.0) * low / low_all if low_all > 0.0 else 0.0)
		return out
	var beyond_all := want_all - low_all
	for index in wanted.size():
		var beyond := wanted[index] - lows[index]
		out.append(lows[index] + (free - low_all) * (beyond / beyond_all if beyond_all > 0.0 else 1.0 / float(wanted.size())))
	return out


func _wanted_width(cards: Array[Dictionary]) -> float:
	var wanted := 0.0
	for card: Dictionary in cards:
		wanted = maxf(wanted, (card["size"] as Vector2).x)
	return wanted


func _least_width(cards: Array[Dictionary]) -> float:
	var least := 0.0
	for card: Dictionary in cards:
		least = maxf(least, (card["min_size"] as Vector2).x)
	return least


## Moves `dock` under `target` when it is elsewhere, styles it and shows it.
func _adopt(dock: DockPanel, target: Control, floating: bool, opacity: float, radius_px: int) -> void:
	if dock.get_parent() != target:
		if dock.get_parent() != null:
			dock.reparent(target, false)
		else:
			target.add_child(dock)
	dock.apply_style(floating, opacity, radius_px)
	dock.visible = true


## The hidden cards of `side` follow the style and stay hidden where they are: a card parked outside the shell stays parked.
func _hide_others(side: Column, floating: bool, opacity: float, radius_px: int) -> void:
	for card: Dictionary in _cards:
		if card["side"] != side or bool(card["shown"]) or not is_instance_valid(card["dock"]):
			continue
		var dock := card["dock"] as DockPanel
		dock.apply_style(floating, opacity, radius_px)
		dock.visible = false
		_notify(card, Rect2(), floating)


func _notify(card: Dictionary, rect: Rect2, floating: bool) -> void:
	var placed := card["placed"] as Callable
	if placed.is_valid():
		placed.call(rect, floating, bool(card["shown"]))


func _card(id: StringName) -> Dictionary:
	for card: Dictionary in _cards:
		if card["id"] == id:
			return card
	return {}
