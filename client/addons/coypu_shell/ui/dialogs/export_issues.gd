class_name ExportIssues
extends Tree
## The issues of an export (T-291, F315): what it left out or changed, one row an issue, with its sentence, how many entities it holds
## for and the entity. An issue of several entities has a row for each under it. Choosing a row, by click or by key, selects its entity:
## an entity of the design through [Session]'s selection, any other through [signal entity_chosen] (a sheet).
##
## An issue is a dictionary `{"key", "args", "message", "count", "objects": [{"kind", "id", "name"}]}`, as `ifc.export` and `gltf.export`
## give them; [method of_drawings] and [method of_model_dxf] make them of the other exports' replies.

## A row's entity was chosen. The design's own kinds are selected already.
signal entity_chosen(kind: String, id: String)

const COLUMN_MESSAGE := 0
const COLUMN_COUNT := 1
const COLUMN_ENTITY := 2
const COUNT_W_PX := 64
const ENTITY_W_PX := 190
const HEIGHT_PX := 130.0
## An issue of more entities than this starts folded.
const OPEN_ROWS := 5
const KIND_SHEET := "sheet"

var _issues: Array[Dictionary] = []


func _init() -> void:
	name = "Issues"
	columns = 3
	hide_root = true
	select_mode = Tree.SELECT_ROW
	column_titles_visible = true
	custom_minimum_size = Vector2(0, HEIGHT_PX)
	size_flags_vertical = Control.SIZE_EXPAND_FILL
	set_column_title(COLUMN_MESSAGE, tr("Left out or changed"))
	set_column_title(COLUMN_COUNT, tr("Count"))
	set_column_title(COLUMN_ENTITY, tr("Object"))
	for column: int in [COLUMN_MESSAGE, COLUMN_ENTITY]:
		set_column_title_alignment(column, HORIZONTAL_ALIGNMENT_LEFT)
		set_column_clip_content(column, true)
	set_column_expand(COLUMN_COUNT, false)
	set_column_expand(COLUMN_ENTITY, false)
	set_column_custom_minimum_width(COLUMN_COUNT, COUNT_W_PX)
	set_column_custom_minimum_width(COLUMN_ENTITY, ENTITY_W_PX)
	item_selected.connect(_on_item_selected)
	visible = false


# --- static helpers (pure; unit-tested) ------------------------------------------------------------------

## The kind of the client's selection an entity kind of the backend is, or "" for one that is not selected in the view.
static func selection_kind(kind: String) -> StringName:
	match kind:
		"alignment_design":
			return SelectionState.KIND_ALIGNMENT
		"object":
			return SelectionState.KIND_OBJECT
		"junction":
			return SelectionState.KIND_JUNCTION
		"structure":
			return SelectionState.KIND_STRUCTURE
		"cable", "cable_route":
			return SelectionState.KIND_CABLE
		"drainage_node", "drainage_link":
			return SelectionState.KIND_DRAINAGE
		"place_label":
			return SelectionState.KIND_LABEL
	return SelectionState.KIND_NONE


## What an entity is called in the list: its name, else what it is.
static func entity_title(entity: Dictionary) -> String:
	var entity_name := String(entity.get("name", "")).strip_edges()
	if not entity_name.is_empty():
		return entity_name
	match String(entity.get("kind", "")):
		"alignment_design":
			return TranslationServer.translate("Unnamed alignment")
		"object":
			return TranslationServer.translate("Unnamed object")
		"junction":
			return TranslationServer.translate("Unnamed junction")
		"structure":
			return TranslationServer.translate("Unnamed structure")
		"cable", "cable_route":
			return TranslationServer.translate("Unnamed cable")
		"drainage_node", "drainage_link":
			return TranslationServer.translate("Unnamed drainage")
	return TranslationServer.translate("Unnamed")


## The sentence of an issue: the translation of its key with its arguments, else the backend's English.
static func sentence_of(issue: Dictionary) -> String:
	var args: Variant = issue.get("args")
	return Messages.text(String(issue.get("key", "")), args if args is Dictionary else {}, String(issue.get("message", "")))


## The issues of `drawing.export` replies: one row a sentence, with the sheets it holds for. `sheet_names` maps a sheet's id to its name.
## A sheet written in several formats counts once.
static func of_drawings(found: Array, sheet_names: Dictionary) -> Array[Dictionary]:
	var by_sentence := {}
	for raw: Variant in found:
		if not raw is Dictionary:
			continue
		var issue: Dictionary = raw
		var sentence := sentence_of(issue)
		if not by_sentence.has(sentence):
			by_sentence[sentence] = issue.merged({"count": 0, "objects": []}, true)
		var row: Dictionary = by_sentence[sentence]
		var sheet_id := String(issue.get("sheet_id", ""))
		var objects: Array = row["objects"]
		if objects.any(func(entity: Dictionary) -> bool: return String(entity["id"]) == sheet_id):
			continue
		row["count"] = int(row["count"]) + 1
		objects.append({"kind": KIND_SHEET, "id": sheet_id, "name": String(sheet_names.get(sheet_id, ""))})
	var rows: Array[Dictionary] = []
	rows.assign(by_sentence.values())
	return rows


## The issues of an `export.model_dxf` reply: its `left_out`, those with one sentence as one row.
static func of_model_dxf(result: Dictionary) -> Array[Dictionary]:
	var by_sentence := {}
	for raw: Variant in result.get("left_out", []):
		if not raw is Dictionary:
			continue
		var left: Dictionary = raw
		var sentence := sentence_of(left)
		if not by_sentence.has(sentence):
			by_sentence[sentence] = left.merged({"count": 0, "objects": []}, true)
		var row: Dictionary = by_sentence[sentence]
		row["count"] = int(row["count"]) + int(left.get("count", 1))
		var objects: Array = left.get("objects", [])
		var left_name := String(left.get("name", ""))
		if objects.is_empty() and not left_name.is_empty():
			objects = [{"kind": "", "id": "", "name": left_name}]
		(row["objects"] as Array).append_array(objects)
	var rows: Array[Dictionary] = []
	rows.assign(by_sentence.values())
	return rows


# --- the list ---------------------------------------------------------------------------------------------

## The issues shown.
func issues() -> Array[Dictionary]:
	return _issues


## Shows `found`; without any the list is hidden.
func show_issues(found: Array) -> void:
	_issues.clear()
	clear()
	for raw: Variant in found:
		if raw is Dictionary:
			_issues.append(raw)
	visible = not _issues.is_empty()
	if _issues.is_empty():
		return
	var root := create_item()
	for issue in _issues:
		_add_issue(root, issue)


func _add_issue(root: TreeItem, issue: Dictionary) -> void:
	var objects: Array = issue.get("objects", [])
	var count := int(issue.get("count", 1))
	var row := create_item(root)
	row.set_text(COLUMN_MESSAGE, sentence_of(issue))
	row.set_autowrap_mode(COLUMN_MESSAGE, TextServer.AUTOWRAP_WORD_SMART)
	row.set_tooltip_text(COLUMN_MESSAGE, sentence_of(issue))
	row.set_text(COLUMN_COUNT, Fmt.count(count, true))
	row.set_text_alignment(COLUMN_COUNT, HORIZONTAL_ALIGNMENT_RIGHT)
	if objects.size() == 1 and count <= 1:
		_set_entity(row, objects[0])
		return
	for entity: Variant in objects:
		if entity is Dictionary:
			_set_entity(create_item(row), entity)
	if count > objects.size() and not objects.is_empty():
		var more := create_item(row)
		var rest := count - objects.size()
		more.set_text(COLUMN_ENTITY, tr_n("and %s more", "and %s more", rest) % Fmt.count(rest, true))
		for column in columns:
			more.set_selectable(column, false)
	row.collapsed = objects.size() > OPEN_ROWS


func _set_entity(row: TreeItem, entity: Dictionary) -> void:
	var title := entity_title(entity)
	row.set_text(COLUMN_ENTITY, title)
	row.set_tooltip_text(COLUMN_ENTITY, tr("Select %s") % title)
	row.set_text_overrun_behavior(COLUMN_ENTITY, TextServer.OVERRUN_TRIM_ELLIPSIS)
	row.set_metadata(COLUMN_MESSAGE, entity)


func _on_item_selected() -> void:
	var row := get_selected()
	var entity: Variant = row.get_metadata(COLUMN_MESSAGE) if row != null else null
	if not entity is Dictionary:
		return
	var id := String((entity as Dictionary).get("id", ""))
	if id.is_empty():
		return
	var kind := String((entity as Dictionary).get("kind", ""))
	var selected := selection_kind(kind)
	if selected != SelectionState.KIND_NONE:
		Session.selection().select(selected, id)
	entity_chosen.emit(kind, id)
