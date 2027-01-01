class_name InspectorPanel
extends VBoxContainer
## The Inspector (T-143): the facts of the selected object (the project when nothing is selected), a few edits the backend keeps
## (the names, the alignment's idealised flag, a source's attribution, licence and surface-model flag), and the Details of a source
## or an alignment on demand. It is built in code, as [LayersPanel] is. It keeps no project state: it reads [Session] and
## [SelectionState], and every edit goes through [method Session.update_alignment] or [method Session.update_source]. The rebuild
## runs at the end of the frame, once however many triggers arrive, so it never runs inside the signal of the control it draws. A
## text field that has the focus keeps its rebuild waiting until the focus leaves, and a field of an addon's section until Enter.

## The header's text changed (T-350).
signal title_changed(text: String)
## Emitted when the "Remove from project…" button is pressed. The shell asks for the confirmation.
signal remove_requested(source_id: String)
## "References…" on a source's card (T-312): the References window opens at the source.
signal reference_requested(source_id: String)
## Emitted when an edit ends with Enter or Escape (T-162): the focus goes to the view, as the shell's Escape does, and the commit of an
## Enter is already sent. A field refused by its check keeps the focus, as it did.
signal view_requested()
## Emitted when "Override height…" is pressed on a building's card (T-156 B1): the shell opens the height dialog for the object `info`.
signal height_requested(info: Dictionary)
## The rows of the subject were built again (T-174): `kind` and `id` name the subject that is shown.
signal rebuilt(kind: StringName, id: String)
## Emitted when "Stages…" is pressed in a design object's sections (T-182): the shell opens the Stages dialog.
signal stages_requested()

const SUBJECT_PROJECT := &"project"
const SUBJECT_ALIGNMENT := &"alignment"
const SUBJECT_SOURCE := &"source"
const SUBJECT_CONTEXT := &"context"
## A placed object (T-193): the panel draws only its heading, and the Library addon appends its section after [signal rebuilt].
const SUBJECT_OBJECT := &"object"
## A placed junction (T-188): the panel draws only its heading, and the Junctions addon appends its section after [signal rebuilt].
const SUBJECT_JUNCTION := &"junction"
## A place on a corridor's surface and a placed structure (T-260): the panel draws only the heading, and the Cross-section and the
## Structures addons append their sections after [signal rebuilt].
const SUBJECT_CORRIDOR := &"corridor"
const SUBJECT_STRUCTURE := &"structure"
## A place label (T-275): the panel draws only its heading, and the Labels addon appends its section after [signal rebuilt].
const SUBJECT_LABEL := &"label"


## A cable route or a cable (T-282): the Cables addon appends its section.
const SUBJECT_CABLE := &"cable"
## A node or a link of the drainage (T-330): the Drainage addon appends its section.
const SUBJECT_DRAINAGE := &"drainage"
static func context_headings() -> Dictionary:
	return {
		"buildings": TranslationServer.translate("Building"),
		"vegetation": TranslationServer.translate("Vegetation"),
		"water": TranslationServer.translate("Water"),
		"models": TranslationServer.translate("Model product"),
	}
static func context_kind_names() -> Dictionary:
	return {
		"buildings": TranslationServer.translate("Buildings"),
		"vegetation": TranslationServer.translate("Vegetation"),
		"water": TranslationServer.translate("Water"),
		"models": TranslationServer.translate("Models"),
		"pointcloud": TranslationServer.translate("Point cloud"),
		"reality_mesh": TranslationServer.translate("Photogrammetric mesh"),
	}

const NO_VALUE := "—"
const NAME_MAX := 120
const ATTRIBUTION_MAX := 500
const LICENCE_MAX := 120
## What a computed height's rule adds after "computed 12.0 m" in the card's sentence (T-156 B1), worded as the rules are elsewhere on the card.
static func computed_suffixes() -> Dictionary:
	return {
		"attribute": TranslationServer.translate(" from the source's height attribute"),
		"surface": TranslationServer.translate(" measured from the surface model"),
		"floors": TranslationServer.translate(" from the number of floors"),
		"default": TranslationServer.translate(", a default"),
	}
const ROW_GAP_FALLBACK_PX := 8
const CAPTION_GAP_PX := 2
static func mode_names() -> Dictionary:
	return {
		"heavy_rail": TranslationServer.translate("Heavy rail"),
		"light_rail_tram": TranslationServer.translate("Tram"),
		"trolleybus": TranslationServer.translate("Trolleybus"),
		"road_service": TranslationServer.translate("Service road"),
	}
## The code points that do not make a visible character: Python's str.isspace() and the format characters (Cf) of Unicode 15.1, as
## inclusive ranges. The backend's rule for a name (T-157) is the same: one character outside these ranges.
const _BLANK_OR_FORMAT_RANGES := [
	[0x9, 0xD], [0x1C, 0x20], [0x85, 0x85], [0xA0, 0xA0], [0x1680, 0x1680], [0x2000, 0x200A], [0x2028, 0x2029], [0x202F, 0x202F],
	[0x205F, 0x205F], [0x3000, 0x3000], [0xAD, 0xAD], [0x600, 0x605], [0x61C, 0x61C], [0x6DD, 0x6DD], [0x70F, 0x70F],
	[0x890, 0x891], [0x8E2, 0x8E2], [0x180E, 0x180E], [0x200B, 0x200F], [0x202A, 0x202E], [0x2060, 0x2064], [0x2066, 0x206F],
	[0xFEFF, 0xFEFF], [0xFFF9, 0xFFFB], [0x110BD, 0x110BD], [0x110CD, 0x110CD], [0x13430, 0x1343F], [0x1BCA0, 0x1BCA3],
	[0x1D173, 0x1D17A], [0xE0001, 0xE0001], [0xE0020, 0xE007F],
]
static func kind_names() -> Dictionary:
	return {
		"terrain": TranslationServer.translate("Terrain"),
		"imagery": TranslationServer.translate("Imagery"),
	}
static func headings() -> Dictionary:
	return {
		"terrain": TranslationServer.translate("Terrain source"),
		"imagery": TranslationServer.translate("Imagery source"),
	}
## The colours when the theme has no `InspectorPanel` token, so the panel reads the same without a theme.
static var FALLBACK_COLOURS := {&"caption": CoypuLook.light(&"ink"), &"error": CoypuLook.light(&"error"), &"danger": CoypuLook.light(&"error")}

var _heading: Label
var _content: VBoxContainer
var _details_button: Button
var _remove_button: Button
## The subject the panel shows now; the rebuild sets it.
var _subject_kind: StringName = SUBJECT_PROJECT
var _subject_id := ""
## key -> the value control of each row of the shown subject (a Label, a LineEdit or a CheckBox).
var _fields: Dictionary = {}
## key -> the editable LineEdit of each text row of the shown subject.
var _editors: Dictionary = {}
## key -> the error Label under each row of the shown subject.
var _errors: Dictionary = {}
## key -> the text an editable row was built with: a field whose text is still this one has nothing to commit (T-143).
var _baselines: Dictionary = {}
## "kind|id|key" -> {"text": String} or {"flag": bool}: the edits sent and not answered yet.
var _pending: Dictionary = {}
## kind -> bool: whether that kind's Details are open. A kind the dictionary lacks is closed.
var _details_open: Dictionary = {}
## "kind|id" of the source whose detail was asked for last, and that detail's reply.
var _detail_key := ""
var _detail: Dictionary = {}
var _detail_loading := false
var _detail_failed := false
var _last_error := ""
var _references: ReferenceStore  # T-312
## The meta of an addon's section in [method content] that is kept, not freed, while the same subject is drawn again (T-321): the rows a
## person edits there keep their focus. The addon moves it to its place and reads its values again on [signal rebuilt].
const KEEP_META := &"kept_over_rebuild"

## The rows whose value is sentences or a long id: they take the whole width under their caption.
const STACKED_ROWS: Array[StringName] = [&"warnings", &"project_id", &"alignment_id", &"source_id", &"guid", &"global_id"]

var _row_target: VBoxContainer
var _rebuild_queued := false
var _rebuild_waits_for_focus := false
## The text field of an addon's section that has the focus (T-357), and whether its text is settled: confirmed with Enter and not changed since.
var _addon_field: LineEdit
var _addon_field_settled := false
## A design object's Status, Stage and Properties (T-182). It is kept across rebuilds: taken out of the rows before they are freed and
## put back when the subject is a design, so its replies and its form outlive a rebuild.
var _design_sections: DesignSections
var _design_was_shown := false
## The IFC section of a design object (T-227): parked like [member _design_sections], and placed last in the rows of a design,
## a placed object or a junction, after the sections the addons append on [signal rebuilt].
var _ifc_section: IfcSection
## The column "More properties" opens (T-350), below the rows, with its button. Both outlive a rebuild; what is in the column does not.
var _more: VBoxContainer
## Below everything: "Remove from project…".
var _footer: VBoxContainer
var _title := ""
var _title_is_firm := false
## The project's map scale and height system (T-309): parked like [member _design_sections], and shown under the project's rows.
var _accuracy_section: AccuracySection


func _ready() -> void:
	size_flags_horizontal = Control.SIZE_EXPAND_FILL
	size_flags_vertical = Control.SIZE_EXPAND_FILL

	_heading = Label.new()
	_heading.name = "Heading"
	_heading.theme_type_variation = &"PanelTitle"
	_heading.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_heading.visible = false  # T-350: the panel's header says it, with the name
	add_child(_heading)

	_content = VBoxContainer.new()
	_content.name = "Content"
	_content.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	add_child(_content)
	_details_button = Button.new()
	_details_button.name = "DetailsToggle"
	_details_button.focus_mode = Control.FOCUS_ALL
	_details_button.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_details_button.pressed.connect(_on_details_pressed)
	add_child(_details_button)
	_more = VBoxContainer.new()
	_more.name = "More"
	_more.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_more.child_order_changed.connect(_show_more)
	add_child(_more)
	_footer = VBoxContainer.new()
	_footer.name = "Footer"
	add_child(_footer)

	# Parked, hidden, at the end of the panel while no design is shown: in the tree, so it is never a node outside it, and a reply it
	# still awaits finds it alive.
	_design_sections = DesignSections.new()
	_design_sections.visible = false
	_design_sections.stages_requested.connect(stages_requested.emit)
	_design_sections.edit_finished.connect(_on_design_edit_finished)
	add_child(_design_sections)
	_ifc_section = IfcSection.new()
	_ifc_section.visible = false
	add_child(_ifc_section)
	_accuracy_section = AccuracySection.new()
	_accuracy_section.edit_finished.connect(_on_design_edit_finished)
	add_child(_accuracy_section)

	get_viewport().gui_focus_changed.connect(_on_focus_moved)
	EventBus.selection_changed.connect(_on_selection_changed)
	EventBus.source_list_changed.connect(_queue_rebuild)
	EventBus.project_warnings_changed.connect(_queue_rebuild)
	EventBus.alignments_changed.connect(_queue_rebuild)
	EventBus.project_changed.connect(_on_project_changed)
	EventBus.project_state_changed.connect(_queue_rebuild)
	EventBus.runs_changed.connect(_queue_rebuild)
	EventBus.backend_error.connect(_on_backend_error)
	_rebuild()


## The theme's colours and spacing are read at a rebuild, so a preset switch draws the panel again.
func _notification(what: int) -> void:
	if what == NOTIFICATION_THEME_CHANGED:
		_queue_rebuild()


## A design object's Status, Stage and Properties sections (T-182). They are visible, in the rows, only while a design is shown.
func design_sections() -> DesignSections:
	return _design_sections


## The IFC section (T-227): visible, last in the rows, while a design, a placed object or a junction is shown.
func ifc_section() -> IfcSection:
	return _ifc_section


## The project's map scale and height system (T-309); shown under the project's rows.
func accuracy_section() -> AccuracySection:
	return _accuracy_section


## What the panel shows now: [constant SUBJECT_PROJECT], [constant SUBJECT_ALIGNMENT] or [constant SUBJECT_SOURCE].
func subject() -> StringName:
	return _subject_kind


## The header's text: the kind and the name of what is shown (T-350).
func title() -> String:
	return _title


## Names the subject as only its addon can: a placed object, a junction, a structure. It holds until the next rebuild; one that is set
## `firmly`, by the addon that knows the whole system an object belongs to, is not replaced by another.
func set_subject_title(text: String, firmly := false) -> void:
	if _title_is_firm and not firmly:
		return
	_title_is_firm = firmly
	if text == _title:
		return
	_title = text
	title_changed.emit(text)


## The column "More properties" opens: the details and the sections that are read less often. An addon appends its own on [signal rebuilt].
func more() -> VBoxContainer:
	return _more


## The id of the shown alignment or source, or "" for the project.
func subject_id() -> String:
	return _subject_id


func heading() -> Label:
	return _heading


## The value control of the row `key` (a Label, a LineEdit or a CheckBox), or null when the shown subject has no such row.
func field(key: StringName) -> Control:
	return _fields.get(key, null) as Control


## The error Label under the row `key`, or null when the shown subject has no such row.
func error_label(key: StringName) -> Label:
	return _errors.get(key, null) as Label


func details_toggle() -> Button:
	return _details_button


func details_open() -> bool:
	return bool(_details_open.get(_subject_kind, false))


## Opens or closes the Details of the shown subject. A source's Details ask for its detail at once, through the session cache.
func set_details_open(open: bool) -> void:
	_details_open[_subject_kind] = open
	if open and _subject_kind == SUBJECT_SOURCE:
		_request_detail(_subject_id)
	_queue_rebuild()


## Whether a source's Details are waiting for their reply.
func is_loading_details() -> bool:
	return _detail_loading


## The "Remove from project…" button, or null unless a source is shown.
func remove_button() -> Button:
	return _remove_button


## Whether an edit of the row `key` of the shown subject is in flight.
func is_pending(key: StringName) -> bool:
	return _pending.has(_pending_key(key, _subject_kind, _subject_id))


## Draws the panel again at the end of the frame, once however many triggers arrive meanwhile.
func _queue_rebuild() -> void:
	if _rebuild_queued:
		return
	_rebuild_queued = true
	_run_queued_rebuild.call_deferred()


func _run_queued_rebuild() -> void:
	_rebuild_queued = false
	_rebuild()


func _on_selection_changed() -> void:
	var target := _resolve_subject()
	var key := _focused_editor_key()
	# A changed text in the field of the subject being left is committed as a focus loss would commit it (T-143 amendment 1).
	if not key.is_empty() and not _is_current(target[0], target[1]):
		var reason := _commit(key, _editors[key] as LineEdit, _subject_kind, _subject_id, String(_baselines.get(key, "")))
		if not reason.is_empty():
			EventBus.status_message.emit(_subject_status(_subject_kind, _subject_id, reason))
	_queue_rebuild()


func _on_project_changed() -> void:
	_pending.clear()
	_detail_key = ""
	_detail = {}
	_detail_loading = false
	_detail_failed = false
	_queue_rebuild()


func _on_backend_error(_code: String, message: String) -> void:
	_last_error = message


## Draws the subject the selection names, or the project. A rebuild waits while a text field of the same subject has the focus.
func _rebuild() -> void:
	if _content == null:
		return
	var target := _resolve_subject()
	var kind: StringName = target[0]
	var id: String = target[1]
	if kind == _subject_kind and id == _subject_id and (not _focused_editor_key().is_empty() or _design_sections.has_field_focus()
			or _accuracy_section.heights_field().has_focus() or _edits_addon_field()):
		_rebuild_waits_for_focus = true
		return
	_rebuild_waits_for_focus = false
	# The control that has the focus is found by its place in the rows, before the rows are freed (T-162): the same row gets the focus again.
	var focus_path := _focused_path()
	var same := kind == _subject_kind and id == _subject_id
	_subject_kind = kind
	_subject_id = id
	_design_was_shown = _design_sections.get_parent() == _content
	_design_sections.get_parent().remove_child(_design_sections)
	_accuracy_section.get_parent().remove_child(_accuracy_section)
	var ifc_ids := _ifc_section.ids()
	_ifc_section.get_parent().remove_child(_ifc_section)
	_design_sections.properties_section().reparent(_design_sections, false)
	for child: Node in _more.get_children():
		_more.remove_child(child)
		child.free()
	# Freed at once: the rebuild runs at the end of a frame, never inside a signal of these controls, and a queued free would
	# leave the old rows alive until the next frame.
	for child: Node in _content.get_children():
		if same and child.has_meta(KEEP_META):
			continue
		_content.remove_child(child)
		child.free()
	_fields.clear()
	_editors.clear()
	_errors.clear()
	_baselines.clear()
	_remove_button = null
	for child: Node in _footer.get_children():
		_footer.remove_child(child)
		child.free()
	_heading.text = _heading_text()
	_title_is_firm = false
	set_subject_title(_title_text())
	_row_target = _content
	_content.add_theme_constant_override(&"separation", _row_gap())
	match kind:
		SUBJECT_ALIGNMENT:
			_build_alignment(id)
		SUBJECT_SOURCE:
			_build_source(id)
		SUBJECT_CONTEXT:
			_build_context()
		SUBJECT_OBJECT, SUBJECT_JUNCTION, SUBJECT_CORRIDOR, SUBJECT_STRUCTURE, SUBJECT_LABEL, SUBJECT_CABLE, SUBJECT_DRAINAGE:
			pass
		_:
			_build_project()
	_build_details(kind, id)
	if _design_sections.get_parent() == null:
		_design_sections.visible = false
		add_child(_design_sections)
	if _accuracy_section.get_parent() == null:
		_accuracy_section.visible = false
		add_child(_accuracy_section)
	if kind == SUBJECT_SOURCE:
		_remove_button = _make_remove_button()
	_show_more()  # before the addons append: a section reads its values when it is seen
	rebuilt.emit(kind, id)
	_place_ifc_section(kind, id, ifc_ids)
	_show_more()
	_restore_focus(focus_path)


## Appends the IFC section after the rows and the addons' sections when the subject is a design object; parks it otherwise.
func _place_ifc_section(kind: StringName, id: String, shown: PackedStringArray) -> void:
	var design_object := kind == SUBJECT_OBJECT or kind == SUBJECT_JUNCTION or (kind == SUBJECT_ALIGNMENT and _design_sections.get_parent() == _content)
	if not design_object or id.is_empty():
		_ifc_section.visible = false
		add_child(_ifc_section)
		return
	_more.add_child(_ifc_section)
	_ifc_section.visible = true
	if shown != PackedStringArray([id]):
		_ifc_section.show_entities(PackedStringArray([id]))


## The column the rows are built in. An addon that adds its own section appends it here after [signal rebuilt] (T-174).
func content() -> VBoxContainer:
	return _content


## The path, from the rows' box, of the control that has the focus, or "" when the focus is outside the rows (T-162).
func _focused_path() -> String:
	if not is_inside_tree():
		return ""
	var owner := get_viewport().gui_get_focus_owner()
	if owner == null or not (_content.is_ancestor_of(owner) or _more.is_ancestor_of(owner) or _footer.is_ancestor_of(owner) or owner == _details_button):
		return ""
	return String(get_path_to(owner))


## Gives the focus back to the control at `path` after a rebuild, when it is still there and can take the focus (T-162). A control that is
## gone, hidden or disabled leaves the focus to the shell.
func _restore_focus(path: String) -> void:
	if path.is_empty():
		return
	var control := get_node_or_null(path) as Control
	if control == null or control.has_focus() or control.focus_mode == Control.FOCUS_NONE or not control.is_visible_in_tree():
		return
	if control is BaseButton and (control as BaseButton).disabled:
		return
	control.grab_focus()
	_addon_field_settled = true  # the user has not touched the new field yet


## "Alignment Track 1": the kind, then the name where the subject has one.
func _title_text() -> String:
	var subject_name := ""
	match _subject_kind:
		SUBJECT_ALIGNMENT:
			subject_name = String(_alignment_by_id(_subject_id).get("name", ""))
		SUBJECT_SOURCE:
			subject_name = String(_source_by_id(_subject_id).get("name", ""))
		SUBJECT_CONTEXT, SUBJECT_OBJECT, SUBJECT_JUNCTION, SUBJECT_CORRIDOR, SUBJECT_STRUCTURE, SUBJECT_LABEL, SUBJECT_CABLE, SUBJECT_DRAINAGE:
			pass
		_:
			subject_name = String(Session.project_state().get("name", ""))
	return titled(_heading_text(), subject_name)


static func titled(kind: String, subject_name: String) -> String:
	var shown := subject_name.strip_edges()
	if shown.begins_with(kind + " "):
		return shown  # "Platform 2" says its kind itself
	return kind if shown.is_empty() else TranslationServer.translate("%s %s", "kind and name") % [kind, shown]


func _heading_text() -> String:
	match _subject_kind:
		SUBJECT_ALIGNMENT:
			return tr("Alignment")
		SUBJECT_SOURCE:
			return headings().get(String(_source_by_id(_subject_id).get("kind", "")), tr("Source"))
		SUBJECT_CONTEXT:
			var info := Session.context_object()
			if String(info.get("kind", "")) == "models":
				return context_headings()["models"]
			var subclass := String(info.get("subclass", ""))
			if not subclass.is_empty():
				return subclass.capitalize()
			return context_headings().get(String(info.get("kind", "")), tr("Context object"))
		SUBJECT_OBJECT:
			return tr("Placed object")
		SUBJECT_JUNCTION:
			return tr("Junction")
		SUBJECT_CORRIDOR:
			return tr("Corridor surface")
		SUBJECT_STRUCTURE:
			return tr("Structure")
		SUBJECT_LABEL:
			return tr("Place label")
		SUBJECT_CABLE:
			return tr("Cables")
		SUBJECT_DRAINAGE:
			return tr("Drainage")
	return tr("Project")


# --- the rows --------------------------------------------------------------------------------------------------------

func _build_project() -> void:
	var state := Session.project_state()
	_add_row(&"name", tr("Name"), _value_label(String(state.get("name", tr("Untitled")))))
	var path: Variant = state.get("path")
	var file_label: Label
	if path is String and not (path as String).is_empty():
		file_label = _value_label((path as String).get_file())
		file_label.tooltip_text = String(path)
	else:
		file_label = _value_label(tr("Not saved yet"))
	_add_row(&"file", tr("File"), file_label)
	var crs := Session.crs()
	_add_row(&"crs", tr("CRS"), _value_label(crs if not crs.is_empty() else tr("Not set")))
	_add_row(&"base_point", tr("Base point"), _value_label(_base_point_text()))
	_add_row(&"contents", tr("Contents"), _value_label(_contents_text()))
	_content.add_child(_accuracy_section)
	if not crs.is_empty():
		_accuracy_section.refresh()
	var warnings := Session.project_warnings()
	if not warnings.is_empty():
		_add_row(&"warnings", tr("Warnings"), _value_label("\n".join(warnings)))


func _build_alignment(id: String) -> void:
	var alignment := _alignment_by_id(id)
	_add_text_row(&"name", tr("Name"), SUBJECT_ALIGNMENT, id, String(alignment.get("name", "")), true, tr("Unnamed alignment"))
	_add_row(&"mode", tr("Mode"), _value_label(_mode_text(String(alignment.get("mode", "")))))
	var stations := tr("%s – %s") % [
		Fmt.station(float(alignment.get("station_start", 0.0))),
		Fmt.station(float(alignment.get("station_end", 0.0))),
	]
	_add_row(&"stations", tr("Stations"), _value_label(stations.replace("km ", "km\u00a0")))
	_add_row(&"length", tr("Length"), _value_label(Fmt.number(float(alignment.get("length", 0.0)), 2)), "", PropertyRow.unit_of("length"))
	_add_check_row(&"profile_idealised", tr("Profile"), SUBJECT_ALIGNMENT, id, tr("Vertical profile is idealised"),
		bool(alignment.get("profile_idealised", false)), tr("The heights are a design approximation, not measured. The Profile tab says so."), true)
	var warnings: Array = alignment.get("warnings", [])
	if not warnings.is_empty():
		_add_row(&"warnings", tr("Warnings"), _value_label(_lines(warnings)))
	# The position tolerance a design was derived within (T-256, ADR 0015 §7).
	var tolerance: Variant = alignment.get("derived_tolerance_m")
	if tolerance != null:
		_add_row(&"derived_tolerance", tr("Derived within"), _value_label(Fmt.number(float(tolerance) * 1000.0, 1)), "", PropertyRow.unit_of("cant"))
	if bool(alignment.get("design", false)):
		_content.add_child(_design_sections)
		_design_sections.visible = true
		_design_sections.properties_section().reparent(_more, false)
		if not _design_was_shown or _design_sections.object_id() != id:
			_design_sections.show_object(id)


func _build_source(id: String) -> void:
	var source := _source_by_id(id)
	var kind := String(source.get("kind", ""))
	var read_only: Array = source.get("read_only", [])
	_add_text_row(&"name", tr("Name"), SUBJECT_SOURCE, id, String(source.get("name", "")), true)
	_add_row(&"kind", tr("Kind"), _value_label(_kind_text(source)))
	var state := _state_text(source)
	if not state.is_empty():
		_add_row(&"state", tr("State"), _value_label(state))
	# An unavailable source's reason, in full, so the card reaches it without a pointer (T-156 B2, F60).
	var reason := _unavailable_reason(source)
	if not reason.is_empty():
		_add_row(&"reason", tr("Reason"), _value_label(reason))
	if read_only.has("attribution"):
		_add_row(&"attribution", tr("Attribution"), _value_label(_text_or_dash(source.get("attribution", ""))))
	else:
		_add_text_row(&"attribution", tr("Attribution"), SUBJECT_SOURCE, id, String(source.get("attribution", "")), true, tr("Who to credit when the data is shown"))
	if read_only.has("licence"):
		_add_row(&"licence", tr("Licence"), _value_label(_text_or_dash(source.get("licence", ""))))
	else:
		_add_text_row(&"licence", tr("Licence"), SUBJECT_SOURCE, id, String(source.get("licence", "")), true, tr("e.g. CC BY 4.0"))
	var surface_model := bool(source.get("surface_model", false))
	if kind == "terrain":
		if read_only.has("surface_model"):
			_add_row(&"surface_model", tr("Heights"), _value_label(tr("Surface model") if surface_model else tr("Bare ground")))
		else:
			_add_check_row(&"surface_model", tr("Heights"), SUBJECT_SOURCE, id, tr("Surface model"), surface_model,
				tr("Treetops and rooftops, not bare ground. Earthworks ignore it."), true)
	_add_row(&"imported", tr("Imported"), _value_label(_imported_text(String(source.get("imported_at", "")))))
	_add_reference_rows(id)
	# A provider snapshot's date, with its time in the tooltip (T-156 B2): "OSM data of 2026-12-06".
	var snapshot := Session.snapshot_date_text(source)
	if not snapshot.is_empty():
		var snapshot_value := _value_label(snapshot)
		snapshot_value.tooltip_text = Session.snapshot_time_text(source)
		_add_row(&"snapshot", tr("Data"), snapshot_value)
	var named := PackedStringArray()
	if read_only.has("attribution"):
		named.append(tr("attribution"))
	if read_only.has("licence"):
		named.append(tr("licence"))
	if kind == "terrain" and read_only.has("surface_model"):
		named.append(tr("surface model"))
	if not named.is_empty():
		_add_row(&"read_only_note", "", _hint_label(tr("Set by the data provider: %s.") % ", ".join(named)))


## The references of the project (T-312), for the storage rows of a source's card.
func bind_references(references: ReferenceStore) -> void:
	_references = references
	_references.changed.connect(_queue_rebuild)


## How a source is stored (T-312): embedded or linked with its size and state, its revision and status when they are given, and the way to
## the References window.
func _add_reference_rows(id: String) -> void:
	var entry := _references.reference(id) if _references != null else {}
	if entry.is_empty():
		return
	var info: Dictionary = entry.get("info", {})
	var line := _value_label(ReferenceText.line(entry))
	if ReferenceText.state_colour(entry) in [ThemeText.WARNING, ThemeText.ERROR]:
		line.theme_type_variation = ReferenceText.state_colour(entry)
	line.tooltip_text = ReferenceText.place(entry)
	_add_row(&"storage", tr("Storage"), line)
	var described := PackedStringArray()
	if not String(info.get("revision", "")).is_empty():
		described.append(String(info["revision"]))
	if not String(info.get("status", "")).is_empty():
		described.append(ReferenceText.status(String(info["status"])))
	if not described.is_empty():
		_add_row(&"revision", tr("Revision and status"), _value_label(" · ".join(described)))
	var button := Button.new()
	button.text = tr("References…")
	button.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	button.pressed.connect(func() -> void: reference_requested.emit(id))
	_add_row(&"references", "", button)


## The card of a context object picked in the 3D view (T-155): its kind, subclass, source, the height in words for a building, its
## levels and its GUID. A product of an imported IFC model (T-226) has its own card ([method _build_model_card]). A context object has
## no Details.
func _build_context() -> void:
	var info := Session.context_object()
	var kind := String(info.get("kind", ""))
	if kind == "models":
		_build_model_card(info)
		return
	_add_row(&"kind", tr("Kind"), _value_label(context_kind_names().get(kind, kind)))
	var subclass := String(info.get("subclass", ""))
	if not subclass.is_empty():
		_add_row(&"subclass", tr("Subclass"), _value_label(subclass))
	var source_name := String(info.get("source_name", ""))
	var source_value := _value_label(source_name if not source_name.is_empty() else tr("Unnamed source"))
	source_value.tooltip_text = source_name
	_add_row(&"source", tr("Source"), source_value)
	if kind == "buildings":
		_add_row(&"height", "", _value_label(height_text(info)))
		_add_row(&"foot_y", tr("Foot elevation"), _value_label(_number_text(_elevation(info.get("foot_y")), 2)))
		_add_row(&"roof_y", tr("Roof elevation"), _value_label(_number_text(_elevation(info.get("roof_y")), 2)))
	elif kind == "vegetation":
		_build_vegetation_card(info)
	elif kind == "water":
		_build_water_card(info)
	_add_override_rows(info, kind)
	_add_id_row(&"guid", tr("GUID"), String(info.get("id", "")))


## The card of a product of an imported IFC model (T-226): its class, name, containers and source, the hide toggle, and its GlobalId,
## which is its key in the source and the id a BCF topic names. The model's property sets are not shown.
func _build_model_card(info: Dictionary) -> void:
	for row: Dictionary in model_rows(info):
		_add_row(row["key"], row["caption"], _value_label(row["text"]))
	var source_name := String(info.get("source_name", ""))
	var source_value := _value_label(source_name if not source_name.is_empty() else tr("Unnamed source"))
	source_value.tooltip_text = source_name
	_add_row(&"source", tr("Source"), source_value)
	_add_override_rows(info, "models")
	_add_id_row(&"global_id", tr("GlobalId"), String(info.get("global_id", "")))


## The rows of a model product's card as `{key, caption, text}`, in order: its IFC class, its name (or a dash when it has none) and its
## containers, outermost first, joined by " › " (a dash when it has none).
static func model_rows(info: Dictionary) -> Array[Dictionary]:
	var name := String(info.get("name", "")).strip_edges()
	var raw: Variant = info.get("container", [])
	var containers := PackedStringArray()
	if raw is Array:
		for entry: Variant in raw:
			containers.append(String(entry))
	return [
		{"key": &"ifc_class", "caption": TranslationServer.translate("Class"), "text": String(info.get("ifc_class", ""))},
		{"key": &"name", "caption": TranslationServer.translate("Name"), "text": name if not name.is_empty() else NO_VALUE},
		{"key": &"containers", "caption": TranslationServer.translate("Containers"), "text": " › ".join(containers) if not containers.is_empty() else NO_VALUE},
	]


## The override rows of a context object (T-156 B1): "Hidden by you." while it is hidden, the toggle that hides it, and for a building its
## "Override height…" button, with "Reset height" once the user set a height, and the user's note under the toggle. The state is the cached
## override, which every change refreshes.
func _add_override_rows(info: Dictionary, kind: String) -> void:
	var override := Session.override_of(String(info.get("id", "")))
	var hidden := bool(override.get("hidden", false))
	if hidden:
		_add_row(&"hidden", "", _value_label(tr("Hidden by you.")))
	var toggle := CheckBox.new()
	toggle.text = tr("Hide this object")
	toggle.focus_mode = Control.FOCUS_ALL
	toggle.button_pressed = hidden
	toggle.toggled.connect(_on_hide_toggled)
	_add_row(&"hide", "", toggle)
	var note := String(override.get("note", "")).strip_edges()
	if not note.is_empty():
		_add_row(&"note", tr("Your note"), _value_label(note))
	if kind != "buildings":
		return
	var height_button := Button.new()
	height_button.text = tr("Override height…")
	height_button.focus_mode = Control.FOCUS_ALL
	height_button.pressed.connect(_on_height_pressed)
	_add_row(&"override_height", "", height_button)
	if override.get("height_m") != null:
		var reset := Button.new()
		reset.text = tr("Reset height")
		reset.focus_mode = Control.FOCUS_ALL
		reset.pressed.connect(_on_reset_pressed)
		_add_row(&"reset_height", "", reset)


## The rows of a vegetation object (T-155 Part B): a woodland's canopy height and rule and its tree count; a tree's height and rule; a
## row's length. A point or a row the tree budget refused says so instead of its tree count.
func _build_vegetation_card(info: Dictionary) -> void:
	for row: Dictionary in vegetation_rows(info):
		_add_row(row["key"], row["caption"], _value_label(row["text"]))


## The rows of a vegetation object's card as `{key, caption, text}`, in order: the length of a row, or the height of a tree or a
## woodland with its rule (a woodland's is "Canopy height"), then the tree budget's words or the count: "Shrubs" for a scrub, else tr("Trees").
static func vegetation_rows(info: Dictionary) -> Array[Dictionary]:
	var rows: Array[Dictionary] = []
	if info.has("length_m"):
		rows.append({"key": &"length", "caption": TranslationServer.translate("Length"), "text": Fmt.length_m(float(info.get("length_m", 0.0)), 1)})
	elif info.has("crown_m"):
		if not budget_refused(info):
			rows.append({"key": &"height", "caption": "", "text": height_text(info)})
	else:
		rows.append({"key": &"height", "caption": "", "text": height_text(info, TranslationServer.translate("Canopy height"))})
	if budget_refused(info):
		rows.append({"key": &"budget", "caption": "", "text": TranslationServer.translate("Not drawn: this tile's tree budget is full.")})
	else:
		var count_caption := TranslationServer.translate("Shrubs") if String(info.get("subclass", "")) == "scrub" else TranslationServer.translate("Trees")
		rows.append({"key": &"trees", "caption": count_caption, "text": str(int(info.get("trees", 0)))})
	return rows


## The rows of a water object (T-155 Part B): a lake's level and its rule, or a watercourse's width and rule and its length.
func _build_water_card(info: Dictionary) -> void:
	if info.has("level_y"):
		_add_row(&"level", "", _value_label(level_text(info, Origin.base_point().z)))
	else:
		_add_row(&"width", "", _value_label(width_text(info)))
		_add_row(&"length", tr("Length"), _value_label(Fmt.length_m(float(info.get("length_m", 0.0)), 1)))


## Whether the tree budget of the tile refused this object: a point with no tree (its height rule is empty), or a row with no tree.
static func budget_refused(info: Dictionary) -> bool:
	if int(info.get("trees", 0)) != 0:
		return false
	return info.has("length_m") or (info.has("crown_m") and String(info.get("height_rule", "")).is_empty())


## A lake's level in words (T-155 Part B, launch note 3): the level above the height datum, and the rule that gave it, with the terrain
## the rule read where the summary names one.
static func level_text(info: Dictionary, base_height_m: float) -> String:
	var level := TranslationServer.translate("Level %s") % Fmt.length_m(float(info.get("level_y", 0.0)) + base_height_m, 1)
	var raw_inputs: Variant = info.get("inputs", {})
	var inputs: Dictionary = raw_inputs if raw_inputs is Dictionary else {}
	var terrain := String(inputs.get("terrain", ""))
	match String(info.get("level_rule", "")):
		"shore":
			if terrain == "bare":
				return TranslationServer.translate("%s: from its shore on the bare ground") % level
			if terrain == "surface":
				return TranslationServer.translate("%s: from its shore on the surface model") % level
			return TranslationServer.translate("%s: from its shore") % level
		"anchor":
			return TranslationServer.translate("%s: from the terrain at its anchor point") % level
		"none":
			return TranslationServer.translate("%s: at the project's base height: no terrain lies under it") % level
	return level


## A watercourse's width in words (T-155 Part B): its width and the rule that gave it, from the source's width attribute or the default
## for its subclass.
static func width_text(info: Dictionary) -> String:
	var width := TranslationServer.translate("Width %s") % Fmt.length_m(float(info.get("width_m", 0.0)), 1)
	match String(info.get("width_rule", "")):
		"attribute":
			return TranslationServer.translate("%s: from the source's width attribute") % width
		"default":
			return TranslationServer.translate("%s: the default for its subclass") % width
	return width


## A height above the base point, as the elevation above the height datum the card shows (T-155 decision 6): the base point's
## height is added. A missing height stays missing.
static func _elevation(relative: Variant) -> Variant:
	if relative == null:
		return null
	return float(relative) + Origin.base_point().z


## A building's height in words (T-155): the rule and its evidence. A plain text, as the Inspector shows its other values.
static func height_text(info: Dictionary, caption: String = "") -> String:
	var named := caption if not caption.is_empty() else String(TranslationServer.translate("Height"))
	var height := TranslationServer.translate("%s %s") % [named, Fmt.length_m(float(info.get("height_m", 0.0)), 1)]
	var raw_inputs: Variant = info.get("inputs", {})
	var inputs: Dictionary = raw_inputs if raw_inputs is Dictionary else {}
	# A tree's summary gives no inputs (ipc.md, context.mesh): its rule is then named without evidence in brackets.
	match String(info.get("height_rule", "")):
		"attribute":
			if inputs.is_empty():
				return TranslationServer.translate("%s: from the source's height attribute") % height
			return TranslationServer.translate("%s: from the source's height attribute (%s = %s)") % [height, inputs.get("attribute", ""), _value_text(inputs.get("value"))]
		"surface":
			if inputs.is_empty():
				return TranslationServer.translate("%s: measured from the surface model") % height
			var samples := int(inputs.get("samples", 0))
			return TranslationServer.translate_plural("%s: measured from the surface model (%s of %s sample)",
				"%s: measured from the surface model (%s of %s samples)", samples) % [
				height, Fmt.count(int(inputs.get("valid_samples", 0))), Fmt.count(samples),
			]
		"floors":
			if inputs.is_empty():
				return TranslationServer.translate("%s: from the number of floors") % height
			return TranslationServer.translate("%s: from the number of floors (%s × %s m)") % [
				height, Fmt.count(int(inputs.get("floors", 0))), _value_text(inputs.get("storey_m", 0.0)),
			]
		"default":
			return TranslationServer.translate("%s: a default; the source gives no height") % height
		"user":
			var computed := TranslationServer.translate("computed %s%s") % [Fmt.length_m(float(info.get("computed_height_m", 0.0)), 1), _computed_suffix(String(info.get("computed_rule", "")))]
			return TranslationServer.translate("%s: set by you (%s)") % [height, computed]
	return height


## The words after a computed height in the card's sentence (T-156 B1): the rule that gave it, or "" for a rule the card does not name.
static func _computed_suffix(rule: String) -> String:
	return String(computed_suffixes().get(rule, ""))


## A value of a height rule as the card shows it: a number without the zeros after its point, and a text as it is.
static func _value_text(value: Variant) -> String:
	if value == null:
		return NO_VALUE
	if value is float or value is int:
		return Fmt.number(float(value), -1)
	return String(value)


## Shows the button of "More properties" where there are any, and the column while it is open.
func _show_more() -> void:
	var has_rows := _subject_kind in [SUBJECT_PROJECT, SUBJECT_ALIGNMENT, SUBJECT_SOURCE]
	_details_button.visible = has_rows or _more.get_child_count() > 0
	_details_button.text = tr("Fewer properties") if details_open() else tr("More properties")
	_details_button.icon = Ribbon.load_icon("fold_open" if details_open() else "add")
	_more.visible = details_open()


## The details of the shown subject, in the column of "More properties", while it is open.
func _build_details(kind: StringName, id: String) -> void:
	if kind in [SUBJECT_CONTEXT, SUBJECT_OBJECT, SUBJECT_JUNCTION, SUBJECT_CORRIDOR, SUBJECT_STRUCTURE, SUBJECT_LABEL, SUBJECT_CABLE, SUBJECT_DRAINAGE]:
		return
	if not details_open():
		return
	_row_target = _more
	match kind:
		SUBJECT_ALIGNMENT:
			_add_alignment_details(id)
		SUBJECT_SOURCE:
			if _detail_key != _subject_key(kind, id):
				_request_detail(id)
			_add_source_details(id)
		_:
			_add_project_details()
	_row_target = _content


func _add_project_details() -> void:
	_add_id_row(&"project_id", tr("Project id"), Session.project_id())
	_add_row(&"base_point_precise", tr("Base point, precise"), _value_label(_base_point_precise_text()))


func _add_alignment_details(id: String) -> void:
	var alignment := _alignment_by_id(id)
	_add_id_row(&"alignment_id", tr("Alignment id"), id)
	_add_row(&"station_start", tr("Station start"), _value_label(Fmt.number(float(alignment.get("station_start", 0.0)), 3)), "", PropertyRow.unit_of("length"))
	_add_row(&"station_end", tr("Station end"), _value_label(Fmt.number(float(alignment.get("station_end", 0.0)), 3)), "", PropertyRow.unit_of("length"))


func _add_source_details(id: String) -> void:
	if _detail_loading and _detail.is_empty():
		_add_row(&"details_loading", "", _value_label(tr("Loading…")))
		return
	if _detail_failed:
		var failed := _value_label(tr("Details could not be loaded."))
		failed.theme_type_variation = &"ErrorLabel"
		_add_row(&"details_error", "", failed)
		return
	if _detail.is_empty() or _detail_key != _subject_key(SUBJECT_SOURCE, id):
		return
	var detail := _detail
	var settings: Dictionary = detail.get("settings", {})
	_add_row(&"origin", tr("Origin"), _origin_label(detail.get("origin", {})))
	_add_row(&"declared_crs", tr("Declared CRS"), _value_label(_text_or_dash(detail.get("declared_crs"))))
	_add_row(&"effective_crs", tr("Effective CRS"), _value_label(_text_or_dash(detail.get("effective_crs"))))
	_add_row(&"transformation", tr("Transformation"), _value_label(_transformation_text(detail)))
	if ["terrain", "models"].has(String(detail.get("kind", ""))):
		_add_row(&"height_system", tr("Height system"), _value_label(_height_text(detail)))
	_add_row(&"coordinate_order", tr("Coordinate order"), _value_label(_text_or_dash(settings.get("coordinate_order"))))
	_add_row(&"linear_unit_m", tr("Linear unit"), _value_label(_plain_number(settings.get("linear_unit_m"), " m")))
	_add_row(&"clip", tr("Clip"), _value_label(_clip_text(settings.get("clip"))))
	_add_row(&"point_classes", tr("Point classes"), _value_label(_classes_text(settings.get("point_classes"))))
	_add_row(&"display_resolution_m", tr("Display resolution"),
		_value_label(_number_text(settings.get("display_resolution_m"), 2)))
	_add_row(&"nodata", tr("No-data value"), _value_label(_plain_number(settings.get("nodata"), "")))
	if String(detail.get("kind", "")) == "terrain":
		_add_row(&"resolution", tr("Resolution"), _value_label(_number_text(detail.get("resolution_m"), 2)))
	var objects: Array = detail.get("objects", [])
	_add_row(&"objects", tr("Objects"), _value_label(str(objects.size())))
	_add_row(&"tool_version", tr("Tool version"), _value_label(_text_or_dash(detail.get("tool_version"))))
	_add_id_row(&"source_id", tr("Source id"), id)
	var warnings: Array = detail.get("warnings", [])
	if not warnings.is_empty():
		_add_row(&"warnings", tr("Warnings"), _value_label(_lines(warnings)))


func _add_row(key: StringName, caption: String, value: Control, hint: String = "", unit: String = "") -> void:
	var row := VBoxContainer.new()
	row.name = "Row_%s" % String(key)
	row.add_theme_constant_override(&"separation", CAPTION_GAP_PX)
	value.name = "Value"
	var beside := not caption.is_empty() and not value is CheckBox and not STACKED_ROWS.has(key)
	var line: Container = HBoxContainer.new() if beside else row
	if not caption.is_empty():
		var caption_label := Label.new()
		caption_label.name = "Caption"
		caption_label.text = caption
		caption_label.add_theme_color_override(&"font_color", _colour(&"caption"))
		line.add_child(caption_label)
		line.add_child(value)
		if beside:
			line.name = "Line"
			row.add_child(line)
			PropertyRow.dress(line, caption_label, value, {"symbol": PropertyRow.symbol_of(String(key)), "unit": unit})
	else:
		row.add_child(value)
	if not hint.is_empty():
		row.add_child(_hint_label(hint))
	var error := Label.new()
	error.name = "Error"
	error.visible = false
	error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	error.theme_type_variation = &"ErrorLabel"
	row.add_child(error)
	_row_target.add_child(row)
	_fields[key] = value
	_errors[key] = error


## An editable text row: a LineEdit, or the pending text, uneditable, while an edit of it is in flight.
func _add_text_row(key: StringName, caption: String, kind: StringName, id: String, text: String, editable: bool,
		placeholder: String = "") -> void:
	var pending: Dictionary = _pending.get(_pending_key(key, kind, id), {})
	var edit := LineEdit.new()
	edit.name = "Edit_%s" % String(key)
	edit.placeholder_text = placeholder
	edit.text = String(pending["text"]) if pending.has("text") else text
	edit.editable = editable and not pending.has("text")
	edit.text_submitted.connect(_on_text_submitted.bind(key, edit, kind, id, edit.text))
	edit.focus_exited.connect(_on_focus_exited.bind(key, edit, kind, id, edit.text))
	edit.text_changed.connect(_on_text_changed.bind(key))
	_add_row(key, caption, edit)
	_editors[key] = edit
	_baselines[key] = edit.text


## A checkbox row: it sends its value at once, and is disabled while that is in flight.
func _add_check_row(key: StringName, caption: String, kind: StringName, id: String, text: String, pressed: bool,
		hint: String, enabled: bool) -> void:
	var pending: Dictionary = _pending.get(_pending_key(key, kind, id), {})
	var check := CheckBox.new()
	check.name = "Check_%s" % String(key)
	check.text = text
	check.focus_mode = Control.FOCUS_ALL
	check.button_pressed = bool(pending["flag"]) if pending.has("flag") else pressed
	check.disabled = pending.has("flag") or not enabled
	check.toggled.connect(_on_check_toggled.bind(key, kind, id, check))
	_add_row(key, caption, check, hint)


## A read-only id, in a LineEdit, so the user can copy it. A LineEdit may take the focus; this one never changes.
func _add_id_row(key: StringName, caption: String, text: String) -> void:
	var edit := LineEdit.new()
	edit.name = "Id_%s" % String(key)
	edit.text = text
	edit.editable = false
	_add_row(key, caption, edit)


func _make_remove_button() -> Button:
	var button := Button.new()
	button.name = "RemoveButton"
	button.text = tr("Remove from project…")
	button.focus_mode = Control.FOCUS_ALL
	button.add_theme_color_override(&"font_color", _colour(&"danger"))
	button.pressed.connect(_on_remove_pressed)
	_footer.add_child(button)
	return button


func _value_label(text: String) -> Label:
	var label := Label.new()
	DataText.show(label, text)
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.mouse_filter = Control.MOUSE_FILTER_PASS
	return label


func _hint_label(text: String) -> Label:
	var label := Label.new()
	label.name = "Hint"
	label.theme_type_variation = &"HintLabel"
	label.text = text
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	return label


# --- the texts -------------------------------------------------------------------------------------------------------

func _base_point_text() -> String:
	var base: Variant = Session.project_info().get("base_point")
	if not (base is Dictionary):
		return tr("Not set")
	var point: Dictionary = base
	return tr("E %s · N %s · H %s") % [
		Fmt.number(float(point.get("easting", 0.0)), 3), Fmt.number(float(point.get("northing", 0.0)), 3), Fmt.number(float(point.get("height", 0.0)), 3),
	]


func _base_point_precise_text() -> String:
	var base: Variant = Session.project_info().get("base_point")
	if not (base is Dictionary):
		return tr("Not set")
	var point: Dictionary = base
	return tr("E %s · N %s · H %s") % [
		str(point.get("easting", 0.0)), str(point.get("northing", 0.0)), str(point.get("height", 0.0)),
	]


func _contents_text() -> String:
	return tr("%s · %s · %s") % [
		tr_n("%s alignment", "%s alignments", Session.alignments().size()) % Fmt.count(Session.alignments().size()),
		tr_n("%s run", "%s runs", Session.runs().size()) % Fmt.count(Session.runs().size()),
		tr_n("%s source", "%s sources", Session.sources().size()) % Fmt.count(Session.sources().size()),
	]


static func _mode_text(mode: String) -> String:
	if mode.is_empty():
		return NO_VALUE
	return String(mode_names().get(mode, mode))


func _kind_text(source: Dictionary) -> String:
	var kind := String(source.get("kind", ""))
	return tr("%s · %s") % [String(kind_names().get(kind, context_kind_names().get(kind, kind.capitalize()))), String(source.get("format_id", ""))]


static func _state_text(source: Dictionary) -> String:
	var lines := PackedStringArray()
	if not bool(source.get("shown", true)):
		lines.append(TranslationServer.translate("Hidden in the view"))
	if not bool(source.get("available", true)):
		lines.append(TranslationServer.translate("Unavailable"))
	return "\n".join(lines)


## The backend's reason a source is unavailable (T-156 B2), or "" when it is available or the reason is not known.
static func _unavailable_reason(source: Dictionary) -> String:
	if bool(source.get("available", true)):
		return ""
	var reason: Variant = source.get("unavailable_reason")
	return String(reason) if reason is String else ""


## `imported_at` is ISO 8601 UTC: "2026-12-03 10:15 UTC".
static func _imported_text(iso: String) -> String:
	if iso.is_empty():
		return NO_VALUE
	return TranslationServer.translate("%s UTC") % iso.replace("T", " ").substr(0, 16)


static func _text_or_dash(value: Variant) -> String:
	if value == null or String(value).is_empty():
		return NO_VALUE
	return String(value)


static func _plain_number(value: Variant, suffix: String) -> String:
	if value == null:
		return NO_VALUE
	return Fmt.number(float(value), -1) + suffix


static func _number_text(value: Variant, decimals: int) -> String:
	if value == null:
		return NO_VALUE
	return Fmt.length_m(float(value), decimals)


static func _lines(items: Array) -> String:
	var lines := PackedStringArray()
	for item: Variant in items:
		lines.append(String(item))
	return "\n".join(lines)


## The Origin row: a file's name per line, with the full paths as its tooltip, so a screenshot shows no folder of the user's (T-143).
func _origin_label(origin: Variant) -> Label:
	var label := _value_label(_origin_text(origin))
	if origin is Dictionary and String((origin as Dictionary).get("type", "")) == "file":
		var paths := PackedStringArray()
		for path: Variant in (origin as Dictionary).get("paths", []):
			paths.append(String(path))
		label.tooltip_text = "\n".join(paths)
	return label


static func _file_name(path: String) -> String:
	return path.replace("\\", "/").get_file()


static func _origin_text(origin: Variant) -> String:
	if not (origin is Dictionary):
		return NO_VALUE
	var dict: Dictionary = origin
	var lines := PackedStringArray()
	if String(dict.get("type", "")) == "file":
		for path: Variant in dict.get("paths", []):
			lines.append(_file_name(String(path)))
	elif String(dict.get("type", "")) == "provider":
		lines.append(TranslationServer.translate("Provider: %s") % String(dict.get("provider_id", "")))
		var query: Variant = JSON.parse_string(String(dict.get("query", "")))
		if query is Dictionary:
			var params: Dictionary = query
			for key: Variant in params.keys():
				lines.append(TranslationServer.translate("%s: %s") % [String(key), JSON.stringify(params[key])])
	if lines.is_empty():
		return NO_VALUE
	return "\n".join(lines)


## The transformation, with its accuracy when it has one: "none" has no accuracy to show, nor has an accuracy of 0 (T-143 review decision 8).
static func _transformation_text(detail: Dictionary) -> String:
	var transformation := _text_or_dash(detail.get("transformation"))
	var accuracy: Variant = detail.get("transformation_accuracy_m")
	if transformation == "none" or accuracy == null or float(accuracy) == 0.0:
		return transformation
	return TranslationServer.translate("%s ± %s m") % [transformation, Fmt.number(float(accuracy), -1)]


## The system of a source's heights, and under it the warning when it is not known to be the project's (T-309).
static func _height_text(detail: Dictionary) -> String:
	var named := TranslationServer.translate("Not named") if detail.get("height_system") == null else String(detail["height_system"])
	var warning: Variant = detail.get("height_warning")
	return named if not (warning is Dictionary) else named + "\n" + Messages.ref_text(warning)


static func _clip_text(clip: Variant) -> String:
	if not (clip is Dictionary):
		return NO_VALUE
	var dict: Dictionary = clip
	if String(dict.get("type", "")) == "corridor":
		return TranslationServer.translate("Corridor, %s m") % Fmt.number(float(dict.get("buffer_m", 0.0)), -1)
	return TranslationServer.translate("Box")


static func _classes_text(classes: Variant) -> String:
	if not (classes is Array) or (classes as Array).is_empty():
		return NO_VALUE
	var parts := PackedStringArray()
	for item: Variant in classes:
		parts.append(str(item))
	return ", ".join(parts)


# --- editing ---------------------------------------------------------------------------------------------------------

func _on_text_submitted(_text: String, key: StringName, edit: LineEdit, kind: StringName, id: String, baseline: String) -> void:
	var reason := _commit(key, edit, kind, id, baseline)
	if not reason.is_empty():
		_show_problem(kind, id, key, reason)
		return
	_leave_field(edit, true)


func _on_focus_exited(key: StringName, edit: LineEdit, kind: StringName, id: String, baseline: String) -> void:
	var reason := _commit(key, edit, kind, id, baseline)
	if not reason.is_empty():
		if is_instance_valid(edit) and _is_current(kind, id):
			edit.text = _stored_text(kind, id, key)
		_show_problem(kind, id, key, reason)
	if _rebuild_waits_for_focus:
		_queue_rebuild()


func _on_design_edit_finished() -> void:
	if _rebuild_waits_for_focus:
		_queue_rebuild()


## Watches a text field of an addon's section while it has the focus (T-357): a rebuild frees such a section, and a number half typed in it
## was lost to any change that arrived meanwhile.
func _on_focus_moved(control: Control) -> void:
	if control == _addon_field:
		return
	var edit := control as LineEdit
	if edit == null or not edit.editable or not (_content.is_ancestor_of(edit) or _more.is_ancestor_of(edit)) or _editors.values().has(edit) \
			or _design_sections.is_ancestor_of(edit) or _accuracy_section.is_ancestor_of(edit) or _is_kept(edit):
		return
	_addon_field = edit
	_addon_field_settled = false
	edit.text_changed.connect(func(_text: String) -> void: _addon_field_settled = false)
	edit.text_submitted.connect(func(_text: String) -> void: _settle_addon_field())
	edit.focus_exited.connect(_on_addon_field_left.bind(edit), CONNECT_ONE_SHOT)


func _is_kept(control: Control) -> bool:
	var node: Node = control
	while node != _content and node != _more:
		if node.has_meta(KEEP_META):
			return true
		node = node.get_parent()
	return false


func _edits_addon_field() -> bool:
	return is_instance_valid(_addon_field) and _addon_field.has_focus() and not _addon_field_settled


func _settle_addon_field() -> void:
	_addon_field_settled = true
	if _rebuild_waits_for_focus:
		_queue_rebuild()


func _on_addon_field_left(edit: LineEdit) -> void:
	if _addon_field == edit:
		_addon_field = null
	if _rebuild_waits_for_focus:
		_queue_rebuild()


func _on_text_changed(_text: String, key: StringName) -> void:
	_clear_error(key)


func _on_check_toggled(pressed: bool, key: StringName, kind: StringName, id: String, check: CheckBox) -> void:
	var pending_key := _pending_key(key, kind, id)
	if _pending.has(pending_key):
		return
	_pending[pending_key] = {"flag": pressed}
	check.disabled = true
	_last_error = ""
	_await_flag(pending_key, key, kind, id, pressed, check)


func _on_details_pressed() -> void:
	set_details_open(not details_open())


## The toggle "Hide this object" (T-156 B1): the object's override is sent whole, with its height and note kept. The object stays selected.
func _on_hide_toggled(pressed: bool) -> void:
	var override := Session.override_of(String(Session.context_object().get("id", "")))
	await _send_override(pressed, override.get("height_m"), String(override.get("note", "")))


func _on_height_pressed() -> void:
	height_requested.emit(Session.context_object())


## "Reset" clears the height and keeps the object hidden and its note (T-156 B1).
func _on_reset_pressed() -> void:
	var override := Session.override_of(String(Session.context_object().get("id", "")))
	await _send_override(bool(override.get("hidden", false)), null, String(override.get("note", "")))


## Sends the selected context object's whole override (T-156 B1). A refusal is said in the status line, and the card is drawn again from
## the cache, so its toggle returns to the object's real state.
func _send_override(hidden: bool, height_m: Variant, note: String) -> void:
	var info := Session.context_object()
	if info.is_empty():
		return
	var reply: Dictionary = await Session.set_context_override(
		String(info.get("id", "")), String(info.get("kind", "")), hidden, height_m, note
	)
	if reply.has("error"):
		EventBus.status_message.emit(tr("Could not change this object: %s") % Messages.of_error(reply))
	_queue_rebuild()


func _on_remove_pressed() -> void:
	remove_requested.emit(_subject_id)


## The panel's text fields do not keep the focus past a click elsewhere (T-143 review decision 2). A left press outside the focused field
## releases it, which commits the text through focus_exited; the press itself is not consumed. Esc restores the stored value of an
## editable field, clears its error and releases the focus; on a read-only id row it only releases the focus. Both are taken before the
## LineEdit sees them.
func _input(event: InputEvent) -> void:
	if not is_inside_tree():
		return
	var focused := get_viewport().gui_get_focus_owner() as LineEdit
	if focused == null or not is_ancestor_of(focused):
		return
	var press := event as InputEventMouseButton
	if press != null:
		if press.pressed and press.button_index == MOUSE_BUTTON_LEFT and not focused.get_global_rect().has_point(press.global_position):
			focused.release_focus()
		return
	var key_event := event as InputEventKey
	if key_event == null or not key_event.pressed or key_event.echo:
		return
	# F6 leaves the field the way Esc does (T-162): the edit is abandoned, so the focus moves without a commit. The shell then moves the focus.
	if key_event.keycode == KEY_F6:
		_abandon_edit(focused, false)
		return
	if key_event.keycode != KEY_ESCAPE:
		return
	_abandon_edit(focused, true)
	get_viewport().set_input_as_handled()


## Abandons the edit of `focused`: an editable field gets its stored value back. Then the focus leaves the field: to the view when
## `return_to_view` (Escape, T-162), else it is released for the shell to move. The restore comes first, so the focus loss commits nothing.
func _abandon_edit(focused: LineEdit, return_to_view: bool) -> void:
	var key := _editor_key_of(focused)
	if not key.is_empty():
		_cancel(key)
	elif _design_sections.owns(focused):
		_design_sections.cancel_edit(focused)
	_leave_field(focused, return_to_view)


## The focus leaves the field `edit` (T-162): to the view when `to_view` (Enter, Escape), by way of [signal view_requested]; the field then
## gives up any focus the request left it, so a panel without a shell still lets go of the field.
func _leave_field(edit: LineEdit, to_view: bool) -> void:
	if to_view:
		view_requested.emit()
	if is_instance_valid(edit) and edit.has_focus():
		edit.release_focus()


func _cancel(key: StringName) -> void:
	var value: Variant = _editors.get(key)
	if not is_instance_valid(value):
		return
	var edit := value as LineEdit
	_clear_error(key)
	if not is_pending(key):
		edit.text = _stored_text(_subject_kind, _subject_id, key)


## Commits a field's text: nothing when it equals the stored value or the text the row was built with, otherwise a request when it is
## valid. Returns "" when the field may release the focus (sent, unchanged, or nothing to do), else the reason the text was refused.
func _commit(key: StringName, edit: LineEdit, kind: StringName, id: String, baseline: String) -> String:
	if not is_instance_valid(edit) or _is_pending_of(key, kind, id) or not _has_subject(kind, id):
		return ""
	var text := edit.text.strip_edges()
	if text == _stored_text(kind, id, key) or text == baseline:
		# Nothing is sent, so the field shows the stripped text (T-143 review decision 8).
		if edit.editable:
			edit.text = text
		if _is_current(kind, id):
			_clear_error(key)
		return ""
	var reason := _text_problem(key, text)
	if not reason.is_empty():
		return reason
	_send_text(key, edit, kind, id, text)
	return ""


func _send_text(key: StringName, edit: LineEdit, kind: StringName, id: String, text: String) -> void:
	var pending_key := _pending_key(key, kind, id)
	_pending[pending_key] = {"text": text}
	_last_error = ""
	if _is_current(kind, id):
		_clear_error(key)
		if is_instance_valid(edit):
			edit.editable = false
	_await_text(pending_key, key, kind, id, text, edit)


func _await_text(pending_key: String, key: StringName, kind: StringName, id: String, text: String, edit: LineEdit) -> void:
	var result: Variant
	if kind == SUBJECT_ALIGNMENT:
		result = await Session.update_alignment(id, {String(key): text})
	else:
		result = await Session.update_source(id, {String(key): text})
	_pending.erase(pending_key)
	if result == null:
		EventBus.status_message.emit(_failure_text(key))
	if _is_current(kind, id) and is_instance_valid(edit):
		edit.editable = _editable_row(kind, key)
		edit.text = _stored_text(kind, id, key)
	_queue_rebuild()


func _await_flag(pending_key: String, key: StringName, kind: StringName, id: String, pressed: bool, check: CheckBox) -> void:
	var result: Variant
	if kind == SUBJECT_ALIGNMENT:
		result = await Session.update_alignment(id, {String(key): pressed})
	else:
		result = await Session.update_source(id, {String(key): pressed})
	_pending.erase(pending_key)
	if result == null:
		EventBus.status_message.emit(_failure_text(key))
	if is_instance_valid(check):
		check.disabled = false
		if result == null:
			check.set_pressed_no_signal(not pressed)
	_queue_rebuild()


func _failure_text(key: StringName) -> String:
	if not _last_error.is_empty():
		return _last_error
	return tr("Could not change “%s”.") % String(key)


## Shows a refused text under its row, when that row is shown; otherwise in the status bar, as the subject is no longer on screen.
func _show_problem(kind: StringName, id: String, key: StringName, reason: String) -> void:
	if _is_current(kind, id) and _errors.has(key):
		var label := _errors[key] as Label
		label.text = reason
		label.visible = true
	else:
		EventBus.status_message.emit(_subject_status(kind, id, reason))


## The status sentence for a refused text of a subject: prefixed with the subject's name, so the user knows which object it was.
func _subject_status(kind: StringName, id: String, reason: String) -> String:
	return tr("“%s”: %s") % [_subject_name(kind, id), reason]


func _subject_name(kind: StringName, id: String) -> String:
	var name := _stored_text(kind, id, &"name")
	if not name.is_empty():
		return name
	return tr("Unnamed alignment") if kind == SUBJECT_ALIGNMENT else tr("Unnamed source")


func _clear_error(key: StringName) -> void:
	if not _errors.has(key):
		return
	var label := _errors[key] as Label
	label.text = ""
	label.visible = false


static func _text_problem(key: StringName, text: String) -> String:
	match key:
		&"name":
			if text.length() < 1 or text.length() > NAME_MAX or _has_refused_character(text):
				return TranslationServer.translate("A name needs 1 to 120 characters, with no line breaks or control characters.")
			if not _has_visible_character(text):
				return TranslationServer.translate("A name needs at least one visible character.")
		&"attribution":
			if text.length() > ATTRIBUTION_MAX or _has_refused_character(text):
				return TranslationServer.translate("An attribution is at most 500 characters, with no line breaks or control characters.")
		&"licence":
			if text.length() > LICENCE_MAX or _has_refused_character(text):
				return TranslationServer.translate("A licence is at most 120 characters, with no line breaks or control characters.")
	return ""


## Whether one character of `text` is neither blank nor a format character: the backend's rule for a name (T-157).
static func _has_visible_character(text: String) -> bool:
	for index in text.length():
		if not _is_blank_or_format(text.unicode_at(index)):
			return true
	return false


static func _is_blank_or_format(code: int) -> bool:
	for bounds: Array in _BLANK_OR_FORMAT_RANGES:
		if code >= int(bounds[0]) and code <= int(bounds[1]):
			return true
	return false


## Control characters (Cc), the line and paragraph separators (Zl, Zp) and the bidi controls: the backend refuses the same set.
static func _has_refused_character(text: String) -> bool:
	for index in text.length():
		var code := text.unicode_at(index)
		if code < 0x20 or (code >= 0x7F and code <= 0x9F):
			return true
		if code == 0x2028 or code == 0x2029 or (code >= 0x202A and code <= 0x202E) or (code >= 0x2066 and code <= 0x2069):
			return true
	return false


# --- helpers ---------------------------------------------------------------------------------------------------------

## The key of the focused text field among the shown subject's fields, or "" when the focus is not in one.
func _focused_editor_key() -> StringName:
	if not is_inside_tree():
		return &""
	return _editor_key_of(get_viewport().gui_get_focus_owner())


func _editor_key_of(control: Control) -> StringName:
	if control == null:
		return &""
	for key: Variant in _editors.keys():
		if is_instance_valid(_editors[key]) and _editors[key] == control:
			return key
	return &""


## Resolves the selection to the subject the panel shows: an alignment or a source that is listed, or else the project.
func _resolve_subject() -> Array:
	var selection := Session.selection()
	if selection.kind() == SelectionState.KIND_ALIGNMENT and not _alignment_by_id(selection.id()).is_empty():
		return [SUBJECT_ALIGNMENT, selection.id()]
	if selection.kind() == SelectionState.KIND_SOURCE and not _source_by_id(selection.id()).is_empty():
		return [SUBJECT_SOURCE, selection.id()]
	var context_id := String(Session.context_object().get("id", ""))
	if selection.kind() == SelectionState.KIND_CONTEXT and not context_id.is_empty() and context_id == selection.id():
		return [SUBJECT_CONTEXT, context_id]
	if selection.kind() == SelectionState.KIND_OBJECT:
		return [SUBJECT_OBJECT, selection.id()]
	if selection.kind() == SelectionState.KIND_JUNCTION:
		return [SUBJECT_JUNCTION, selection.id()]
	if selection.kind() == SelectionState.KIND_CORRIDOR:
		return [SUBJECT_CORRIDOR, selection.id()]
	if selection.kind() == SelectionState.KIND_STRUCTURE:
		return [SUBJECT_STRUCTURE, selection.id()]
	if selection.kind() == SelectionState.KIND_LABEL:
		return [SUBJECT_LABEL, selection.id()]
	if selection.kind() == SelectionState.KIND_CABLE:
		return [SUBJECT_CABLE, selection.id()]
	if selection.kind() == SelectionState.KIND_DRAINAGE:
		return [SUBJECT_DRAINAGE, selection.id()]
	return [SUBJECT_PROJECT, ""]


func _is_current(kind: StringName, id: String) -> bool:
	return kind == _subject_kind and id == _subject_id


func _has_subject(kind: StringName, id: String) -> bool:
	match kind:
		SUBJECT_ALIGNMENT:
			return not _alignment_by_id(id).is_empty()
		SUBJECT_SOURCE:
			return not _source_by_id(id).is_empty()
	return true


## The text a field's row stores for `key`: the name, attribution or licence in the session's mirror ("" when there is none).
func _stored_text(kind: StringName, id: String, key: StringName) -> String:
	if kind == SUBJECT_ALIGNMENT:
		return String(_alignment_by_id(id).get(String(key), ""))
	return String(_source_by_id(id).get(String(key), ""))


func _editable_row(kind: StringName, key: StringName) -> bool:
	if kind != SUBJECT_SOURCE:
		return true
	var source := _source_by_id(_subject_id)
	var read_only: Array = source.get("read_only", [])
	return not read_only.has(String(key))


func _is_pending_of(key: StringName, kind: StringName, id: String) -> bool:
	return _pending.has(_pending_key(key, kind, id))


static func _pending_key(key: StringName, kind: StringName, id: String) -> String:
	return TranslationServer.translate("%s|%s|%s") % [String(kind), id, String(key)]


static func _subject_key(kind: StringName, id: String) -> String:
	return TranslationServer.translate("%s|%s") % [String(kind), id]


func _request_detail(source_id: String) -> void:
	var key := _subject_key(SUBJECT_SOURCE, source_id)
	if _detail_key != key:
		_detail = {}
		_detail_failed = false
	_detail_key = key
	_detail_loading = true
	var detail: Dictionary = await Session.fetch_source_detail(source_id)
	if _detail_key != key:
		return
	_detail_loading = false
	_detail = detail
	_detail_failed = detail.is_empty()
	if _detail_failed:
		EventBus.status_message.emit(_last_error if not _last_error.is_empty() else tr("Details could not be loaded."))
	_queue_rebuild()


func _alignment_by_id(id: String) -> Dictionary:
	for alignment: Dictionary in Session.alignments():
		if String(alignment.get("alignment_id", "")) == id:
			return alignment
	return {}


func _source_by_id(id: String) -> Dictionary:
	for source: Dictionary in Session.sources():
		if String(source.get("id", "")) == id:
			return source
	return {}


func _colour(token: StringName) -> Color:
	if has_theme_color(token, &"InspectorPanel"):
		return get_theme_color(token, &"InspectorPanel")
	return FALLBACK_COLOURS[token]


func _row_gap() -> int:
	if has_theme_constant(&"row_gap", &"InspectorPanel"):
		return get_theme_constant(&"row_gap", &"InspectorPanel")
	return ROW_GAP_FALLBACK_PX
