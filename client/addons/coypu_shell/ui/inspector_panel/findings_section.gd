class_name FindingsSection
extends VBoxContainer
## The checks' findings under the properties (T-350): at most [constant MAX_SHOWN] open ones, those of the selected object first, each with
## its sign, its sentence and the link to its place, and the link to the whole list. Every sentence, value and limit is the
## backend's ([ChecksSession]).

## The whole list was asked for.
signal all_requested()

const MAX_SHOWN := 3
const SIGN_PX := 18.0
## Each severity has a sign of its own, so it is not told by its colour alone.
const SIGN_ICONS := {ChecksSession.ERROR: "finding_error", ChecksSession.WARNING: "junction_warning", ChecksSession.INFO: "help"}

var _checks: ChecksSession
var _rows := VBoxContainer.new()
var _note := StateNote.new()
var _again := Button.new()
var _all := LinkButton.new()
var _queued := false


func _init() -> void:
	name = "Findings"
	size_flags_horizontal = Control.SIZE_EXPAND_FILL
	add_theme_constant_override(&"separation", 8)
	add_child(HSeparator.new())
	var title := Label.new()
	title.name = "Title"
	title.theme_type_variation = &"PanelTitle"
	title.text = tr("Checks", "findings")
	add_child(title)
	_rows.name = "Rows"
	_rows.add_theme_constant_override(&"separation", 10)
	add_child(_rows)
	_note.name = "Note"
	_again.name = "Again"
	_again.text = tr("Run checks")
	_again.pressed.connect(func() -> void: _checks.run_and_tell())
	_note.add_action(_again)
	add_child(_note)
	_all.name = "All"
	_all.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_all.focus_mode = Control.FOCUS_ALL
	_all.pressed.connect(all_requested.emit)
	add_child(_all)


func setup(checks: ChecksSession) -> void:
	_checks = checks
	checks.changed.connect(_queue)
	checks.packs_changed.connect(_queue)
	checks.run_changed.connect(_queue)
	EventBus.selection_changed.connect(_queue)
	EventBus.alignments_changed.connect(_queue)
	_fill()


func all_link() -> LinkButton:
	return _all


func note_text() -> String:
	return _note.text if _note.visible else ""


## The sentences shown, in order.
func sentences() -> PackedStringArray:
	var out := PackedStringArray()
	for row: Node in _rows.get_children():
		out.append((row.get_node("Text/Sentence") as Label).text)
	return out


## The links to the places, in order.
func links() -> Array[LinkButton]:
	var out: Array[LinkButton] = []
	for row: Node in _rows.get_children():
		out.append(row.get_node("Text/Place") as LinkButton)
	return out


## The open issues of `list` with those that name `object_id` first; the order of each part is the list's.
static func ordered(list: Array, object_id: String) -> Array[Dictionary]:
	var own: Array[Dictionary] = []
	var others: Array[Dictionary] = []
	for item: Dictionary in list:
		if bool(item.get("accepted", false)):
			continue
		if not object_id.is_empty() and (item.get("objects", []) as Array).has(object_id):
			own.append(item)
		else:
			others.append(item)
	own.append_array(others)
	return own


## "Track 1: ", the sentence, the value and its limit; the sentence alone where it names the object itself or the object has no name here.
static func line_of(item: Dictionary, names: Dictionary) -> String:
	var sentence := ChecksSession.sentence(item)
	var value := ChecksSession.value_text(item)
	if not value.is_empty():
		sentence = TranslationServer.translate("%s: %s", "finding") % [sentence, value]
	var object_name := String(names.get(ChecksSession.issue_design(item), ""))
	if object_name.is_empty() or sentence.contains(object_name):
		return sentence
	return TranslationServer.translate("%s: %s", "finding") % [object_name, sentence]


func _queue() -> void:
	if _queued:
		return
	_queued = true
	_fill_queued.call_deferred()


func _fill_queued() -> void:
	_queued = false
	_fill()


func _fill() -> void:
	if _checks == null:
		return
	var focused := _focused_link()
	for row: Node in _rows.get_children():
		_rows.remove_child(row)
		row.free()
	var items := ordered(_checks.issues(), Session.selection().id())
	var names := ChecksSession.object_names()
	for item: Dictionary in items.slice(0, MAX_SHOWN):
		_rows.add_child(_row(item, names))
	_rows.visible = not items.is_empty()
	var old := _checks.has_result() and _checks.is_stale() and (_checks.has_active_pack() or not items.is_empty())
	for row: Node in _rows.get_children():
		(row.find_child("Sentence", true, false) as Label).theme_type_variation = &"MutedLabel" if old else &""
	var kind := StateNote.WORKING if _checks.is_running() else StateNote.OUTDATED if old else StateNote.EMPTY
	_note.say(kind, _state_text(items.size()))
	_again.visible = kind == StateNote.OUTDATED and _checks.has_active_pack()
	_all.text = tr("All issues (%s)") % Fmt.count(items.size()) if not items.is_empty() else tr("Open the list of issues")
	if focused >= 0 and focused < _rows.get_child_count():
		links()[focused].grab_focus()


func _focused_link() -> int:
	var shown := links()
	for index in shown.size():
		if shown[index].has_focus():
			return index
	return -1


func _state_text(count: int) -> String:
	if _checks.is_running():
		return tr("Checking…")
	if not _checks.has_active_pack() and count == 0:
		return tr("No rules are chosen, so nothing is checked.")
	if _checks.has_result() and _checks.is_stale():
		return tr("The model has changed since the last check.")
	if count > 0:
		return ""
	if _checks.has_result() and not _checks.issues().is_empty():
		return tr("Every issue is accepted.")
	if _checks.has_result() and not _checks.not_checked().is_empty():
		return tr("Nothing was found, but some checks could not run.")
	return IssueList.empty_sentence(_checks.has_result(), 0, false)


func _row(item: Dictionary, names: Dictionary) -> Control:
	var row := HBoxContainer.new()
	row.add_theme_constant_override(&"separation", 8)
	var severity := String(item.get("severity", ChecksSession.ERROR))
	var mark := TextureRect.new()
	mark.name = "Sign"
	mark.texture = Ribbon.load_icon(SIGN_ICONS.get(severity, "junction_warning"))
	mark.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	mark.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	mark.custom_minimum_size = Vector2(SIGN_PX, SIGN_PX)
	mark.size_flags_vertical = Control.SIZE_SHRINK_BEGIN
	mark.modulate = CoypuLook.of(self, {ChecksSession.ERROR: "error", ChecksSession.WARNING: "warning"}.get(severity, "accent"))
	mark.tooltip_text = ChecksSession.severity_title(severity)
	row.add_child(mark)
	var text := VBoxContainer.new()
	text.name = "Text"
	text.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	text.add_theme_constant_override(&"separation", 2)
	row.add_child(text)
	var sentence := Label.new()
	sentence.name = "Sentence"
	sentence.text = line_of(item, names)
	sentence.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	text.add_child(sentence)
	var link := LinkButton.new()
	link.name = "Place"
	link.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	link.focus_mode = Control.FOCUS_ALL
	link.text = Fmt.station(float(item["s_from"])) if item.get("s_from") != null else tr("Show it")
	link.tooltip_text = tr("Go to the place of this issue.")
	link.pressed.connect(func() -> void: _checks.request_go(item))
	text.add_child(link)
	return row


func _notification(what: int) -> void:
	if what == NOTIFICATION_THEME_CHANGED and _checks != null:
		_queue()
