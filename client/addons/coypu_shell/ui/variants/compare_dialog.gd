class_name CompareDialog
extends AcceptDialog
## The Compare dialog (T-182, D17): how two variants' design objects compare, as `variant.compare` gives it, matched by lineage. The
## counts are at the top (added, removed, changed, the same), then one row per object: its name, its kind, the change and the fields
## that differ. A filter shows one kind of change. Enter or a double-click on a row activates the variant that holds the object (the
## second one, or the first for a removed object), selects the object and asks the shell to fly to it. The comparison is the
## backend's; the dialog counts nothing it was not given (ADR 0001). Escape closes it, and the focus returns where it came from.

## Emitted after a row was activated and its object selected: the shell flies to it, and to the framed span if [method framed_span] has one.
signal fly_to_requested(object_id: String)

const STATE_ADDED := "only_b"
const STATE_REMOVED := "only_a"
const STATE_CHANGED := "changed"
const STATE_SAME := "same"
## The filter's entries, in order: every row, then one state each.
const FILTERS := ["", STATE_ADDED, STATE_REMOVED, STATE_CHANGED, STATE_SAME]
const COLUMN_OBJECT := 0
const COLUMN_KIND := 1
const COLUMN_CHANGE := 2
const COLUMN_FIELDS := 3
const SIZE := Vector2i(780, 480)

var _heading: Label
var _counts: Label
var _filter: OptionButton
var _tree: Tree
var _problem: Label
var _a := ""
var _b := ""
var _rows: Array[Dictionary] = []
var _tally := {}
var _loading := false
var _activating := false
var _return_focus: Control
var _framed: Dictionary = {}


func _init() -> void:
	name = "CompareDialog"
	title = tr("Compare variants")
	visible = false
	exclusive = false
	dialog_hide_on_ok = true
	dialog_close_on_escape = true
	ok_button_text = tr("Close")
	wrap_controls = false


func _ready() -> void:
	var margin := MarginContainer.new()
	margin.name = "Margin"
	for side: StringName in [&"margin_left", &"margin_right", &"margin_top", &"margin_bottom"]:
		margin.add_theme_constant_override(side, 12)
	margin.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	add_child(margin)
	var column := VBoxContainer.new()
	column.name = "Column"
	column.add_theme_constant_override(&"separation", 8)
	margin.add_child(column)
	_heading = Label.new()
	_heading.name = "Heading"
	_heading.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_heading.clip_text = true
	column.add_child(_heading)
	var top := HBoxContainer.new()
	top.name = "Top"
	column.add_child(top)
	_counts = Label.new()
	_counts.name = "Counts"
	_counts.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_counts.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_counts.clip_text = true
	top.add_child(_counts)
	var shown := Label.new()
	shown.text = tr("Show")
	top.add_child(shown)
	_filter = OptionButton.new()
	_filter.name = "Filter"
	_filter.focus_mode = Control.FOCUS_ALL
	for state: String in FILTERS:
		_filter.add_item(filter_text(state))
	_filter.item_selected.connect(func(_index: int) -> void: _draw_rows())
	top.add_child(_filter)
	_tree = Tree.new()
	_tree.name = "Rows"
	_tree.columns = 4
	_tree.hide_root = true
	_tree.select_mode = Tree.SELECT_ROW
	_tree.column_titles_visible = true
	_tree.focus_mode = Control.FOCUS_ALL
	_tree.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_tree.custom_minimum_size = Vector2(0, 180)
	_tree.set_column_title(COLUMN_OBJECT, tr("Object"))
	_tree.set_column_title(COLUMN_KIND, tr("Kind"))
	_tree.set_column_title(COLUMN_CHANGE, tr("Change"))
	_tree.set_column_title(COLUMN_FIELDS, tr("Changed fields"))
	_tree.set_column_expand(COLUMN_OBJECT, true)
	_tree.set_column_expand(COLUMN_FIELDS, true)
	for fixed: Array in [[COLUMN_KIND, 140], [COLUMN_CHANGE, 100]]:
		_tree.set_column_expand(int(fixed[0]), false)
		_tree.set_column_custom_minimum_width(int(fixed[0]), int(fixed[1]))
	_tree.item_activated.connect(_on_item_activated)
	column.add_child(_tree)
	_problem = Label.new()
	_problem.name = "Problem"
	_problem.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_problem.add_theme_color_override(&"font_color", Color(0.7059, 0.1373, 0.0941))
	_problem.visible = false
	column.add_child(_problem)
	visibility_changed.connect(_on_visibility_changed)


## Coroutine. Opens the dialog for variants `a` and `b` and asks the backend for their comparison.
func open(a: String, b: String) -> void:
	if not visible:
		_return_focus = get_parent().get_viewport().gui_get_focus_owner() if get_parent() != null else null
	_a = a
	_b = b
	_rows.clear()
	_tally = counts({})
	_problem.visible = false
	_framed = {}
	_filter.select(0)
	_heading.text = tr("“%s” compared with “%s”") % [_name_of(a), _name_of(b)]
	_draw_rows()
	popup_centered_clamped(SIZE, 0.95)
	_tree.grab_focus()
	_loading = true
	var envelope := await Session.design_request("variant.compare", {"a": a, "b": b})
	_loading = false
	if _a != a or _b != b:
		return
	if envelope.type != "res":
		_problem.text = String(envelope.error.get("message", ""))
		_problem.visible = true
		return
	_rows = joined_rows(envelope.result)
	_tally = counts(envelope.result)
	_draw_rows()
	_select_first()


func tree() -> Tree:
	return _tree


## The span of the row last activated (T-206): `{"alignment_id", "after_start", "after_end"}` in the second variant's stations, or
## empty when the row has none. The shell frames this span when it flies to the object.
func framed_span() -> Dictionary:
	return _framed


func filter() -> OptionButton:
	return _filter


func counts_label() -> Label:
	return _counts


func is_loading() -> bool:
	return _loading


func is_activating() -> bool:
	return _activating


## The rows shown, top to bottom: `{"lineage", "object", "kind", "change", "fields"}`.
func shown_rows() -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	var root := _tree.get_root()
	if root == null:
		return found
	for item: TreeItem in root.get_children():
		found.append({
			"lineage": String((item.get_metadata(COLUMN_OBJECT) as Dictionary).get("lineage", "")),
			"object": item.get_text(COLUMN_OBJECT), "kind": item.get_text(COLUMN_KIND),
			"change": item.get_text(COLUMN_CHANGE), "fields": item.get_text(COLUMN_FIELDS),
		})
	return found


## The span a changed row shows (T-206): its stations in the second variant, as "km … – km …".
static func span_text(span: Dictionary) -> String:
	return TranslationServer.translate("%s – %s") % [Fmt.station(float(span.get("after_start", 0.0))), Fmt.station(float(span.get("after_end", 0.0)))]


## The rows of a `variant.compare` result, each with the ids and the name its parallel `objects` entry gives (matched by lineage).
static func joined_rows(result: Dictionary) -> Array[Dictionary]:
	var where := {}
	for found: Variant in result.get("objects", []):
		if found is Dictionary:
			where[String(found.get("lineage", ""))] = found
	var joined: Array[Dictionary] = []
	for row: Variant in result.get("rows", []):
		if not (row is Dictionary):
			continue
		var merged: Dictionary = (row as Dictionary).duplicate()
		var found: Dictionary = where.get(String(merged.get("lineage", "")), {})
		merged["a_id"] = found.get("a_id")
		merged["b_id"] = found.get("b_id")
		merged["name"] = String(found.get("name", ""))
		merged["span"] = found.get("span")
		joined.append(merged)
	return joined


## The counts of a `variant.compare` result, as the backend counted them (ADR 0001: the client counts nothing it was not given).
static func counts(result: Dictionary) -> Dictionary:
	return {
		STATE_ADDED: int(result.get("added", 0)), STATE_REMOVED: int(result.get("removed", 0)),
		STATE_CHANGED: int(result.get("changed", 0)), STATE_SAME: int(result.get("same", 0)),
	}


## The variant and the object a row stands for: the second variant's copy, or the first's for an object only it holds.
static func target_of(row: Dictionary, a: String, b: String) -> Dictionary:
	var b_id: Variant = row.get("b_id")
	if b_id is String and not String(b_id).is_empty():
		return {"variant": b, "object": String(b_id)}
	return {"variant": a, "object": String(row.get("a_id", ""))}


static func filter_text(state: String) -> String:
	match state:
		STATE_ADDED:
			return TranslationServer.translate("Added")
		STATE_REMOVED:
			return TranslationServer.translate("Removed")
		STATE_CHANGED:
			return TranslationServer.translate("Changed")
		STATE_SAME:
			return TranslationServer.translate("The same")
	return TranslationServer.translate("All")


static func kind_text(kind: String) -> String:
	if kind == "alignment_design":
		return TranslationServer.translate("Alignment design")
	return kind


## The name a field of `variant.compare` shows.
static func field_text(field: String) -> String:
	match field:
		"data":
			return TranslationServer.translate("geometry")
		"status":
			return TranslationServer.translate("status")
		"stage_id":
			return TranslationServer.translate("stage")
		"props":
			return TranslationServer.translate("properties")
		"layer":
			return TranslationServer.translate("layer")
		"provenance":
			return TranslationServer.translate("origin")
		"parent":
			return TranslationServer.translate("parent")
		"wbs_id":
			return TranslationServer.translate("work breakdown")
	return field


func _draw_rows() -> void:
	var added := int(_tally.get(STATE_ADDED, 0))
	var removed := int(_tally.get(STATE_REMOVED, 0))
	var changed := int(_tally.get(STATE_CHANGED, 0))
	var same := int(_tally.get(STATE_SAME, 0))
	_counts.text = tr("Added %s · Removed %s · Changed %s · The same %s") % [
		Fmt.count(added), Fmt.count(removed), Fmt.count(changed), Fmt.count(same)]
	_tree.clear()
	var root := _tree.create_item()
	var wanted := String(FILTERS[maxi(_filter.selected, 0)])
	for row: Dictionary in _rows:
		var state := String(row.get("state", ""))
		if not wanted.is_empty() and state != wanted:
			continue
		var item := _tree.create_item(root)
		item.set_metadata(COLUMN_OBJECT, row)
		var object_name := String(row.get("name", ""))
		item.set_text(COLUMN_OBJECT, object_name if not object_name.is_empty() else String(row.get("lineage", "")).substr(0, 8))
		item.set_text(COLUMN_KIND, kind_text(String(row.get("kind", ""))))
		item.set_text(COLUMN_CHANGE, filter_text(state))
		var names := PackedStringArray()
		for field: Variant in row.get("fields", []):
			names.append(field_text(String(field)))
		var fields_text := ", ".join(names)
		if row.get("span") is Dictionary and not (row["span"] as Dictionary).is_empty():
			fields_text = tr("%s; %s") % [fields_text, span_text(row["span"] as Dictionary)]
		item.set_text(COLUMN_FIELDS, fields_text)
		item.set_tooltip_text(COLUMN_OBJECT, tr("Enter goes to this object in its variant."))


func _select_first() -> void:
	var root := _tree.get_root()
	if root != null and root.get_child_count() > 0:
		root.get_child(0).select(COLUMN_OBJECT)


func _on_item_activated() -> void:
	var item := _tree.get_selected()
	if item == null or _activating:
		return
	activate_row(item.get_metadata(COLUMN_OBJECT) as Dictionary)


## Coroutine. Activates the variant that holds the row's object, then selects the object and asks for the fly-to. A refused
## activation selects nothing.
func activate_row(row: Dictionary) -> void:
	var target := target_of(row, _a, _b)
	if String(target["object"]).is_empty():
		return
	_activating = true
	var envelope := await Session.activate_variant(String(target["variant"]))
	_activating = false
	if envelope.type != "res":
		_problem.text = String(envelope.error.get("message", ""))
		_problem.visible = true
		return
	Session.selection().select(SelectionState.KIND_ALIGNMENT, String(target["object"]))
	_framed = {}
	if row.get("span") is Dictionary and not (row["span"] as Dictionary).is_empty():
		var span := row["span"] as Dictionary
		_framed = {"alignment_id": String(span.get("alignment_id", "")), "after_start": float(span.get("after_start", 0.0)),
			"after_end": float(span.get("after_end", 0.0))}
	fly_to_requested.emit(String(target["object"]))


func _name_of(variant_id: String) -> String:
	return String(Session.variant_by_id(variant_id).get("name", variant_id))


func _on_visibility_changed() -> void:
	if not visible:
		if is_instance_valid(_return_focus) and _return_focus.is_visible_in_tree():
			_return_focus.grab_focus.call_deferred()
		_return_focus = null
