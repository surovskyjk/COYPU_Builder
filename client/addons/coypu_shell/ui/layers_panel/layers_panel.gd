class_name LayersPanel
extends VBoxContainer
## The Layers panel (T-142): the Track, Terrain and Imagery groups, each with a visibility eye; one row per rail alignment under
## Track, and per trolleybus or road alignment under Road (T-265); one row per imported terrain or imagery source under its group, in
## precedence order, each with its own eye; and the right-click removal of a source. The context sources (T-150 C) sit under Buildings,
## Vegetation, Water or Models, with their feature count and their own eye, which hides the source in the 3D view (T-155). It is built
## in code, as [TimelineBar] is. It keeps no project
## state of its own: it reads [Session], toggles a group in [LayerState], writes the selection to [SelectionState], and changes a source's `shown` flag
## through [method Session.update_source]. A shown change rebuilds the terrain in the backend, so the eyes of that kind wait
## for the terrain field's next listing (see [method _on_terrain_listed]). The tree and the opacity slider take the keyboard focus (T-162).
## The selected imagery source's opacity (T-259) has its own slider below the terrain's, shown while an imagery source row is selected.

## Emitted when the context menu's "Remove from project…" is chosen. The shell asks for the confirmation.
signal remove_requested(source_id: String)
## Emitted when the context menu's "Re-import…" is chosen for a file source (T-156 B1). The shell opens the import dialog in re-import mode.
signal reimport_requested(source_id: String)
## "References…" (T-312): the References window opens at the source.
signal reference_requested(source_id: String)
## "Move by points…" of a DXF base map (T-283).
signal move_drawing_requested(source_id: String)
## "Make a design from a line…" of a DXF base map (T-283).
signal line_design_requested(source_id: String)
## Emitted when "Changes…" is chosen: the shell shows the source's last change report.
signal changes_requested(source_id: String)
## Emitted when "Hidden objects…" is chosen for a context source: the shell lists the objects the user hid in it.
signal hidden_objects_requested(source_id: String)
## Emitted when an alignment row is activated: Enter on it, or a double-click (T-162). The shell flies the camera to the alignment's start.
signal fly_to_requested(alignment_id: String)
## A press on the sign of a row the checks found something about (T-349): the shell opens the list of issues of that object.
signal findings_requested(object_id: String)

const EYE_BUTTON_ID := 0
const FINDINGS_BUTTON_ID := 1
const REASON_BUTTON_ID := 2
const FOLD_BUTTON_ID := 3
const ROW_LAYER := &"layer"
const ROW_ALIGNMENT := &"alignment"
const ROW_SOURCE := &"source"
## The Layers panel's group of base maps (T-183, Part C); its layer id is `basemap`, as the main scene defines it.
const BASEMAP_GROUP_ID := "basemap"
## A DXF layer of a base-map source (T-183, Part C): a child of its source row, with its eye and its DXF colour.
const ROW_BASEMAP_LAYER := &"basemap_layer"
## The group ids, top to bottom. A group whose layer is not defined has no row. A group's id is also the kind of the sources it lists.
## The context kinds (T-155): their layers are defined by the context field, and their group has a row when the project holds a source
## of that kind.
const GROUP_ORDER: Array[String] = ["track", "road", "junctions", "structures", "objects", "corridor", "terrain", "imagery", "basemap", "buildings", "vegetation", "water", "models", "pointcloud", "reality_mesh", "labels", "cables", "drainage"]
## The placed junctions (T-188): the Junctions addon defines the group's layer and hands the panel one row per junction
## ([method set_junction_rows]). A flagged junction's row has the warning icon, and its tooltip gives the reason.
const JUNCTIONS_GROUP := "junctions"
## The trolleybus and road alignments (T-265): the main scene defines the group's layer; their rows are under it, the rail ones under Track.
const ROAD_GROUP := "road"
const ROW_JUNCTION := &"junction"
## The structures, platforms and crossings (T-349): rows from the Labels addon ([method set_place_rows]), each with the layer it is drawn on.
## The group's eye covers the layers of its rows; those of placed objects are under the Objects group's layer too.
const STRUCTURES_GROUP := "structures"
const ROW_PLACE := &"place"
## A place label that the view cannot show, since its design was deleted (F407).
const ROW_LABEL := &"place_label"
const ICON_WARNING := "junction_warning"
## The placed objects (T-193): the Library addon defines the group's layer and one layer per kind, `objects.<kind>`, each a row under it.
const OBJECTS_GROUP := "objects"
const OBJECT_KIND_PREFIX := "objects."
## The built corridor (T-180): the Sections addon defines the group's layer and one layer per surface code, `corridor.<code>`, each a row
## under it. While the corridor shown is stale ([method set_corridor_stale]) the group's row has the warning icon, and its tooltip says so.
const CORRIDOR_GROUP := "corridor"
const CORRIDOR_CODE_PREFIX := "corridor."
## The names in the 3D view (T-275): the Labels addon defines the group's layer and one layer per category, `labels.<category>`, each a row
## under it.
const LABELS_GROUP := "labels"
const LABEL_CATEGORY_PREFIX := "labels."


## The cables in the ground (T-282): the Cables addon defines the layer while the project has a cable route.
const CABLES_GROUP := "cables"
## What the drainage has in the ground (T-330): the Drainage addon defines the layer while the project has drainage.
const DRAINAGE_GROUP := "drainage"
const CONTEXT_KINDS: Array[String] = ["buildings", "vegetation", "water", "models"]
## The scans (T-314): the Point clouds addon defines the group's layer and one layer per class, `pointcloud.<code>`, each a row under the
## scan, or under the group when there are several scans. A scan's eye works as a context source's.
const CLOUDS_GROUP := "pointcloud"
const CLOUD_CLASS_PREFIX := "pointcloud."
static func context_titles() -> Dictionary:
	return {
		"buildings": TranslationServer.translate("Buildings"),
		"vegetation": TranslationServer.translate("Vegetation"),
		"water": TranslationServer.translate("Water"),
		"models": TranslationServer.translate("Models"),
	}
## The heading of a layer's group. The layers are defined with their ids (track, terrain, imagery and the context kinds); the
## heading is translated here, by id, so a layer defined before a locale change still shows its translated heading. A layer
## of another id keeps the name it was defined with.
static func layer_title(layer_id: String, name: String) -> String:
	match layer_id:
		"track":
			return TranslationServer.translate("Tracks", "layer group")
		ROAD_GROUP:
			return TranslationServer.translate("Road")
		CABLES_GROUP:
			return TranslationServer.translate("Cables")
		DRAINAGE_GROUP:
			return TranslationServer.translate("Drainage")
		"terrain":
			return TranslationServer.translate("Terrain")
		"imagery":
			return TranslationServer.translate("Imagery")
		"buildings":
			return TranslationServer.translate("Buildings")
		"vegetation":
			return TranslationServer.translate("Vegetation")
		"water":
			return TranslationServer.translate("Water")
		"models":
			return TranslationServer.translate("Models")
		OBJECTS_GROUP:
			return TranslationServer.translate("Objects", "layer group")
		JUNCTIONS_GROUP:
			return TranslationServer.translate("Junctions", "layer group")
		STRUCTURES_GROUP:
			return TranslationServer.translate("Structures", "layer group")
		CORRIDOR_GROUP:
			return TranslationServer.translate("Corridor")
		LABELS_GROUP:
			return TranslationServer.translate("Labels")
		CLOUDS_GROUP:
			return TranslationServer.translate("Point clouds")
		"reality_mesh":
			return TranslationServer.translate("Photogrammetric meshes")
	if layer_id.begins_with(CORRIDOR_CODE_PREFIX):
		return String(corridor_code_titles().get(layer_id.trim_prefix(CORRIDOR_CODE_PREFIX), name))
	if layer_id.begins_with(OBJECT_KIND_PREFIX):
		return String(object_kind_titles().get(layer_id.trim_prefix(OBJECT_KIND_PREFIX), name))
	if layer_id.begins_with(LABEL_CATEGORY_PREFIX):
		return String(label_category_titles().get(layer_id.trim_prefix(LABEL_CATEGORY_PREFIX), name))
	return name


## The headings of the labels' categories (T-275).
static func label_category_titles() -> Dictionary:
	return {
		"design": TranslationServer.translate("Track names"),
		"km": TranslationServer.translate("Kilometres"),
		"train": TranslationServer.translate("Train", "place labels"),
		"place": TranslationServer.translate("Places"),
		"station": TranslationServer.translate("Stations", "place labels"),
		"stop": TranslationServer.translate("Stops and platforms"),
		"structure": TranslationServer.translate("Structures", "place labels"),
		"junction": TranslationServer.translate("Junctions", "place labels"),
		"road": TranslationServer.translate("Roads and crossings"),
		"water": TranslationServer.translate("Water names"),
		"building": TranslationServer.translate("Building names"),
		"note": TranslationServer.translate("Notes"),
	}


## The headings of the corridor's surface codes (T-180); a code not named here keeps its own name.
static func corridor_code_titles() -> Dictionary:
	return {
		"top": TranslationServer.translate("Finished ground"),
		"slope": TranslationServer.translate("Slopes"),
		"formation": TranslationServer.translate("Formation"),
		"ditch": TranslationServer.translate("Ditches"),
		"berm": TranslationServer.translate("Berms"),
	}


## The headings of the object kinds a catalogue item declares (T-193), and of the level crossings, whose parts share one (T-280).
static func object_kind_titles() -> Dictionary:
	return {
		"equipment": TranslationServer.translate("Equipment"),
		"level_crossings": TranslationServer.translate("Level crossings"),
		"furniture": TranslationServer.translate("Furniture"),
		"structure_part": TranslationServer.translate("Structure parts"),
		"vegetation": TranslationServer.translate("Vegetation", "object kind"),
		"vehicle": TranslationServer.translate("Vehicles"),
		"aspects": TranslationServer.translate("Signals follow the train"),  # T-281: PlaybackSignals' switch
	}


static func group_tooltips() -> Dictionary:
	return {
		"terrain": TranslationServer.translate("Where terrain sources overlap, the upper one is used: the finest first, your own files before online services, then the newest."),
		"imagery": TranslationServer.translate("Where imagery sources overlap, the upper one is used: the finest first, then the newest."),
	}
const UNAVAILABLE_WORD_PAD_PX := 12
const REMOVE_ID := 0
const REIMPORT_ID := 1
const CHANGES_ID := 2
const HIDDEN_ID := 3
const REFRESH_ID := 4
const MOVE_ID := 5
const LINE_DESIGN_ID := 6
const REFERENCE_ID := 7
static func updating_text() -> Dictionary:
	return {
		"terrain": TranslationServer.translate("Updating terrain…"),
		"imagery": TranslationServer.translate("Updating imagery…"),
	}
static func hidden_tooltips() -> Dictionary:
	return {
		"terrain": TranslationServer.translate("Hidden: left out of the terrain and the ground profile"),
		"imagery": TranslationServer.translate("Hidden: left out of the draping"),
		"buildings": TranslationServer.translate("Hidden: left out of the 3D view"),
		"vegetation": TranslationServer.translate("Hidden: left out of the 3D view"),
		"water": TranslationServer.translate("Hidden: left out of the 3D view"),
		"models": TranslationServer.translate("Hidden: left out of the 3D view"),
		"pointcloud": TranslationServer.translate("Hidden: left out of the 3D view"),
		"reality_mesh": TranslationServer.translate("Hidden: left out of the 3D view"),
	}
const GROUP_FONT_TOKEN := &"group"
const ICON_OPEN := "eye_open"
const ICON_CLOSED := "eye_closed"
const ICON_FOLDED := "fold_closed"
const ICON_UNFOLDED := "fold_open"
## In a tree lower than this the groups of [constant FOLDED_WHEN_LOW] start folded (T-349).
const FOLD_BELOW_PX := 560.0
const FOLDED_WHEN_LOW: Array[String] = ["terrain", "imagery", "labels"]
const TREE_MIN_HEIGHT_PX := 120.0
const SEPARATION_PX := 6
const OPACITY_STEP_PERCENT := 5.0
## The space between the label, the slider and the readout (T-144 B review item 6), and the widest readout text, which sets its width.
const OPACITY_GAP_PX := 10
const OPACITY_WIDEST_TEXT := "100 %"
## How long the imagery opacity slider rests before its value is sent (T-259): one `source.update` per pause, not one per step.
const IMAGERY_OPACITY_DELAY_S := 0.3
## The opacity of an imagery source the backend gives none for: an opaque image.
const OPAQUE_PERCENT := 100.0
## The longest a shown change waits for the terrain field to list the new revision (T-142). A test shortens it.
const PENDING_TIMEOUT_S := 120.0
## The colours when the theme has no `LayersPanel` token, so the rows read the same without a theme.
static var FALLBACK_COLOURS := {&"dimmed": CoypuLook.light(&"ink_soft"), &"warning": CoypuLook.light(&"warning"), &"swatch_outline": CoypuLook.light(&"line_strong")}
## A DXF colour swatch: a square of this many pixels, with a one-pixel border in the theme's outline colour (T-183 round 2).
const SWATCH_PX := 12

var _hint: StateNote
var _tree: Tree
## True while the panel moves the tree's selection itself (T-162), so the tree's item_selected is not taken for the user's choice.
var _syncing_selection := false
## The row the user last chose in the tree (T-162): a layer or group row clears the Session selection, and the highlight stays on this row
## through the rebuild that the clear triggers, so the next Down moves on from it.
var _chosen_row := {}
## The group rows the user folded, by group id (T-162): a rebuild draws each group folded or unfolded as it was left.
var _collapsed := {}
## Test seam: the height below which groups start folded.
var fold_below_px := FOLD_BELOW_PX
var _low := false
## The row under the pointer and the selected one: their eyes and chevrons are drawn (T-349).
var _hovered: TreeItem
var _pointer_at := Vector2.INF
var _place_rows: Array[Dictionary] = []
var _findings := {}  # object id -> sentence
## True when the last press on the tree was a click, not a key (T-162): the next item_selected is then the pointer's choice.
var _pointer_choice := false
var _opacity_slider: HSlider
var _opacity_readout: Label
var _imagery_opacity_row: HBoxContainer
var _imagery_opacity_slider: HSlider
var _imagery_opacity_readout: Label
## The imagery source the imagery opacity slider shows, "" while none is selected (T-259).
var _imagery_opacity_source := ""
var _imagery_opacity_timer: Timer
## Test seam: how long the imagery opacity slider rests before it sends its value, in seconds.
var imagery_opacity_delay_s := IMAGERY_OPACITY_DELAY_S
var _menu: PopupMenu
var _field: TerrainField
## source_id -> {"kind": String, "phase": "call" or "listing", "before": int, "waited": float}: the shown changes not settled yet.
var _pending: Dictionary = {}
## The context sources whose eye waits for the backend's reply: no second request goes out until it returns (T-155 decision 2).
var _context_eye_pending: Dictionary = {}
var _menu_source_id := ""
## Counts each right click on a source row; an answer read for an earlier click is dropped (T-156 B1, D6).
var _menu_request := 0
## The eye icons drawn dimmed, by icon name and colour: a disabled eye is tinted once per colour, not on every row.
var _dimmed_icons: Dictionary = {}
var _swatches: Dictionary = {}
## The status-bar sentence this panel set, while it is still the one on the bar ("" otherwise).
var _status_text := ""
## The message of the last `backend_error`, quoted when a shown change fails.
var _last_error := ""
## Whether a rebuild is already queued for the end of this frame (see [method _queue_rebuild]).
var _rebuild_queued := false
## The junctions' rows (T-188): `{id, text, flagged, tooltip}` each, in the order the Junctions addon gives them.
var _junction_rows: Array[Dictionary] = []
## The place labels without a place (F407): `{id, text, tooltip}` each, as the Labels addon gives them.
var _label_rows: Array[Dictionary] = []
## T-264: the name a junction leg's design is listed by ("Turnout 1 · diverging"), by its design id.
var _leg_names := {}
var _corridor_stale := ""
var _dxf_files := DxfFiles.new()
## The width column 1 has now: the widest word a row of this rebuild shows there.
var _word_px := 0
## Test seam: how long a shown change may wait for its listing, in seconds.
var pending_timeout_s := PENDING_TIMEOUT_S


func _ready() -> void:
	size_flags_horizontal = Control.SIZE_EXPAND_FILL
	size_flags_vertical = Control.SIZE_EXPAND_FILL
	add_theme_constant_override(&"separation", SEPARATION_PX)

	_hint = StateNote.new(StateNote.EMPTY, tr("Nothing to show yet. Open a COYPU run, or import terrain and imagery with Import… on the Project tab."))
	_hint.name = "Hint"
	add_child(_hint)

	_tree = Tree.new()
	_tree.name = "Tree"
	_tree.hide_root = true
	_tree.hide_folding = true
	# Column 0 holds the name and truncates first; column 1 holds only the word "unavailable", which never truncates (fix round 1, item 8).
	_tree.columns = 2
	_tree.set_column_expand(0, true)
	_tree.set_column_clip_content(0, true)
	_tree.set_column_expand(1, false)
	_tree.select_mode = Tree.SELECT_ROW
	_tree.allow_rmb_select = true
	_tree.focus_mode = Control.FOCUS_ALL
	_tree.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_tree.custom_minimum_size = Vector2(0.0, TREE_MIN_HEIGHT_PX)
	_tree.button_clicked.connect(_on_button_clicked)
	_tree.item_mouse_selected.connect(_on_item_mouse_selected)
	# The keys of the focused tree (T-162): Up and Down select (item_selected), Space toggles a row's eye, Left and Right fold and unfold.
	_tree.item_selected.connect(_on_item_keyboard_selected)
	_tree.item_activated.connect(_on_item_activated)
	_tree.gui_input.connect(_on_tree_key_input)
	_tree.gui_input.connect(func(event: InputEvent) -> void:
		if event is InputEventMouseMotion:
			_pointer_at = (event as InputEventMouseMotion).position
			_hover(_tree.get_item_at_position(_pointer_at)))
	_tree.mouse_exited.connect(func() -> void:
		_pointer_at = Vector2.INF
		_hover(null))
	_tree.resized.connect(func() -> void:
		if _is_low() != _low:
			_queue_rebuild())
	add_child(_tree)
	# The tree's scroll bars are internal children and take no focus of their own (F63): only the tree is in the Tab order.
	for child: Node in _tree.get_children(true):
		if child is Control:
			(child as Control).focus_mode = Control.FOCUS_NONE

	_add_opacity_row()
	_add_imagery_opacity_row()

	_menu = PopupMenu.new()
	_menu.name = "ContextMenu"
	_menu.add_item(tr("Remove from project…"), 0)
	_menu.id_pressed.connect(_on_menu_id_pressed)
	add_child(_menu)

	EventBus.layers_changed.connect(_queue_rebuild)
	EventBus.layers_changed.connect(_sync_opacity_slider)
	EventBus.alignments_changed.connect(_queue_rebuild)
	EventBus.source_list_changed.connect(_queue_rebuild)
	EventBus.selection_changed.connect(_on_selection_changed)
	EventBus.project_changed.connect(_on_project_changed)
	EventBus.terrain_listed.connect(_on_terrain_listed)
	EventBus.backend_error.connect(_on_backend_error)
	EventBus.status_message.connect(_on_status_message)
	_dxf_files.changed.connect(_queue_rebuild)
	add_child(_dxf_files)
	set_process(false)
	_rebuild()


## The references of the project (T-312): the rows of linked sources show their state, and the menu leads to the References window.
func bind_references(references: ReferenceStore) -> void:
	_dxf_files.use_references(references)


## The states of the DXF sources' files (T-283).
func dxf_files() -> DxfFiles:
	return _dxf_files


## The theme's colours and fonts are read at a rebuild, so a theme change (a preset switch) draws the tree again (T-142).
func _notification(what: int) -> void:
	if what == NOTIFICATION_THEME_CHANGED:
		_queue_rebuild()


## The terrain opacity slider, below the tree (T-144 B). It writes the Terrain layer's opacity, and takes the keyboard focus for Tab (T-162).
## The user's choice is kept by [UiShell], which listens to this slider.
func opacity_slider() -> HSlider:
	return _opacity_slider


func _add_opacity_row() -> void:
	var row := HBoxContainer.new()
	row.name = "TerrainOpacityRow"
	# Gaps between the label, the slider and the readout, so the knob never covers a word in either preset (T-144 B review item 6).
	row.add_theme_constant_override(&"separation", OPACITY_GAP_PX)
	add_child(row)
	var label := Label.new()
	label.name = "TerrainOpacityLabel"
	label.text = tr("Terrain opacity")
	row.add_child(label)
	_opacity_slider = HSlider.new()
	_opacity_slider.name = "TerrainOpacity"
	_opacity_slider.min_value = 0.0
	_opacity_slider.max_value = 100.0
	_opacity_slider.step = OPACITY_STEP_PERCENT
	_opacity_slider.focus_mode = Control.FOCUS_ALL
	_opacity_slider.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_opacity_slider.tooltip_text = tr("Terrain opacity")
	_opacity_slider.value_changed.connect(_on_opacity_slider_changed)
	row.add_child(_opacity_slider)
	_opacity_readout = Label.new()
	_opacity_readout.name = "TerrainOpacityValue"
	# The readout is as wide as its widest text, "100 %", so the slider does not move as the value changes.
	_opacity_readout.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	row.add_child(_opacity_readout)
	# Measured once in the tree, so the panel's theme font is the one that sets the width.
	_opacity_readout.text = OPACITY_WIDEST_TEXT
	_opacity_readout.custom_minimum_size.x = _opacity_readout.get_combined_minimum_size().x
	_sync_opacity_slider()


## The slider's value is a percentage of the layer's opacity. Writing the layer reports a change, which sets the slider back without a signal.
func _on_opacity_slider_changed(percent: float) -> void:
	Session.layers().set_opacity(TerrainField.LAYER_ID, percent / 100.0)
	_opacity_readout.text = tr("%s %%") % Fmt.count(roundi(percent))


## Shows the Terrain layer's opacity on the slider, whoever changed it (the slider, the restore at start, a test).
func _sync_opacity_slider() -> void:
	var percent := roundf(Session.layers().opacity(TerrainField.LAYER_ID) * 100.0)
	_opacity_slider.set_value_no_signal(percent)
	_opacity_readout.text = tr("%s %%") % Fmt.count(roundi(percent))


## The selected imagery source's opacity slider (T-259), 0 to 100 %, and a photogrammetric mesh's (T-319). It is shown only while such a row is selected, and it sends
## the value with [method Session.update_source] once it rests for [member imagery_opacity_delay_s]; the backend composes the drape again.
func imagery_opacity_slider() -> HSlider:
	return _imagery_opacity_slider


## The imagery source the imagery opacity slider is for, "" while it is hidden (T-259).
func imagery_opacity_source() -> String:
	return _imagery_opacity_source


func _add_imagery_opacity_row() -> void:
	_imagery_opacity_row = HBoxContainer.new()
	_imagery_opacity_row.name = "ImageryOpacityRow"
	_imagery_opacity_row.add_theme_constant_override(&"separation", OPACITY_GAP_PX)
	_imagery_opacity_row.visible = false
	add_child(_imagery_opacity_row)
	var label := Label.new()
	label.name = "ImageryOpacityLabel"
	label.text = tr("Imagery opacity")
	_imagery_opacity_row.add_child(label)
	_imagery_opacity_slider = HSlider.new()
	_imagery_opacity_slider.name = "ImageryOpacity"
	_imagery_opacity_slider.min_value = 0.0
	_imagery_opacity_slider.max_value = 100.0
	_imagery_opacity_slider.step = OPACITY_STEP_PERCENT
	_imagery_opacity_slider.focus_mode = Control.FOCUS_ALL
	_imagery_opacity_slider.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_imagery_opacity_slider.value_changed.connect(_on_imagery_opacity_changed)
	_imagery_opacity_row.add_child(_imagery_opacity_slider)
	_imagery_opacity_readout = Label.new()
	_imagery_opacity_readout.name = "ImageryOpacityValue"
	_imagery_opacity_readout.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	_imagery_opacity_row.add_child(_imagery_opacity_readout)
	_imagery_opacity_readout.text = OPACITY_WIDEST_TEXT
	_imagery_opacity_readout.custom_minimum_size.x = _imagery_opacity_readout.get_combined_minimum_size().x
	_imagery_opacity_timer = Timer.new()
	_imagery_opacity_timer.name = "ImageryOpacityDelay"
	_imagery_opacity_timer.one_shot = true
	_imagery_opacity_timer.timeout.connect(commit_imagery_opacity)
	add_child(_imagery_opacity_timer)


## The opacity the backend gave an imagery source, in percent: an overlay's default comes with the summary, and none means opaque.
static func opacity_percent(source: Dictionary) -> float:
	var opacity: Variant = source.get("opacity")
	if opacity == null:
		return OPAQUE_PERCENT
	return roundf(clampf(float(opacity), 0.0, 1.0) * 100.0)


## Shows the slider for the selected imagery source, with its stored opacity, or hides it. A value the user is still moving is kept.
func _sync_imagery_opacity() -> void:
	var selection := Session.selection()
	var source := {}
	if selection.kind() == SelectionState.KIND_SOURCE:
		source = _source_by_id(selection.id())
	var kind := String(source.get("kind", ""))
	var is_mesh := kind == "reality_mesh"
	var usable := (kind == "imagery" or is_mesh) and bool(source.get("available", true))
	var source_id := String(source.get("id", "")) if usable else ""
	if source_id != _imagery_opacity_source:
		_imagery_opacity_timer.stop()
	elif not _imagery_opacity_timer.is_stopped():
		return
	_imagery_opacity_source = source_id
	_imagery_opacity_row.visible = usable
	if not usable:
		return
	var percent := opacity_percent(source)
	_imagery_opacity_slider.set_value_no_signal(percent)
	_imagery_opacity_readout.text = tr("%s %%") % Fmt.count(roundi(percent))
	(_imagery_opacity_row.get_node("ImageryOpacityLabel") as Label).text = tr("Mesh opacity") if is_mesh else tr("Imagery opacity")
	var tip := tr("How opaque '%s' is drawn; less shows the design inside it") if is_mesh else tr("How opaque '%s' is drawn over the imagery beneath it")
	_imagery_opacity_slider.tooltip_text = tip % String(source.get("name", ""))


func _on_imagery_opacity_changed(percent: float) -> void:
	_imagery_opacity_readout.text = tr("%s %%") % Fmt.count(roundi(percent))
	if _imagery_opacity_source.is_empty():
		return
	_imagery_opacity_timer.start(maxf(imagery_opacity_delay_s, 0.001))


## Coroutine. Sends the slider's value as the shown imagery source's `opacity` (T-259), unless it is what the source already has. A refused
## change says so on the status bar, and the slider goes back to the stored value.
func commit_imagery_opacity() -> void:
	_imagery_opacity_timer.stop()
	var source_id := _imagery_opacity_source
	var source := _source_by_id(source_id)
	if source_id.is_empty() or source.is_empty():
		return
	var percent := _imagery_opacity_slider.value
	if is_equal_approx(percent, opacity_percent(source)):
		return
	var updated: Variant = await Session.update_source(source_id, {"opacity": percent / 100.0})
	if updated == null:
		EventBus.status_message.emit(tr("The opacity could not be changed. Try again."))
	_queue_rebuild()


func tree() -> Tree:
	return _tree


## Adds an addon's own controls under the tree (T-314: how the scans are drawn). The addon shows and hides them.
func add_controls(controls: Control) -> void:
	add_child(controls)
	move_child(controls, _tree.get_index() + 1)


func hint_label() -> StateNote:
	return _hint


func context_menu() -> PopupMenu:
	return _menu


## Draws the tree again at the end of the frame, once however many triggers arrive meanwhile. A rebuild clears the tree, which the
## Tree refuses while it is in its own mouse-selection signal, so every trigger (a click included) goes through this (T-142).
func _queue_rebuild() -> void:
	if _rebuild_queued:
		return
	_rebuild_queued = true
	_run_queued_rebuild.call_deferred()


func _run_queued_rebuild() -> void:
	_rebuild_queued = false
	_rebuild()


func _on_project_changed() -> void:
	_pending.clear()
	_settled()


## The terrain field whose listings the eyes wait for (T-142). Null unbinds it: the eyes then wait only for the timeout.
func bind_terrain_field(field: TerrainField) -> void:
	_field = field


## Whether a shown change of this source is not settled yet: the call is in flight, or the terrain has not listed the new
## revision.
func is_pending(source_id: String) -> bool:
	return _pending.has(source_id)


## The row of `row_kind` for `id` (a group's layer id, an alignment's or a source's id), or null when there is none.
func row(row_kind: StringName, id: String) -> TreeItem:
	var root := _tree.get_root()
	if root == null:
		return null
	return _find_row(root, row_kind, id)


func _find_row(item: TreeItem, row_kind: StringName, id: String) -> TreeItem:
	var meta := _meta(item)
	if meta.get("kind", &"") == row_kind and String(meta.get("id", "")) == id:
		return item
	for child: TreeItem in item.get_children():
		var found := _find_row(child, row_kind, id)
		if found != null:
			return found
	return null


## What a click on a row's eye does: a group's eye toggles its layer; a source's eye asks the backend to show or hide it, and
## waits for the terrain to list the new revision. A blocked eye does nothing.
func press_eye(item: TreeItem) -> void:
	var meta := _meta(item)
	var row_id := String(meta.get("id", ""))
	match meta.get("kind", &""):
		ROW_LAYER:
			var layers := Session.layers()
			if row_id == STRUCTURES_GROUP:
				var on := not _structures_shown()
				for place_row: Dictionary in _place_rows:
					var layer_id := String(place_row.get("layer", ""))
					layers.set_visible(layer_id, on)
					if on and layer_id.begins_with(OBJECT_KIND_PREFIX):
						layers.set_visible(OBJECTS_GROUP, true)
				return
			layers.set_visible(row_id, not layers.is_visible(row_id))
		ROW_SOURCE:
			await _toggle_source(row_id)
		ROW_BASEMAP_LAYER:
			await _toggle_basemap_layer(row_id, String(meta.get("layer", "")))


## The rows that stand for one thing, for the command field (T-352): `{name, where, kind, id}`, with the group as the place.
func findable() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	var root := _tree.get_root()
	for group: TreeItem in root.get_children() if root != null else []:
		_collect(group, group.get_text(0), out)
	return out


func _collect(item: TreeItem, group: String, out: Array[Dictionary]) -> void:
	for child in item.get_children():
		var meta := _meta(child)
		if [ROW_ALIGNMENT, ROW_SOURCE, ROW_JUNCTION, ROW_LABEL, ROW_PLACE].has(meta.get("kind", &"")):
			out.append({"name": child.get_text(0), "where": group, "kind": meta["kind"], "id": String(meta.get("id", ""))})
		_collect(child, group, out)


## Selects the row of `id` as a click does, unfolds its group and brings it into sight.
func choose(row_kind: StringName, id: String) -> void:
	var item := row(row_kind, id)
	if item == null:
		return
	var outer := item.get_parent()
	while outer != null:
		outer.collapsed = false
		outer = outer.get_parent()
	select_row(item)
	_tree.scroll_to_item(item, true)


## What a left click on a row does: an alignment or a source becomes the selection, and a group clears it.
func select_row(item: TreeItem) -> void:
	var meta := _meta(item)
	var row_id := String(meta.get("id", ""))
	match meta.get("kind", &""):
		ROW_ALIGNMENT:
			Session.selection().select(SelectionState.KIND_ALIGNMENT, row_id)
		ROW_SOURCE:
			Session.selection().select(SelectionState.KIND_SOURCE, row_id)
		ROW_JUNCTION:
			Session.selection().select(SelectionState.KIND_JUNCTION, row_id)
		ROW_LABEL:
			Session.selection().select(SelectionState.KIND_LABEL, row_id)
		ROW_PLACE:
			Session.selection().select(meta["select"], row_id)
		_:
			Session.selection().clear()


## What a right click on a row does: a source row opens the context menu at `at`, once the backend has said what the menu may do (T-156 B1):
## the source's detail and its last change report are read here, not per frame. Any other row opens nothing.
func open_context_menu(item: TreeItem, at: Vector2) -> void:
	var meta := _meta(item)
	if meta.get("kind", &"") != ROW_SOURCE:
		return
	var source_id := String(meta.get("id", ""))
	var source := _source_by_id(source_id)
	if source.is_empty():
		return
	_menu_request += 1
	var request := _menu_request
	var detail: Dictionary = await Session.fetch_source_detail(source_id)
	var changes: Dictionary = await Session.fetch_source_changes(source_id)
	# A later right click took over the menu while these reads were pending: this answer is stale and is dropped (T-156 B1, D6).
	if request != _menu_request:
		return
	# The source is set together with the items it belongs to, so every action of the menu acts on the source it lists.
	_menu_source_id = source_id
	_fill_menu(source, detail, changes)
	_menu.position = Vector2i(at)
	_menu.popup()


## The context menu's items for `source` (T-156 B1, B2): "Re-import…" for a terrain or a context source, file or online (an online source is
## fetched again, after its confirmation), "Changes…" (disabled when no report exists), and for a context source "Hidden objects…" (disabled
## while it hides no object). "Remove from project…" is always first.
func _fill_menu(source: Dictionary, detail: Dictionary, changes: Dictionary) -> void:
	var kind := String(source.get("kind", ""))
	var source_id := String(source.get("id", ""))
	_menu.clear()
	_menu.add_item(tr("Remove from project…"), REMOVE_ID)
	if kind != "imagery" and not detail.is_empty():
		_menu.add_item(tr("Re-import…"), REIMPORT_ID)
	if String(source.get("format_id", "")) == DxfFiles.FORMAT_ID and not detail.is_empty():
		_menu.add_item(tr("Refresh from the file"), REFRESH_ID)
		_menu.set_item_disabled(_menu.get_item_index(REFRESH_ID), not _dxf_files.can_refresh(source_id))
		if _dxf_files.state(source_id) == DxfFiles.UNKNOWN:
			_menu.set_item_tooltip(_menu.get_item_index(REFRESH_ID), tr("The project file keeps the name of the drawing, not its folder. Use Re-import… and choose the file."))
		if kind == "basemap":
			_menu.add_item(tr("Make a design from a line…"), LINE_DESIGN_ID)
			_menu.add_item(tr("Move by points…"), MOVE_ID)
			_menu.set_item_disabled(_menu.get_item_index(MOVE_ID), not _dxf_files.can_refresh(source_id))
	if _dxf_files.has_reference(source_id):
		_menu.add_item(tr("References…"), REFERENCE_ID)
	_menu.add_item(tr("Changes…"), CHANGES_ID)
	_menu.set_item_disabled(_menu.get_item_index(CHANGES_ID), changes.is_empty())
	if CONTEXT_KINDS.has(kind):
		_menu.add_item(tr("Hidden objects…"), HIDDEN_ID)
		_menu.set_item_disabled(_menu.get_item_index(HIDDEN_ID), _hidden_count(source_id) == 0)


## How many objects of the source the user hides (T-156 B1), from the cached overrides.
func _hidden_count(source_id: String) -> int:
	var count := 0
	for entry: Dictionary in Session.overrides_of_source(source_id):
		if bool(entry.get("hidden", false)):
			count += 1
	return count


func _toggle_source(source_id: String) -> void:
	var source := _source_by_id(source_id)
	# An unavailable source has no data to show or hide: its eye does nothing (T-156 B2).
	if source.is_empty() or not bool(source.get("available", true)):
		return
	var kind := String(source.get("kind", ""))
	if CONTEXT_KINDS.has(kind) or kind == CLOUDS_GROUP:
		await _toggle_context_source(source)
		return
	if _eye_blocked(kind):
		return
	var before_shown := bool(source.get("shown", true))
	_pending[source_id] = {"kind": kind, "phase": "call", "before": _revision_of(kind), "waited": 0.0}
	set_process(true)
	_last_error = ""
	_queue_rebuild()
	var updated: Variant = await Session.update_source(source_id, {"shown": not before_shown})
	if updated == null:
		_pending.erase(source_id)
		_settled()
		EventBus.status_message.emit(_failure_sentence(String(source.get("name", ""))))
		return
	if not _pending.has(source_id):
		# The project changed while the call was in flight, which cleared the entry: nothing is left to wait for.
		_settled()
		return
	if bool((updated as Dictionary).get("shown", before_shown)) == before_shown:
		# The flag did not change, so the backend built no new terrain: there is no revision to wait for.
		_pending.erase(source_id)
		_settled()
		return
	_pending[source_id]["phase"] = "listing"
	_settled()


## A context source's eye (T-155): the backend's `shown` flag is set, and the context field lists again from the source change. No
## terrain listing is waited for, because a context source does not move the terrain revision. While the reply is pending the eye is
## disabled and dimmed, as a blocked terrain eye is, and it returns to its state with the reply.
func _toggle_context_source(source: Dictionary) -> void:
	var source_id := String(source.get("id", ""))
	if _context_eye_pending.has(source_id):
		return
	_context_eye_pending[source_id] = true
	var before_shown := bool(source.get("shown", true))
	_last_error = ""
	_queue_rebuild()
	var updated: Variant = await Session.update_source(source_id, {"shown": not before_shown})
	_context_eye_pending.erase(source_id)
	if updated == null:
		EventBus.status_message.emit(_failure_sentence(String(source.get("name", ""))))
	_queue_rebuild()


## The terrain field listed: a pending change of that kind settles once its revision differs from the one it started from. An entry
## whose call is still in flight is left alone: its revision is not the one the change makes.
func _on_terrain_listed(terrain_revision: int, imagery_revision: int) -> void:
	var settled := false
	for source_id: Variant in _pending.keys():
		var entry: Dictionary = _pending[source_id]
		if String(entry["phase"]) != "listing":
			continue
		var listed := terrain_revision if String(entry["kind"]) == "terrain" else imagery_revision
		if listed != int(entry["before"]):
			_pending.erase(source_id)
			settled = true
	if settled:
		_settled()


func _process(delta: float) -> void:
	var expired := false
	for source_id: Variant in _pending.keys():
		var entry: Dictionary = _pending[source_id]
		entry["waited"] = float(entry["waited"]) + delta
		if float(entry["waited"]) >= pending_timeout_s:
			_pending.erase(source_id)
			expired = true
	if expired:
		_settled()


## After a pending change ends (or one of several): the eyes of the settled kind come back, the status line names the kind still
## waiting for its listing, or clears when it was this panel's, and the tree is drawn again.
func _settled() -> void:
	var waiting := _listing_kind()
	if waiting.is_empty():
		_clear_status()
	else:
		_show_status(String(updating_text().get(waiting, "")))
	set_process(not _pending.is_empty())
	_queue_rebuild()


## The kind of the first change whose listing it waits for ("" when none does).
func _listing_kind() -> String:
	for source_id: Variant in _pending.keys():
		var entry: Dictionary = _pending[source_id]
		if String(entry["phase"]) == "listing":
			return String(entry["kind"])
	return ""


func _show_status(text: String) -> void:
	if text.is_empty():
		return
	_status_text = text
	EventBus.status_message.emit(text)


func _clear_status() -> void:
	if _status_text.is_empty():
		return
	_status_text = ""
	EventBus.status_message.emit("")


func _on_status_message(text: String) -> void:
	if text != _status_text:
		_status_text = ""


func _on_backend_error(_code: String, message: String) -> void:
	_last_error = message


func _failure_sentence(source_name: String) -> String:
	if _last_error.is_empty():
		return tr("Could not change “%s”. Try again.") % source_name
	return tr("Could not change “%s”: %s") % [source_name, _last_error]


## The revision the eyes of `kind` start from, read from the bound terrain field (-1 unbound).
func _revision_of(kind: String) -> int:
	if not is_instance_valid(_field):
		return -1
	return _field.imagery_revision() if kind == "imagery" else _field.revision()


## Whether a source eye of `kind` is blocked: one of that kind has a change not settled yet (T-142).
func _eye_blocked(kind: String) -> bool:
	for source_id: Variant in _pending.keys():
		if String(_pending[source_id]["kind"]) == kind:
			return true
	return false


func _on_button_clicked(item: TreeItem, _column: int, button_id: int, mouse_button_index: int) -> void:
	if mouse_button_index != MOUSE_BUTTON_LEFT:
		return
	match button_id:
		EYE_BUTTON_ID:
			press_eye(item)
		FINDINGS_BUTTON_ID:
			findings_requested.emit(String(_meta(item).get("id", "")))
		FOLD_BUTTON_ID:
			_set_collapsed(item, not item.collapsed)


## A left click selects the row (a group clears); a right click selects it too, then a source row opens the context menu. The highlight
## is drawn again at the selection after the click, so the Tree's own highlight of the clicked row never stays.
func _on_item_mouse_selected(at: Vector2, mouse_button_index: int) -> void:
	var item := _tree.get_item_at_position(at)
	if item == null:
		return
	if mouse_button_index == MOUSE_BUTTON_LEFT:
		select_row(item)
	elif mouse_button_index == MOUSE_BUTTON_RIGHT:
		select_row(item)
		open_context_menu(item, _tree.get_screen_position() + at)
	_queue_rebuild()


## A row chosen by the keyboard (Up or Down, T-162): it becomes the selection as a click makes it, and the Inspector follows.
func _on_item_keyboard_selected() -> void:
	var item := _tree.get_selected()
	if item == null or _syncing_selection:
		return
	var pointer := _pointer_choice
	_pointer_choice = false
	select_row(item)
	# A click keeps its old meaning: a layer or group row clears the highlight. Only a key's choice keeps it, so the next Down moves on (T-162).
	# It is set after the selection, which clears it for a group row.
	_chosen_row = {} if pointer else _meta(item).duplicate()
	_queue_rebuild()


## The Session selection changed. A selection cleared by another control (the view, a removal) ends the key's choice of a row too, so no
## stale highlight stays on a group (T-162).
func _on_selection_changed() -> void:
	if Session.selection().kind() == SelectionState.KIND_NONE:
		_chosen_row = {}
	_queue_rebuild()


## Highlights the first row when the Layers region takes the keyboard focus with no row highlighted (T-162). The highlight is a choice of
## the keys, so the next Down moves on from it. The Session selection and the Inspector do not change.
func highlight_entry() -> void:
	if _tree.get_selected() != null:
		return
	var root := _tree.get_root()
	var first := root.get_first_child() if root != null else null
	if first == null:
		return
	_chosen_row = _meta(first).duplicate()
	_syncing_selection = true
	_tree.set_selected(first, 0)
	_syncing_selection = false
	_draw_buttons(first)


## Enter, or a double-click, on a row (T-162): an alignment flies the camera to its start. A source row does nothing yet: the backend will
## give a source its extent.
func _on_item_activated() -> void:
	var meta := _meta(_tree.get_selected())
	if meta.get("kind", &"") == ROW_ALIGNMENT:
		fly_to_requested.emit(String(meta.get("id", "")))


## The keys of the focused tree (T-162): Space toggles the eye of the selected row, Left and Right fold and unfold it. Enter is not taken
## here, so the tree's own item activation (which nothing connects) is all it does. A key the panel takes is handled, so the shell's gate
## never sees it.
func _on_tree_key_input(event: InputEvent) -> void:
	# The tree's gui_input comes before its item_selected for a click, so a press tells the next choice apart from a key's (T-162).
	if event is InputEventMouseButton:
		_pointer_choice = true
		return
	var key := event as InputEventKey
	if key != null:
		_pointer_choice = false
	if key != null and key.pressed and not key.echo and key.keycode == KEY_ENTER and key.get_modifiers_mask() == KEY_MASK_SHIFT:
		var found := String(_meta(_tree.get_selected()).get("id", ""))
		if _findings.has(found):
			findings_requested.emit(found)
			get_viewport().set_input_as_handled()
		return
	if key == null or not key.pressed or key.echo or key.shift_pressed or key.ctrl_pressed or key.alt_pressed or key.meta_pressed:
		return
	var item := _tree.get_selected()
	match key.keycode:
		KEY_SPACE:
			if item == null:
				return
			press_eye(item)
		KEY_LEFT:
			# Left folds an open group; on a row under a group it selects that group, as a tree does. The arrows never move the focus out of the
			# Layers region (T-162), so the key is taken on every row.
			if item == null:
				return
			if item.get_child_count() > 0 and not item.collapsed:
				_set_collapsed(item, true)
			elif item.get_parent() != null and item.get_parent() != _tree.get_root():
				_tree.set_selected(item.get_parent(), 0)
		KEY_RIGHT:
			if item != null and item.collapsed:
				_set_collapsed(item, false)
		_:
			return
	get_viewport().set_input_as_handled()


## Folds or unfolds a group, and keeps the state by group id for the next rebuild (T-162).
func _set_collapsed(item: TreeItem, collapsed: bool) -> void:
	item.collapsed = collapsed
	_collapsed[String(_meta(item).get("id", ""))] = collapsed
	_queue_rebuild()  # the chevron turns


func _on_menu_id_pressed(id: int) -> void:
	match id:
		REMOVE_ID:
			remove_requested.emit(_menu_source_id)
		REIMPORT_ID:
			reimport_requested.emit(_menu_source_id)
		REFERENCE_ID:
			reference_requested.emit(_menu_source_id)
		CHANGES_ID:
			changes_requested.emit(_menu_source_id)
		HIDDEN_ID:
			hidden_objects_requested.emit(_menu_source_id)
		LINE_DESIGN_ID:
			line_design_requested.emit(_menu_source_id)
		MOVE_ID:
			move_drawing_requested.emit(_menu_source_id)
		REFRESH_ID:
			_dxf_files.refresh(_menu_source_id)


## Draws the tree again from the layers, the alignments, the sources, the selection and the pending changes. The scroll
## position and the selected row are kept.
func _rebuild() -> void:
	if _tree == null:
		return
	var scroll := _vertical_scroll()
	var scroll_at := scroll.value if scroll != null else 0.0
	_hovered = null
	_low = _is_low()
	_tree.clear()
	# The word column takes its width only while an unavailable row is drawn (T-156 B2, fix round 2, S1): a rebuild gives the columns back, so
	# after the last unavailable source is repaired the rows look as they did before any source was unavailable.
	_tree.set_column_expand(0, true)
	_word_px = 0
	_tree.set_column_custom_minimum_width(1, _word_px)
	var root := _tree.create_item()
	var alignments := Session.alignments()
	var sources := Session.sources()
	for group_id: String in GROUP_ORDER:
		# The base-map group is drawn only while a base map is in the project (T-183, Part C): its layer is defined at start.
		if group_id == BASEMAP_GROUP_ID and not _has_source_of_kind(sources, BASEMAP_GROUP_ID):
			continue
		# The Road group likewise only while the project has a trolleybus or road alignment (T-265), so a rail project lists no empty group.
		if group_id == ROAD_GROUP and not alignments.any(is_road_alignment):
			continue
		var layer := _context_layer_of(group_id, sources) if CONTEXT_KINDS.has(group_id) else _layer_of(group_id)
		if group_id == STRUCTURES_GROUP:
			layer = {"layer_id": group_id, "visible": _structures_shown()} if not _place_rows.is_empty() else {}
		if not layer.is_empty():
			_add_group(root, layer, alignments, sources)
	# A name takes the word column's width too where its row has no word, or one unavailable source would cut every name short.
	var item := root.get_next_in_tree()
	while item != null:
		item.set_expand_right(0, item.get_text(1).is_empty())
		item = item.get_next_in_tree()
	_hint.visible = alignments.is_empty() and sources.is_empty()
	_sync_selection_highlight()
	_sync_imagery_opacity()
	# Godot keeps the value across a same-frame clear() today; these lines guard a later change.
	if scroll != null:
		scroll.value = scroll_at
	if _pointer_at != Vector2.INF:
		_hover_at_pointer.call_deferred()


## A method, not a lambda: the engine drops its deferred call when the panel is freed before it.
func _hover_at_pointer() -> void:
	_hover(_tree.get_item_at_position(_pointer_at) if _pointer_at != Vector2.INF else null)


## The tree's vertical scroll bar. Godot keeps it as an internal child and exposes no accessor, so the rebuild reads and sets
## its value directly, to keep the scroll position.
func _vertical_scroll() -> VScrollBar:
	for child: Node in _tree.get_children(true):
		if child is VScrollBar:
			return child
	return null


func _add_group(root: TreeItem, layer: Dictionary, alignments: Array[Dictionary], sources: Array[Dictionary]) -> void:
	var group_id := String(layer.get("layer_id", ""))
	var shown := bool(layer.get("visible", true))
	var group := _tree.create_item(root)
	group.set_text(0, layer_title(group_id, String(layer.get("name", group_id))))
	group.set_metadata(0, {"kind": ROW_LAYER, "id": group_id})
	group.set_selectable(0, true)
	if group_tooltips().has(group_id):
		group.set_tooltip_text(0, String(group_tooltips()[group_id]))
	if has_theme_font(GROUP_FONT_TOKEN, &"LayersPanel"):
		group.set_custom_font(0, get_theme_font(GROUP_FONT_TOKEN, &"LayersPanel"))
	_add_eye(group, shown, false)
	_fill_group(group, group_id, shown, alignments, sources)
	if group.get_child_count() > 0:
		group.collapsed = bool(_collapsed.get(group_id, _starts_folded(group_id)))
		var chevron := Ribbon.load_icon(ICON_FOLDED if group.collapsed else ICON_UNFOLDED)
		group.add_button(0, chevron, FOLD_BUTTON_ID, false, tr("Unfold") if group.collapsed else tr("Fold"))
		_draw_buttons(group)


## Whether the group is folded while the user has not folded or unfolded it: in a low panel, unless the selection is in it.
func _starts_folded(group_id: String) -> bool:
	if not _low or not FOLDED_WHEN_LOW.has(group_id):
		return false
	var selection := Session.selection()
	if selection.kind() == SelectionState.KIND_LABEL:
		return group_id != LABELS_GROUP
	return selection.kind() != SelectionState.KIND_SOURCE or String(_source_by_id(selection.id()).get("kind", "")) != group_id


func _is_low() -> bool:
	return _tree.size.y < fold_below_px


func _structures_shown() -> bool:
	return _place_rows.all(_is_place_shown)


static func _is_place_shown(place_row: Dictionary) -> bool:
	var layer_id := String(place_row.get("layer", ""))
	return Session.layers().is_visible(layer_id) and (not layer_id.begins_with(OBJECT_KIND_PREFIX) or Session.layers().is_visible(OBJECTS_GROUP))


func _fill_group(group: TreeItem, group_id: String, shown: bool, alignments: Array[Dictionary], sources: Array[Dictionary]) -> void:
	if group_id == "track" or group_id == ROAD_GROUP:
		for alignment: Dictionary in alignments:
			if is_road_alignment(alignment) == (group_id == ROAD_GROUP):
				_add_alignment(group, alignment, not shown)
		return
	if group_id == STRUCTURES_GROUP:
		for place_row: Dictionary in _place_rows:
			_add_place(group, place_row)
		return
	if group_id == JUNCTIONS_GROUP:
		for junction_row: Dictionary in _junction_rows:
			_add_junction(group, junction_row, not shown)
		return
	if group_id == OBJECTS_GROUP or group_id == CORRIDOR_GROUP or group_id == LABELS_GROUP:
		var prefix: String = {OBJECTS_GROUP: OBJECT_KIND_PREFIX, CORRIDOR_GROUP: CORRIDOR_CODE_PREFIX, LABELS_GROUP: LABEL_CATEGORY_PREFIX}[group_id]
		if group_id == CORRIDOR_GROUP and not _corridor_stale.is_empty():
			_badge(group, _corridor_stale)
		for kind_layer: Dictionary in Session.layers().layers():
			if String(kind_layer.get("layer_id", "")).begins_with(prefix):
				_add_kind_layer(group, kind_layer, not shown)
		if group_id == LABELS_GROUP:
			for label_row: Dictionary in _label_rows:
				_add_label(group, label_row)
		return
	for source: Dictionary in sources:
		if String(source.get("kind", "")) == group_id:
			_add_source(group, source, not shown)
	if group_id == CLOUDS_GROUP:
		# A class is switched for every scan at once, so its row stands below the scan only when there is just one.
		var scan := group.get_child(0) if group.get_child_count() == 1 else group
		for class_layer: Dictionary in Session.layers().layers():
			if String(class_layer.get("layer_id", "")).begins_with(CLOUD_CLASS_PREFIX):
				_add_kind_layer(scan, class_layer, not shown)
				var row_item := scan.get_child(scan.get_child_count() - 1)
				row_item.set_tooltip_text(0, row_item.get_text(0))


## One kind of placed object under the Objects group (T-193): its own eye, which hides that kind only.
func _add_kind_layer(group: TreeItem, layer: Dictionary, group_hidden: bool) -> void:
	var layer_id := String(layer.get("layer_id", ""))
	var shown := bool(layer.get("visible", true))
	var item := _tree.create_item(group)
	item.set_text(0, layer_title(layer_id, String(layer.get("name", layer_id))))
	item.set_metadata(0, {"kind": ROW_LAYER, "id": layer_id})
	item.set_selectable(0, true)
	_add_eye(item, shown, false)
	if group_hidden or not shown:
		item.set_custom_color(0, _colour(&"dimmed"))


## Marks the corridor's group stale (T-180): `reason` is the tooltip of its warning badge; empty clears the badge.
func set_corridor_stale(reason: String) -> void:
	if reason == _corridor_stale:
		return
	_corridor_stale = reason
	_queue_rebuild()


func corridor_stale() -> String:
	return _corridor_stale


func _badge(item: TreeItem, reason: String, button_id := REASON_BUTTON_ID) -> void:
	var icon := Ribbon.load_icon(ICON_WARNING)
	if icon != null:
		item.add_button(0, icon, button_id, false, reason)
		item.set_button_color(0, item.get_button_count(0) - 1, _colour(&"warning"))
	if button_id == REASON_BUTTON_ID:
		item.set_tooltip_text(0, reason)


## What the checks found (T-349): object id -> sentence. The row of such an object has the warning sign.
func set_findings(findings: Dictionary) -> void:
	if findings == _findings:
		return
	_findings = findings.duplicate()
	_queue_rebuild()


func _sign_findings(item: TreeItem) -> void:
	var sentence := String(_findings.get(String(_meta(item).get("id", "")), ""))
	if not sentence.is_empty():
		_badge(item, sentence, FINDINGS_BUTTON_ID)


## Selects what the structures' row named `text` stands for; false when there is none (T-350, the captures).
func select_place(text: String) -> bool:
	for row: Dictionary in _place_rows:
		if String(row.get("text", "")).begins_with(text):
			Session.selection().select(StringName(row["select"]), String(row["id"]))
			return true
	return false


## The structures, platforms and crossings (T-349), each `{id, select, layer, text, tooltip}`; `select` is the kind a click selects it as.
func set_place_rows(rows: Array[Dictionary]) -> void:
	if rows == _place_rows:
		return
	_place_rows = rows.duplicate(true)
	_queue_rebuild()


func _add_place(group: TreeItem, place_row: Dictionary) -> void:
	var item := _tree.create_item(group)
	DataText.set_cell(item, 0, String(place_row.get("text", "")))
	item.set_metadata(0, {"kind": ROW_PLACE, "id": String(place_row.get("id", "")), "select": place_row.get("select", &"")})
	item.set_selectable(0, true)
	item.set_tooltip_text(0, String(place_row.get("tooltip", "")))
	_sign_findings(item)
	if not _is_place_shown(place_row):
		item.set_custom_color(0, _colour(&"dimmed"))


## The junctions' rows (T-188): each `{id, text, flagged, tooltip}`. The panel draws them under the Junctions group.
func set_junction_rows(rows: Array[Dictionary]) -> void:
	_junction_rows = rows.duplicate(true)
	_queue_rebuild()


## The place labels the view cannot show (F407), each `{id, text, tooltip}`: a row under the Labels group is the one place to find them.
func set_label_rows(rows: Array[Dictionary]) -> void:
	if rows == _label_rows:
		return
	_label_rows = rows.duplicate(true)
	_queue_rebuild()


func _add_label(group: TreeItem, label_row: Dictionary) -> void:
	var item := _tree.create_item(group)
	DataText.set_cell(item, 0, String(label_row.get("text", "")))
	item.set_metadata(0, {"kind": ROW_LABEL, "id": String(label_row.get("id", ""))})
	item.set_selectable(0, true)
	_badge(item, String(label_row.get("tooltip", "")))


func junction_rows() -> Array[Dictionary]:
	return _junction_rows.duplicate(true)


## The names the junction legs' designs are listed by (T-264), by design id; a design not in it keeps its own name.
func set_leg_names(names: Dictionary) -> void:
	if names == _leg_names:
		return
	_leg_names = names.duplicate()
	_queue_rebuild()


## One placed junction under the Junctions group (T-188): a click selects it; a flagged one has the warning icon and colour, and its
## tooltip says why.
func _add_junction(group: TreeItem, junction_row: Dictionary, group_hidden: bool) -> void:
	var item := _tree.create_item(group)
	DataText.set_cell(item, 0, String(junction_row.get("text", "")))
	item.set_metadata(0, {"kind": ROW_JUNCTION, "id": String(junction_row.get("id", ""))})
	item.set_selectable(0, true)
	item.set_tooltip_text(0, String(junction_row.get("tooltip", "")))
	if bool(junction_row.get("flagged", false)):
		_badge(item, String(junction_row.get("tooltip", "")))
	else:
		_sign_findings(item)
	if group_hidden:
		item.set_custom_color(0, _colour(&"dimmed"))


## Whether `alignment` (a [method Session.alignments] entry) is drawn as a road: a trolleybus or road alignment (T-265).
static func is_road_alignment(alignment: Dictionary) -> bool:
	var mode := String(alignment.get("mode", ""))
	return mode == "trolleybus" or mode == "road_service"


func _add_alignment(group: TreeItem, alignment: Dictionary, group_hidden: bool) -> void:
	var item := _tree.create_item(group)
	var alignment_name := String(alignment.get("name", "")).strip_edges()
	var text := alignment_name if not alignment_name.is_empty() else tr("Unnamed alignment")
	# A design shares its import's name, so its row carries a tag (T-199 item 17); the name itself stays as the user gave it.
	if bool(alignment.get("design", false)):
		text = tr("%s, design") % text
	var leg_name := String(_leg_names.get(String(alignment.get("alignment_id", "")), ""))
	if not leg_name.is_empty():
		text = leg_name  # T-264: a junction's leg, by its junction and role
	DataText.set_cell(item, 0, text)
	item.set_metadata(0, {"kind": ROW_ALIGNMENT, "id": String(alignment.get("alignment_id", ""))})
	item.set_selectable(0, true)
	var span := tr("%s – %s · %s m") % [
		Fmt.station(float(alignment.get("station_start", 0.0))),
		Fmt.station(float(alignment.get("station_end", 0.0))),
		Fmt.number(float(alignment.get("length", 0.0)), 2),
	]
	# Every alignment is drawn, a rail one as a track and a street as a road (T-265): no row is dimmed for being after the first.
	item.set_tooltip_text(0, "\n".join([text, span]))
	_sign_findings(item)
	if group_hidden:
		item.set_custom_color(0, _colour(&"dimmed"))


func _add_source(group: TreeItem, source: Dictionary, group_hidden: bool) -> void:
	var item := _tree.create_item(group)
	var source_id := String(source.get("id", ""))
	var kind := String(source.get("kind", ""))
	var shown := bool(source.get("shown", true))
	var available := bool(source.get("available", true))
	var context := CONTEXT_KINDS.has(kind)
	var text := String(source.get("name", ""))
	# An unavailable source shows the word in place of its feature count, in column 1, so the name is the part that truncates (fix round 1).
	if not available:
		item.set_text(1, tr("unavailable"))
		item.set_custom_color(1, _colour(&"dimmed"))
		_widen_word_column(_unavailable_word_width())
	elif not DxfFiles.word(_dxf_files.state(source_id)).is_empty():
		var word := DxfFiles.word(_dxf_files.state(source_id))
		item.set_text(1, word)
		item.set_custom_color(1, _colour(&"warning"))
		item.set_tooltip_text(1, _dxf_files.tooltip_of(source_id))
		_widen_word_column(_word_width(word))
	if context and available:
		text = tr("%s · %s") % [text, _feature_count_text(int(source.get("object_count", 0)))]
	elif bool(source.get("surface_model", false)):
		text += tr(" · surface model")
	DataText.set_cell(item, 0, text)
	item.set_metadata(0, {"kind": ROW_SOURCE, "id": source_id})
	item.set_selectable(0, true)
	# An unavailable source has no data to show or hide, so its eye is disabled (T-156 B2, F60).
	_add_eye(item, shown, _eye_blocked(kind) or _context_eye_pending.has(source_id) or not available)
	if kind == "basemap" and available:
		_add_basemap_layers(item, source_id, source)
	item.set_tooltip_text(0, _source_tooltip(source))
	# The word carries the same tooltip as the name, so the reason shows wherever the row is pointed at (T-156 B2, fix round 2, S9).
	if not available:
		item.set_tooltip_text(1, _source_tooltip(source))
	# Greyed in the preset's secondary text, as a hidden row is, when its group is hidden, it is hidden itself, or it is unavailable.
	if group_hidden or not shown or not available:
		item.set_custom_color(0, _colour(&"dimmed"))


## One child row per DXF layer of a base-map source (T-183, Part C): its name and feature count, its DXF colour, and an eye that is open
## unless the layer is in the source's `hidden_layers`.
func _add_basemap_layers(item: TreeItem, source_id: String, source: Dictionary) -> void:
	var hidden: Array = source.get("hidden_layers", [])
	for layer: Dictionary in source.get("layers", []):
		var layer_name := String(layer.get("name", ""))
		var child := _tree.create_item(item)
		var is_hidden := hidden.has(layer_name)
		DataText.set_cell(child, 0, tr("%s · %s") % [layer_name, _feature_count_text(int(layer.get("count", 0)))])
		child.set_metadata(0, {"kind": ROW_BASEMAP_LAYER, "id": source_id, "layer": layer_name})
		child.set_selectable(0, false)
		# The name is in the theme's text colour, so it reads on either preset; the DXF colour is the swatch before it.
		if is_hidden:
			child.set_custom_color(0, _colour(&"dimmed"))
		child.set_icon(0, _swatch(_dxf_colour(layer.get("colour"))))
		_add_eye(child, not is_hidden, false, tr("Show or hide this DXF layer"))


## A square swatch of `colour`, SWATCH_PX pixels, with a one-pixel border in the theme's outline colour. Cached per colour,
## so a redraw of the tree does not make a new texture for each row.
func _swatch(colour: Color) -> Texture2D:
	var key := colour.to_html(true) + _colour(&"swatch_outline").to_html(true)
	if _swatches.has(key):
		return _swatches[key]
	var outline := _colour(&"swatch_outline")
	var image := Image.create(SWATCH_PX, SWATCH_PX, false, Image.FORMAT_RGBA8)
	for y in SWATCH_PX:
		for x in SWATCH_PX:
			var border := x == 0 or y == 0 or x == SWATCH_PX - 1 or y == SWATCH_PX - 1
			image.set_pixel(x, y, outline if border else colour)
	var texture := ImageTexture.create_from_image(image)
	_swatches[key] = texture
	return texture


## A DXF colour as the backend sends it: three bytes, red, green and blue.
static func _dxf_colour(value: Variant) -> Color:
	var rgb: Array = value if value is Array else []
	if rgb.size() < 3:
		return Color.WHITE
	return Color(float(rgb[0]) / 255.0, float(rgb[1]) / 255.0, float(rgb[2]) / 255.0)


## A DXF layer's eye (T-183, Part C): the layer joins or leaves the source's `hidden_layers`, and `source.update` sets the new list. The
## eye is shown with the answer, so a refused change leaves it as it was.
func _toggle_basemap_layer(source_id: String, layer_name: String) -> void:
	var source := _source_by_id(source_id)
	if source.is_empty():
		return
	var hidden: Array = (source.get("hidden_layers", []) as Array).duplicate()
	if hidden.has(layer_name):
		hidden.erase(layer_name)
	else:
		hidden.append(layer_name)
	var updated: Variant = await Session.update_source(source_id, {"hidden_layers": hidden})
	if updated == null:
		EventBus.status_message.emit(tr("The layer could not be shown or hidden. Try again."))
	_queue_rebuild()


## A source's tooltip, one item per line: its name; the feature count of a context source, which the row text may cut short;
## "Surface model" for a surface model; the resolution of a terrain source; the snapshot line of a provider source ("OSM data of 2026-12-06,
## fetched at 14:03 UTC", T-156 B2); the hidden sentence of its kind when it is hidden; and, when it is unavailable, the backend's reason
## (T-156 B2), or the sentence about its files when the reason is not known.
func _source_tooltip(source: Dictionary) -> String:
	var kind := String(source.get("kind", ""))
	var lines := PackedStringArray([String(source.get("name", ""))])
	if CONTEXT_KINDS.has(kind):
		lines.append(_feature_count_text(int(source.get("object_count", 0))))
	if bool(source.get("surface_model", false)):
		lines.append(tr("Surface model"))
	var resolution: Variant = source.get("resolution_m")
	if kind == "terrain" and resolution != null:
		lines.append(tr("Resolution %s m") % Fmt.number(float(resolution), 2))
	var snapshot := Session.snapshot_date_text(source)
	if not snapshot.is_empty():
		lines.append(tr("%s (%s)") % [snapshot, Session.snapshot_time_text(source)])
	if not bool(source.get("shown", true)):
		lines.append(String(hidden_tooltips().get(kind, "Hidden")))
	if not bool(source.get("available", true)):
		var reason: Variant = source.get("unavailable_reason")
		lines.append(String(reason) if reason is String and not String(reason).is_empty() else tr("Its files are not in this project file. Import it again to use it."))
	elif not _dxf_files.tooltip_of(String(source.get("id", ""))).is_empty():
		lines.append(_dxf_files.tooltip_of(String(source.get("id", ""))))
	return "\n".join(lines)


## A context kind's group row, shown when the project holds a source of that kind (T-150 C), with the visibility of its layer (T-155).
## Empty for any other id, and for a kind with no source.
func _has_source_of_kind(sources: Array[Dictionary], kind: String) -> bool:
	for source: Dictionary in sources:
		if String(source.get("kind", "")) == kind:
			return true
	return false


func _context_layer_of(group_id: String, sources: Array[Dictionary]) -> Dictionary:
	if not CONTEXT_KINDS.has(group_id):
		return {}
	for source: Dictionary in sources:
		if String(source.get("kind", "")) == group_id:
			return {"layer_id": group_id, "name": String(context_titles()[group_id]), "visible": Session.layers().is_visible(group_id)}
	return {}


## A feature count, singular for one feature: "1 feature", "3 features".
func _feature_count_text(features: int) -> String:
	return tr_n("%s feature", "%s features", features) % Fmt.count(features)


## The eye of a row: the open or closed icon for `shown`, in the tree's text colour when enabled. A disabled eye draws its icon
## dimmed, because the Tree draws a disabled button in its own colour whatever the button colour is. A disabled eye shows
## `tooltip` when one is given, and otherwise the Hide or Show text.
func _add_eye(item: TreeItem, shown: bool, disabled: bool, tooltip: String = "") -> void:
	var icon_name := ICON_OPEN if shown else ICON_CLOSED
	var hint := tooltip if not tooltip.is_empty() else (tr("Hide") if shown else tr("Show"))
	if disabled:
		item.add_button(0, _dimmed_icon(icon_name, _colour(&"dimmed")), EYE_BUTTON_ID, true, hint)
		return
	item.add_button(0, Ribbon.load_icon(icon_name), EYE_BUTTON_ID, false, hint)
	item.set_meta(&"shown", shown)
	_draw_buttons(item)


func _hover(item: TreeItem) -> void:
	if item == _hovered:
		return
	var before := _hovered
	_hovered = item
	for one: TreeItem in [before, item]:
		if is_instance_valid(one):
			_draw_buttons(one)


## The eye of a shown row and the chevron of an unfolded group are drawn only under the pointer and on the selected row (T-349); they can be
## pressed all the time.
func _draw_buttons(item: TreeItem) -> void:
	var ink := _tree.get_theme_color(&"font_color")
	var active := item == _hovered or item == _tree.get_selected()
	for index in item.get_button_count(0):
		var id := item.get_button_id(0, index)
		if item.is_button_disabled(0, index) or id != EYE_BUTTON_ID and id != FOLD_BUTTON_ID:
			continue
		var quiet := not item.collapsed if id == FOLD_BUTTON_ID else bool(item.get_meta(&"shown", true))
		item.set_button_color(0, index, Color(ink, 0.0) if quiet and not active else ink)


## The icon `icon_name` drawn in `colour`, tinted once per icon and colour and kept: a preset switch brings a new colour, and so
## a new entry. Null when the icon is missing, so the row has no icon.
func _dimmed_icon(icon_name: String, colour: Color) -> Texture2D:
	var key := "%s/%s" % [icon_name, colour.to_html()]
	if not _dimmed_icons.has(key):
		var icon := Ribbon.load_icon(icon_name)
		if icon == null:
			return null
		_dimmed_icons[key] = _tinted(icon, colour)
	return _dimmed_icons[key]


## A copy of `icon` with its colour replaced by `tint`, and its alpha kept, so the shape is the same.
func _tinted(icon: Texture2D, tint: Color) -> Texture2D:
	var image := icon.get_image()
	for y in image.get_height():
		for x in image.get_width():
			image.set_pixel(x, y, Color(tint.r, tint.g, tint.b, image.get_pixel(x, y).a))
	return ImageTexture.create_from_image(image)


func _sync_selection_highlight() -> void:
	var selection := Session.selection()
	var target: TreeItem = null
	if selection.kind() == SelectionState.KIND_ALIGNMENT:
		target = row(ROW_ALIGNMENT, selection.id())
	elif selection.kind() == SelectionState.KIND_SOURCE:
		target = row(ROW_SOURCE, selection.id())
	elif selection.kind() == SelectionState.KIND_JUNCTION:
		target = row(ROW_JUNCTION, selection.id())
	elif selection.kind() == SelectionState.KIND_LABEL:
		target = row(ROW_LABEL, selection.id())
	elif selection.kind() == SelectionState.KIND_STRUCTURE or selection.kind() == SelectionState.KIND_OBJECT:
		target = row(ROW_PLACE, selection.id())
	elif not _chosen_row.is_empty():
		target = row(StringName(_chosen_row.get("kind", &"")), String(_chosen_row.get("id", "")))
	# Tree.set_selected emits item_selected, which is for the user's choice (T-162): this change is the panel's own.
	_syncing_selection = true
	if target == null:
		_tree.deselect_all()
	else:
		_tree.set_selected(target, 0)
		_draw_buttons(target)
	_syncing_selection = false


## The width column 1 needs for the word "unavailable" in the tree's font, with the row's padding (fix round 1, item 8). A column that does not
## expand keeps at least this width, so the word is never cut short and the name in column 0 takes the truncation.
func _unavailable_word_width() -> int:
	return _word_width(tr("unavailable"))


func _widen_word_column(width: int) -> void:
	_word_px = maxi(_word_px, width)
	_tree.set_column_custom_minimum_width(1, _word_px)


func _word_width(word: String) -> int:
	var font := _tree.get_theme_font(&"font")
	var font_size := _tree.get_theme_font_size(&"font_size")
	return ceili(font.get_string_size(word, HORIZONTAL_ALIGNMENT_LEFT, -1.0, font_size).x) + UNAVAILABLE_WORD_PAD_PX


func _colour(token: StringName) -> Color:
	if has_theme_color(token, &"LayersPanel"):
		return get_theme_color(token, &"LayersPanel")
	return FALLBACK_COLOURS[token]


func _meta(item: TreeItem) -> Dictionary:
	if item == null:
		return {}
	var meta: Variant = item.get_metadata(0)
	return meta if meta is Dictionary else {}


func _layer_of(layer_id: String) -> Dictionary:
	for layer: Dictionary in Session.layers().layers():
		if String(layer.get("layer_id", "")) == layer_id:
			return layer
	return {}


func _source_by_id(source_id: String) -> Dictionary:
	for source: Dictionary in Session.sources():
		if String(source.get("id", "")) == source_id:
			return source
	return {}
