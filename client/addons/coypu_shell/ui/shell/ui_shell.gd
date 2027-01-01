class_name UiShell
extends Control
## The application frame (T-140): the ribbon, three dock slots (layers left, inspector right, timeline at the
## bottom), a status bar, a floating layer and the 3D view area. It owns each [DockPanel] and the [Ribbon]
## exactly once and moves them between the dock slots and the floating layer when the interface style changes:
## [method Node.reparent] keeps the same instances alive, so a scroll position, a selected row or a typed
## value survives the switch and nothing is rebuilt (no scene reload).
##
## The 3D world lives in [method world_root], a [SubViewport] inside a [SubViewportContainer]. In the
## Engineering style the container is the area left between the docks; in the Sandbox style it fills the window
## and the panels float over it. Placement is one function, [method _relayout], which sets every rectangle.
##
## Panel *contents* belong to later tasks (layers T-142, inspector T-143); here the layers and inspector slots hold a
## placeholder that says what the panel will show. The bottom slot's Timeline tab holds the timeline bar (T-141), and the shell
## routes the transport keys to the bound [PlaybackController] under the same gate as the File shortcuts. The one feature this
## task ships is "Export corridor envelope...". Preferences live in [UserSettings] (`user://settings.cfg`); [method apply_preset]
## on its own changes nothing on disk, so the capture driver can pose the shell without touching the user's choices.

signal preset_changed(id: StringName)
## The user changed the render settings (anti-aliasing or TAA, T-144 A): the scene applies them to its 3D viewport at once.
signal render_changed()
## The Settings dialog's sun time was chosen (T-234): the composition root sets the project's sun.utc.
signal sun_time_chosen(utc: String)
## The user changed a Diagnostics limit (T-144 C): the scene reapplies the diagnostics at once.
signal diagnostics_changed()
## The user picked a run on the timeline's run picker (T-146 D): the scene binds the playback to it.
signal run_chosen(run_id: String)
## The page shown in the 3D view's place changed (T-221 A): `id` is a page of [method add_view_page], or [constant WORLD_PAGE].
signal view_page_changed(id: StringName)

## The group of the shell: a placement card finds the free area of the 3D view through it (T-199 item 19).
const UI_SHELL_GROUP := &"ui_shell"
const PANEL_LAYERS := &"layers"
const PANEL_INSPECTOR := &"inspector"
const PANEL_TIMELINE := &"timeline"

const DOCK_LEFT_W := 280.0
const DOCK_RIGHT_W := 320.0
const DOCK_BOTTOM_H := 170.0
## The bottom slot's height with the Profile tab selected (T-137 B), in both presets; the Timeline keeps its own height.
const PROFILE_H := 264.0
## The smallest 3D view and Profile slot of a docked window (T-199 item 14): the Profile slot gives way to the view above this height.
const VIEW_MIN_H := 240.0
const PROFILE_MIN_H := 200.0
## The timeline pill's height when floating (T-141): the transport row and the scrub row need more than the 56 px pill the
## placeholder had. The pill keeps its corner radius, half of [constant FLOAT_PILL_H].
const TIMELINE_PILL_H := 126.0
const FLOAT_CARD_W := 300.0
## The floating cards narrow from [constant FLOAT_CARD_W] to this width as the window narrows from [constant FLOAT_CARD_WIDE_WINDOW_W] to
## [constant FLOAT_CARD_MIN_WINDOW_W] (T-141): at 1280 px the timeline pill keeps the room its transport row needs between the cards.
const FLOAT_CARD_NARROW_W := 260.0
const FLOAT_CARD_MIN_WINDOW_W := 1280.0
const FLOAT_CARD_WIDE_WINDOW_W := 1440.0
const FLOAT_MARGIN := 12.0
const FLOAT_PILL_H := 56.0
const PILL_RADIUS_PX := 28
## The bottom slot's tabs (T-137 B): the names [method select_bottom_tab] takes.
const BOTTOM_TAB_TIMELINE := &"timeline"
const BOTTOM_TAB_PROFILE := &"profile"
const BOTTOM_TAB_HISTORY := &"history"
const _BOTTOM_TAB_INDEX := {BOTTOM_TAB_TIMELINE: 0, BOTTOM_TAB_PROFILE: 1, BOTTOM_TAB_HISTORY: 2}
## The space the bottom tabs take around their page, in pixels, docked and floating: the tab bar sits in the same margin as
## the page. The floating pill is 56 px high, so its margin is smaller.
const _BOTTOM_MARGIN_PX := 8
const TAB_HEAD_GAP_PX := 8.0  # between the tabs and the controls of the chosen one (T-359)
const STATUS_GAP_PX := 18
const _PILL_TABS_MARGIN_PX := 4
## The transport actions the keys ask for (T-141), and the PlaybackController call each one makes.
const TRANSPORT_TOGGLE := &"toggle"
const TRANSPORT_STEP_BACK := &"step_back"
const TRANSPORT_STEP_FORWARD := &"step_forward"
const TRANSPORT_JUMP_BACK := &"jump_back"
const TRANSPORT_JUMP_FORWARD := &"jump_forward"
const TRANSPORT_PREVIOUS_STOP := &"previous_stop"
const TRANSPORT_NEXT_STOP := &"next_stop"
const TRANSPORT_START := &"start"
const TRANSPORT_END := &"end"
const TRANSPORT_SLOWER := &"slower"
const TRANSPORT_FASTER := &"faster"
## The history actions of the Ctrl+Z, Ctrl+Y and Ctrl+Shift+Z shortcuts (T-166 B1).
const HISTORY_UNDO := &"undo"
const HISTORY_REDO := &"redo"
## The distance a Shift+arrow key steps, in seconds; a plain arrow steps by [constant STEP_S].
const STEP_S := 1.0
const JUMP_S := 10.0
## The characters `[` and `]` (T-141): matched on the character typed, so an AltGr layout (Czech) still reaches them.
const UNICODE_BRACKET_LEFT := 91
const UNICODE_BRACKET_RIGHT := 93
## The input action of each transport key (T-162): rebindable in `project.godot`, with today's keys as the defaults. Each maps to the
## transport action above. The steps and the stops repeat while the key is held; the others do not.
const TRANSPORT_ACTIONS := {
	&"transport_toggle": TRANSPORT_TOGGLE,
	&"transport_step_back": TRANSPORT_STEP_BACK,
	&"transport_step_forward": TRANSPORT_STEP_FORWARD,
	&"transport_jump_back": TRANSPORT_JUMP_BACK,
	&"transport_jump_forward": TRANSPORT_JUMP_FORWARD,
	&"transport_stop_previous": TRANSPORT_PREVIOUS_STOP,
	&"transport_stop_next": TRANSPORT_NEXT_STOP,
	&"transport_start": TRANSPORT_START,
	&"transport_end": TRANSPORT_END,
	&"transport_rate_down": TRANSPORT_SLOWER,
	&"transport_rate_up": TRANSPORT_FASTER,
}
const _REPEATING_TRANSPORT_ACTIONS: Array[StringName] = [
	&"transport_step_back", &"transport_step_forward", &"transport_jump_back", &"transport_jump_forward",
	&"transport_stop_previous", &"transport_stop_next",
]
## The focus regions (T-162), in F6 order: the view, Layers, the Inspector, and the bottom dock's current tab.
const REGION_VIEW := &"view"
const REGION_LAYERS := &"layers"
const REGION_INSPECTOR := &"inspector"
const REGION_BOTTOM := &"bottom"
## The issue list (T-190): a region of its own while it is shown, after the bottom dock.
const REGION_ISSUES := &"issues"
const REGION_CORNER := &"map"  # the map's card (T-328)
const REGION_CORNER_ORDER := 7
const REGION_SAVE := &"save"  # the notice of a failed save (T-354), a stop of F6 while it shows
const REGION_START := &"start"  # the start card (T-306): no control to focus, so no stop of F6, while it is hidden
## The 3D view as a page of [method show_view_page] (T-221 A).
const WORLD_PAGE := &"world"
const PANEL_ISSUES := &"issues"
## The issue list's share of the right column, docked and floating (T-190): enough for six issues, the details and the
## tabs of the check report at 1280 x 800 (T-289, T-293).
const ISSUES_DOCK_SHARE := 0.68
## The same share while the panel shows the check report (T-293): a table needs more rows than half the column gives it.
const REPORT_DOCK_SHARE := 0.76
## Set on a control whose mouse click must not move the focus off the view (T-162): the transport buttons and the scrub. A click on one
## while the view has the focus leaves the view focused, so the arrow keys still step the run.
const KEEPS_VIEW_FOCUS_META := &"keeps_view_focus"

## The File-group shortcuts (T-145 B): the input action each takes, and the command it runs.
const FILE_SHORTCUTS := {
	ProjectFiles.SHORTCUT_NEW: Ribbon.CMD_FILE_NEW,
	ProjectFiles.SHORTCUT_OPEN: Ribbon.CMD_FILE_OPEN,
	ProjectFiles.SHORTCUT_SAVE: Ribbon.CMD_FILE_SAVE,
	ProjectFiles.SHORTCUT_SAVE_AS: Ribbon.CMD_FILE_SAVE_AS,
}

## The keyboard shortcut of the Data sources popover (T-142, F62): the Sources button's tooltip ends with it.
const DATA_SOURCES_SHORTCUT_TEXT := "Ctrl+Shift+D"

const DATA_POPOVER_SIZE := Vector2i(480, 300)
## The popover is as tall as its entries (T-135 Part C review), never taller than this share of the window; past that
## its list scrolls. The list is at least [constant POPOVER_LIST_MIN_PX] tall.
const POPOVER_MAX_HEIGHT_FRACTION := 0.8
const POPOVER_LIST_MIN_PX := 160.0
const POPOVER_PADDING_PX := 12.0
## The width the popover's text wraps at: the popover less its padding and the scroll bar.
const POPOVER_WRAP_PX := 440
const ATTRIBUTION_JOIN := " · "
const UNKNOWN_LICENCE := "unknown"
## The swatch before a terrain entry's heading: its colour is the source boundaries overlay's colour for the source.
const SWATCH_PX := 12
const SWATCH_GAP_PX := 6
## The order of the popover's entries by kind (S4): the terrain's and imagery's first, then the context kinds. Within a kind the entries
## sort by name, case-insensitively. Only the popover sorts: `Session.data_sources()` keeps its own order.
const POPOVER_KIND_ORDER := ["terrain", "imagery", "buildings", "vegetation", "water", "models", "pointcloud", "reality_mesh"]
## The heading of each entry of the popover, by the kind of source: the terrain's and imagery's, and the context kinds' (T-155 Part C).
static func kind_titles() -> Dictionary:
	return {"terrain": TranslationServer.translate("Terrain"), "imagery": TranslationServer.translate("Imagery"), "buildings": TranslationServer.translate("Buildings"),
		"vegetation": TranslationServer.translate("Vegetation"), "water": TranslationServer.translate("Water"),
		"models": TranslationServer.translate("Models"), "pointcloud": TranslationServer.translate("Point cloud"),
		"reality_mesh": TranslationServer.translate("Photogrammetric mesh")}
## The seam of the popover's link buttons (T-155 Part C): a press hands its URL to this Callable when one is set, else to
## `OS.shell_open`. A test sets it, so no browser opens. Nothing in the application sets it.
static var open_url_seam := Callable()
## The attribution button is as wide as its text plus this padding, within [constant ATTRIBUTION_MIN_PX] and
## [constant ATTRIBUTION_MAX_SHARE] of the status bar, so the status message keeps the rest of the bar.
const ATTRIBUTION_PAD_PX := 8.0
const ATTRIBUTION_MIN_PX := 120.0
const ATTRIBUTION_MAX_SHARE := 0.4
## A press on the attribution button within this many milliseconds of the popover hiding is the press that dismissed
## it (the popover's light-dismiss hides it on the mouse press), so it does not reopen the popover.
const REOPEN_GUARD_MSEC := 200

@onready var _view_container: SubViewportContainer = %ViewContainer
@onready var _sub_viewport: SubViewport = %SubViewport
@onready var _chrome: Control = %Chrome
@onready var _ribbon_slot: Control = %RibbonSlot
@onready var _left_slot: Control = %LeftSlot
@onready var _right_slot: Control = %RightSlot
@onready var _bottom_slot: Control = %BottomSlot
@onready var _status_bar: PanelContainer = %StatusBar
@onready var _floating_layer: Control = %FloatingLayer
@onready var _segments: HBoxContainer = $Chrome/StatusBar/Segments

var _preset: UiPreset
var _opacity := 1.0
# T-362: the colours, apart from the panels' place. No theme is the preset's own.
var _theme_choice := &""
var _accent: StringName = CoypuLook.ACCENTS[0]
var _chart_colours: StringName = CoypuLook.PALETTES[0]
var _settings := UserSettings.new()
var _chrome_visible := true
var _relayout_queued := false
var _overlay: Control

var _ribbon: Ribbon
var _panels := {}                  # panel id -> DockPanel
var _side_cards := SideCards.new()  # the other addons' cards beside the Layers and the Inspector panels (T-214 B, contract 10)
var _bottom_tabs: TabContainer     # the timeline panel's body: Timeline and Profile (T-137 B)
var _profile_h := PROFILE_H        # the Profile tab's height; taller while a design is edited (T-175)
var _added_bottom_tabs := {}       # tab name -> its index, of the tabs an addon added (T-295)
var _added_heights := {}           # tab index -> [height, largest share of the window], of an added tab that wants its own (T-311)
var _timeline_bar: TimelineBar     # the Timeline tab's content (T-141)
var _profile_panel: ProfilePanel
var _history_panel: HistoryPanel   # the History tab (T-182)
var _command_field: CommandField
## The id of the track the view shows, for a kilometre typed in the command field: `() -> String`, set by the composition root.
var shown_track := Callable()
var _playback: PlaybackController  # the bound transport: the bar, the Profile tab and the keys all drive it (T-141)
var _camera_manager: CameraManager
## The keyboard focus regions (T-162), the 1 px outline of the focused region, and the status bar's "View" indicator.
var _focus: FocusRegions
var _focus_outline: Control
var _more_tabs: MenuButton         # the tabs there is no room for (T-351)
var _tab_row_queued := false

var _status_backend: Label
var _status_project: Label
var _status_crs: Label
## The active variant, after the alignment (T-182); a click opens the Variants dialog.
var _status_variant: Button
var _status_train: Button
var _status_issues: Button
var _status_message: Label
var _status_sources: Button
var _data_popover: PopupPanel
var _popover_entries: VBoxContainer
var _popover_request := 0
var _popover_close: Button
var _popover_column: VBoxContainer
var _popover_scroll: ScrollContainer
var _popover_hidden_msec := -REOPEN_GUARD_MSEC  # Time.get_ticks_msec() when the popover last hid
## Test seam: the window height the popover is capped against. Zero (the default) uses the viewport's height.
var popover_window_height := 0.0

var _export_dialog: EnvelopeExportDialog
var _import_dialog: ImportDialog
## The IFC group's two entries (T-227): the export dialog, and the import of IFC alignments with its change report.
var _ifc_export_dialog: IfcExportDialog
var _gltf_export_dialog: GltfExportDialog
var _setting_out_dialog: SettingOutExportDialog
var _ifc_import: IfcAlignmentImport
var _settings_dialog: SettingsDialog
var _settings_project := ""  # the project the settings were opened in
var _diagnostics_legend: DiagnosticsLegend  # the Diagnostics card over the 3D view's lower-left corner (T-144 C)
var _save_notice: SaveNotice
var _start_page: StartPage  # the card shown while no project is open (T-306)
var _legend_on := false  # whether the Diagnostics state wants the legend; a page in the view's place hides it (T-221 A)
var _view_pages := {}  # page id -> Control: the pages that take the 3D view's place (T-221 A)
var _shown_page: StringName = WORLD_PAGE
var _drawn_mode := "heavy_rail"  # the mode of the drawn alignment, whose limits Settings marks as in use (T-144 C)
var _project_files: ProjectFiles
var _run_compute: RunCompute          # the Run tab's Compute runs (T-170 B2)
var _run_compute_dialog: RunComputeDialog  # its dialog (T-255)
var _layers_panel: LayersPanel        # the Layers dock's content (T-142)
## The save of the terrain opacity after the last change (T-144 B review item 6): one timer, 0.5 s.
var _opacity_save_timer: Timer
const OPACITY_SAVE_DELAY_S := 0.5
var _inspector_panel: InspectorPanel  # the Inspector dock's content (T-143)
var _findings: FindingsSection  # the checks' findings under it (T-350)
var _checks: ChecksSession  # the checks' results, packs and run (T-190)
var _issues_panel: DockPanel  # the issue list's panel: docked under the Inspector, or a floating card (T-190)
var _issue_list: IssueList
var _check_report: CheckReportView  # the check report beside the issue list (T-293)
var _remove_dialog: RemoveSourceDialog
## The re-import's change report, the hidden objects and the height override (T-156 B1), and the context field a fly-to selects through.
var _change_report: ChangeReportDialog
var _hidden_dialog: HiddenObjectsDialog
var _height_dialog: ObjectHeightDialog
## The confirmation before an online source is fetched again (T-156 B2).
## What the backend said about a provider's server (T-156 B2, fix round 2): the server it fetches from, the provider the list answered without,
## or no answer at all (the provider list call failed or timed out). See [method _provider_server].
enum ProviderAnswer { SERVER, UNKNOWN_PROVIDER, NO_ANSWER }
var _provider_fetch: ProviderReimportDialog
var _context_field: ContextField
## The Variants, Compare and Stages dialogs (T-182).
var _variants_dialog: VariantsDialog
var _references := ReferencesUi.new()  # T-312: the references: their list, their window, Pack project…, the status bar's notice
var _compare_dialog: CompareDialog
var _stages_dialog: StagesDialog
const REPORT_PIN_S := 5.0
const SELECT_WAIT_S := 10.0
const FOLLOW_ACTION := &"camera_follow_train"
const FOLLOW_FALLBACK_KEY := "F"
## The message of the last `backend_error`, which a refused removal gives the status bar (T-142).
var _last_backend_error := ""
var _window_title := ""
var _seen_owner: Variant           # the focus owner of the last frame that had one; may be freed later (T-162)
var _had_owner := false
## True while a press in a panel moves the focus (T-162): a click on a Layers control is not an entry by the keys, so no row is highlighted.
var _pointer_focus := false


func _ready() -> void:
	add_to_group(UI_SHELL_GROUP)
	DisplayServer.set_system_theme_change_callback(_on_system_theme_changed)
	# A slot clips what it holds to its own rectangle (T-199 item 4): a dock wider than its column never draws into the 3D view.
	for slot: Control in [_left_slot, _right_slot, _bottom_slot]:
		slot.clip_contents = true
	# The view takes the focus (T-162) and keeps it: its neighbours are itself, so the arrow keys step the run and never move the GUI focus.
	_view_container.focus_mode = Control.FOCUS_ALL
	for side: String in ["left", "right", "top", "bottom"]:
		_view_container.set("focus_neighbor_" + side, NodePath("."))
	_build_status_bar()
	_build_data_popover()
	_checks = ChecksSession.new()
	add_child(_checks)
	for changed: Signal in [_checks.changed, _checks.run_changed, EventBus.project_changed]:
		changed.connect(_show_status_issues)
	_ribbon = Ribbon.new()
	_ribbon.name = "Ribbon"
	_ribbon.command_invoked.connect(_on_command)
	_ribbon.view_mode_chosen.connect(_on_view_mode_chosen)
	_ribbon.view_quantity_chosen.connect(_on_view_quantity_chosen)
	_ribbon.view_scale_chosen.connect(_on_view_scale_chosen)
	_ribbon.look_chosen.connect(set_look)
	_ribbon.overlays_chosen.connect(set_show_overlays)
	_ribbon.ground_grid_chosen.connect(set_ground_grid)
	_ribbon.variants_requested.connect(open_variants)
	_ribbon.search_requested.connect(open_command_field)
	_ribbon.set_view_mode(Session.view().mode())
	_ribbon.set_view_diagnostics(Session.view().quantity(), Session.view().scale())
	_ribbon.minimum_size_changed.connect(_queue_relayout)
	_ribbon_slot.add_child(_ribbon)
	_chrome.add_child(_ribbon.view_bar())
	if _ribbon.checks_group() != null:
		_ribbon.checks_group().setup(_checks)
		_ribbon.checks_group().list_requested.connect(toggle_issue_list)

	_panels[PANEL_LAYERS] = DockPanel.create(
		PANEL_LAYERS, tr("Layers"),
		tr("Track, terrain (ČÚZK DMR 5G) and imagery layers will list here, each with a visibility toggle and an opacity slider.")
	)
	_panels[PANEL_INSPECTOR] = DockPanel.create(
		PANEL_INSPECTOR, tr("Inspector"),
		tr("The properties of the selected object, such as an alignment, a station or a vehicle, will show here for review and editing.")
	)
	_panels[PANEL_TIMELINE] = DockPanel.create(PANEL_TIMELINE, tr("Timeline"), "")
	_left_slot.add_child(_panels[PANEL_LAYERS])
	_right_slot.add_child(_panels[PANEL_INSPECTOR])
	_bottom_slot.add_child(_panels[PANEL_TIMELINE])
	_build_bottom_tabs()
	add_child(_references)
	_build_layers_dock()
	_build_inspector_dock()
	_build_issue_list()

	_export_dialog = EnvelopeExportDialog.new()
	_export_dialog.exported.connect(_on_exported)
	add_child(_export_dialog)
	_import_dialog = ImportDialog.new()
	add_child(_import_dialog)
	get_tree().root.files_dropped.connect(open_dropped_files)
	_ifc_export_dialog = IfcExportDialog.new()
	_ifc_export_dialog.exported.connect(func(_result: Dictionary, summary: String) -> void: show_message(summary))
	add_child(_ifc_export_dialog)
	_gltf_export_dialog = GltfExportDialog.new()
	_gltf_export_dialog.exported.connect(func(_result: Dictionary, summary: String) -> void: show_message(summary))
	add_child(_gltf_export_dialog)
	_setting_out_dialog = SettingOutExportDialog.new()
	_setting_out_dialog.exported.connect(func(_result: Dictionary, summary: String) -> void: show_message(summary))
	add_child(_setting_out_dialog)
	_ifc_import = IfcAlignmentImport.new()
	add_child(_ifc_import)
	_remove_dialog = RemoveSourceDialog.new()
	_remove_dialog.removal_confirmed.connect(_on_removal_confirmed)
	add_child(_remove_dialog)
	_change_report = ChangeReportDialog.new()
	_change_report.fly_to_requested.connect(_on_fly_to_requested)
	_change_report.follow_requested.connect(_on_report_follow_requested)
	add_child(_change_report)
	_ifc_import.report_ready.connect(func(source_name: String, report: Dictionary) -> void:
		_show_change_report(source_name, report, [], true))
	_hidden_dialog = HiddenObjectsDialog.new()
	_hidden_dialog.show_again_requested.connect(_on_show_again_requested)
	add_child(_hidden_dialog)
	_height_dialog = ObjectHeightDialog.new()
	_height_dialog.height_confirmed.connect(_on_height_confirmed)
	add_child(_height_dialog)
	_provider_fetch = ProviderReimportDialog.new()
	_provider_fetch.name = "ProviderReimportDialog"
	_provider_fetch.fetch_confirmed.connect(_on_provider_fetch_confirmed)
	_provider_fetch.settings_requested.connect(func() -> void:
		open_settings()
		_settings_dialog.reveal(_settings_dialog.overpass_field()))
	_provider_fetch.retry_requested.connect(_on_reimport_requested)
	add_child(_provider_fetch)
	_variants_dialog = VariantsDialog.new()
	_variants_dialog.compare_requested.connect(open_compare)
	add_child(_variants_dialog)
	_compare_dialog = CompareDialog.new()
	_compare_dialog.fly_to_requested.connect(_on_compare_fly_to)
	add_child(_compare_dialog)
	_stages_dialog = StagesDialog.new()
	_stages_dialog.visibility_changed.connect(_on_stages_dialog_visibility)
	add_child(_stages_dialog)
	_import_dialog.reimported.connect(_on_reimported)
	_import_dialog.new_project_requested.connect(func() -> void:
		_import_dialog.hide()
		_project_files.new_project())
	for stacked: Window in [_import_dialog, _change_report, _hidden_dialog, _height_dialog]:
		stacked.visibility_changed.connect(_on_stacked_window_visibility.bind(stacked))
	_settings_dialog = SettingsDialog.new()
	_settings_dialog.bind_rules_date(_checks)
	_bind_look_rows(_settings_dialog.look_rows())
	_settings_dialog.visibility_changed.connect(_on_settings_visibility_changed)
	_settings_dialog.msaa_selected.connect(_on_settings_msaa_selected)
	_settings_dialog.sun_time_chosen.connect(func(utc: String) -> void: sun_time_chosen.emit(utc))
	_settings_dialog.taa_toggled.connect(_on_settings_taa_toggled)
	_settings_dialog.diagnostics_limit_changed.connect(_on_settings_diagnostics_limit_changed)
	_settings_dialog.overpass_endpoint_changed.connect(_on_settings_overpass_endpoint_changed)
	add_child(_settings_dialog)

	_diagnostics_legend = DiagnosticsLegend.new()
	_diagnostics_legend.name = "DiagnosticsLegend"
	add_child(_diagnostics_legend)

	_project_files = ProjectFiles.new()
	_project_files.setup(self)
	_build_start_page()
	_project_files.settings = _settings
	_project_files.busy_changed.connect(_on_file_busy_changed)
	_references.setup(self)
	_references.changes_requested.connect(_on_changes_requested)
	_run_compute = RunCompute.new()
	_run_compute.setup(_ribbon)
	# T-255: the command opens the compute dialog
	_run_compute_dialog = RunComputeDialog.new()
	add_child(_run_compute_dialog)
	_run_compute_dialog.setup(_run_compute)
	_run_compute.set_dialog(_run_compute_dialog)

	Backend.state_changed.connect(func(_state: Backend.State) -> void: _refresh_status())
	EventBus.project_changed.connect(_refresh_status)
	EventBus.alignments_changed.connect(_refresh_status)
	EventBus.variants_changed.connect(_refresh_status)
	EventBus.project_state_changed.connect(_on_project_state_changed)
	EventBus.project_switched_elsewhere.connect(_on_project_switched_elsewhere)
	EventBus.camera_changed.connect(_on_camera_changed)
	EventBus.view_changed.connect(_on_view_changed)
	EventBus.data_sources_changed.connect(_on_data_sources_changed)
	EventBus.status_message.connect(show_message)
	EventBus.backend_error.connect(_on_backend_error)
	resized.connect(_queue_relayout)
	_side_cards.changed.connect(_relayout)

	_apply_kept_style()
	set_source_boundaries(_settings.terrain_source_boundaries())
	_on_data_sources_changed()
	_on_project_state_changed()
	show_switch_notices()
	_build_focus_model()


## The keyboard focus model (T-162): the four regions, the outline of the focused one, the "View" indicator, the dialogs' return of
## the focus, and the view's focus at startup.
func _build_focus_model() -> void:
	_focus = FocusRegions.new(self)
	_focus.register(REGION_VIEW, _view_container, 0)
	_focus.register(REGION_LAYERS, _panels[PANEL_LAYERS], 1)
	_focus.register(REGION_INSPECTOR, _panels[PANEL_INSPECTOR], 2)
	_focus.register(REGION_BOTTOM, _bottom_tabs, 3)
	_focus.register(REGION_ISSUES, _issues_panel, 4)
	_focus.register(REGION_START, _start_page, 5)
	_focus.register(REGION_SAVE, _save_notice, 6)
	_start_page.visibility_changed.connect(_on_start_page_shown)
	_focus.region_changed.connect(_on_region_changed)

	_focus_outline = Control.new()
	_focus_outline.name = "FocusOutline"
	_focus_outline.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_focus_outline.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	_focus_outline.draw.connect(_draw_focus_outline)
	add_child(_focus_outline)

	for dialog: Window in [_export_dialog, _import_dialog, _settings_dialog, _remove_dialog, _change_report, _hidden_dialog, _height_dialog, _provider_fetch,
			_variants_dialog, _compare_dialog, _stages_dialog, _ifc_export_dialog, _gltf_export_dialog, _setting_out_dialog, _run_compute_dialog,
			_references.panel(), _references.pack_dialog()]:
		dialog.visibility_changed.connect(_on_dialog_visibility_changed.bind(dialog))
	EventBus.project_changed.connect(_on_project_opened_focus)
	_layers_panel.fly_to_requested.connect(_on_layers_fly_to)
	_command_field = CommandField.new()
	_command_field.setup(_ribbon, _layers_panel, _run_stops, _asked_track)
	add_child(_command_field)
	resized.connect(_command_field.close.bind(false))
	_command_field.station_asked.connect(func(_track: String, _at: float) -> void: show_view_page(WORLD_PAGE))
	_command_field.place_asked.connect(func(kind: StringName, _id: String) -> void:
		if kind != LayersPanel.ROW_SOURCE:
			show_view_page(WORLD_PAGE))
	_inspector_panel.view_requested.connect(_focus_view)
	_focus.focus(REGION_VIEW)


## The window has the focus again: another program may have replaced the project's file meanwhile (T-342).
func _notification(what: int) -> void:
	if what == NOTIFICATION_APPLICATION_FOCUS_IN and is_inside_tree() and _project_files != null:
		_project_files.look_at_file()


func _process(_delta: float) -> void:
	if _focus == null:
		return
	# With nothing focused (a field released its focus after Enter, say) the view takes it, unless a dialog or a menu holds the keys (T-162).
	# No owner after a frame with one: when that control was freed (a panel rebuilt its rows) the focus goes back to the region it was in;
	# when it was only released (Enter, Escape) the view takes the keys (T-162).
	var current := get_viewport().gui_get_focus_owner()
	if current != null:
		_seen_owner = current
		_had_owner = true
	elif not _modal_open():
		if _had_owner and not is_instance_valid(_seen_owner):
			var region := _focus.last()
			_focus.focus(region if not region.is_empty() else REGION_VIEW)
		else:
			_focus.focus(REGION_VIEW)
		_had_owner = false
	_focus_outline.queue_redraw()


## A region took the focus (T-162). A focus that the keys moved into Layers highlights the first row, when no row is highlighted; a click does not.
func _on_region_changed(region: StringName) -> void:
	if region == REGION_LAYERS and not _pointer_focus:
		_layers_panel.highlight_entry()
	_focus_outline.queue_redraw()


## The 1 px outline of the focused region (T-162). It is inset by half a pixel so all four edges show, and its corners follow the panel's
## corner radius (the view's are square).
func _draw_focus_outline() -> void:
	var region := _focus.current()
	var region_root := _focus.root(region)
	if region_root == null or not region_root.is_visible_in_tree():
		return
	var rect := region_root.get_global_rect()
	rect.position -= _focus_outline.get_global_position()
	rect = rect.grow(-0.5)
	var style := get_theme_stylebox(&"focus", &"Button") as StyleBoxFlat
	var colour := style.border_color if style != null else get_theme_color(&"font_focus_color", &"Button")
	var box := StyleBoxFlat.new()
	box.draw_center = false
	box.set_border_width_all(1)
	box.border_color = colour
	box.set_corner_radius_all(_outline_radius(region))
	box.anti_aliasing = true
	_focus_outline.draw_style_box(box, rect)


## The corner radius of the outline of `region`, in pixels: the view's is square; a floating timeline is a pill; the other panels use the
## preset's radius when they float, and are square when docked.
func _outline_radius(region: StringName) -> int:
	if region == REGION_VIEW or _preset == null:
		return 0
	if region == REGION_BOTTOM and _preset.panel_mode == UiPreset.PanelMode.FLOATING:
		return PILL_RADIUS_PX
	return _preset.corner_radius_px if _preset.panel_mode == UiPreset.PanelMode.FLOATING else 0


## The focus is in no region: the view takes it. Called after a dialog closes and after a project opens, so a field the dialog returned the
## focus to keeps it.
func _focus_view_if_no_region() -> void:
	if _focus != null and _focus.current().is_empty():
		_focus.focus(REGION_VIEW)


func _on_dialog_visibility_changed(dialog: Window) -> void:
	if not dialog.visible:
		_focus_view_if_no_region.call_deferred()


## A project opened (T-162): the view takes the focus, whatever had it before.
func _on_project_opened_focus() -> void:
	if Session.project_id() != _settings_project:
		_settings_dialog.hide()  # its sun and its date for rules are the other project's
	_focus_view()


## The view takes the focus (T-162): the Escape of a panel's edit, and a project's opening.
func _focus_view() -> void:
	if _focus != null:
		_focus.focus(REGION_VIEW)


# --- accessors --------------------------------------------------------------------------------------------

## The node 3D content belongs under: the [SubViewport] that renders into the view area.
func world_root() -> Node:
	return _sub_viewport


func view_container() -> SubViewportContainer:
	return _view_container


## Adds `control` as the page `id` (T-221 A): a page covers the 3D view's rectangle while it is shown ([method show_view_page]), under
## the ribbon, the panels and the cards that float over the view. Adding an id again replaces its page. `&"world"` is the 3D view.
func add_view_page(id: StringName, control: Control) -> void:
	if id == WORLD_PAGE or control == null:
		push_error("UiShell.add_view_page: '%s' cannot be a page" % id)
		return
	_view_pages[id] = control
	if control.get_parent() == null:
		add_child(control)
	elif control.get_parent() != self:
		control.reparent(self, false)
	move_child(control, _view_container.get_index() + 1)
	control.set_anchors_preset(Control.PRESET_TOP_LEFT)
	control.visible = id == _shown_page
	_queue_relayout()


## Shows the page `id` in the 3D view's place, or the 3D view itself for [constant WORLD_PAGE] (T-221 A). While a page is shown the 3D
## view is hidden and its [SubViewport] renders nothing; every overlay drawn over the view (the base-map labels, the readouts, the Output
## and Measure panels, the Diagnostics legend, the side cards floating over the view) is hidden with it; the view's keys do not act; and the
## page is the view's focus region. An unknown id does nothing.
func show_view_page(id: StringName) -> void:
	if id != WORLD_PAGE and not _view_pages.has(id):
		push_error("UiShell.show_view_page: no page '%s'" % id)
		return
	if id == _shown_page:
		return
	_shown_page = id
	var world := id == WORLD_PAGE
	for page_id: StringName in _view_pages:
		(_view_pages[page_id] as Control).visible = page_id == id
	_view_container.visible = world
	_sub_viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS if world else SubViewport.UPDATE_DISABLED
	_diagnostics_legend.visible = world and _legend_on
	if _focus != null:
		_focus.register(REGION_VIEW, _view_container if world else _view_pages[id] as Control, 0)
	_relayout()
	if _focus != null:
		_focus.focus(REGION_VIEW)
	view_page_changed.emit(id)


## The page shown in the 3D view's place: a page id of [method add_view_page], or [constant WORLD_PAGE] (T-221 A).
func shown_view_page() -> StringName:
	return _shown_page


func view_page(id: StringName) -> Control:
	return _view_pages.get(id) as Control


func _world_shown() -> bool:
	return _shown_page == WORLD_PAGE


## The keyboard focus regions of the shell (T-162): the view, Layers, the Inspector and the bottom dock.
func focus_regions() -> FocusRegions:
	return _focus


## The id of the preset in effect (T-156 B2, fix round 1): the one [method apply_preset] last set, which a test asserts rather than the theme.
func active_preset_id() -> StringName:
	return _preset.id if _preset != null else UiPreset.DEFAULT_ID


## Rectangle of the 3D view in window coordinates (the whole window when it is full-bleed or the chrome is hidden).
func view_rect() -> Rect2:
	return _view_container.get_global_rect()


## The parts of the visible dock and floating panels that lie over the 3D view, in the view's own pixels (its top-left corner is the
## origin). A docked panel beside the view covers nothing and is left out. The base-map labels under a panel are hidden against these
## rectangles (T-183), and so is every other 2D overlay of the view (T-199 item 1, [ViewClearance]). Every dock panel counts, not only the
## shell's own: the Cross-section card, the Library and the issue list are floating [DockPanel]s too, and each covers the view when it floats.
func view_exclusions(with_corner_card := true, with_view_bar := true, with_save_notice := true) -> Array[Rect2]:
	var rects: Array[Rect2] = []
	var view := _view_container.get_global_rect()
	var covers: Array[Rect2] = []
	for panel: DockPanel in _dock_panels():
		if panel.is_visible_in_tree():
			covers.append(panel.get_global_rect())
	# The ribbon and the status bar float over a full-bleed view too (Sandbox), so the overlay keeps off them as off a card (T-199 item 1).
	if _chrome_visible and _ribbon != null and _status_bar != null:
		covers.append(_ribbon.get_global_rect())
		covers.append(_status_bar.get_global_rect())
	if with_view_bar and _ribbon != null and _ribbon.view_bar().is_visible_in_tree():
		covers.append(_ribbon.view_bar().get_global_rect())
	if with_save_notice and _save_notice != null and _save_notice.is_visible_in_tree():
		covers.append(_save_notice.get_global_rect())
	for cover: Rect2 in covers:
		var over := cover.intersection(view)
		if over.has_area():
			rects.append(Rect2(over.position - view.position, over.size))
	if with_corner_card and _corner_card != null and _corner_card.is_visible_in_tree():
		var card := _corner_card.get_global_rect().intersection(view)
		if card.has_area():
			rects.append(Rect2(card.position - view.position, card.size))
	return rects


# --- T-328 ---

## A card in the lower right corner of the free part of the 3D view: the map. It says its own size for a room (`fit_in(room: Vector2) -> Vector2`), and
## how far under the top it stands where it takes the upper right corner instead (`from_top() -> float`, else negative).
var _corner_card: Control


## How far the cameras and the view menu reach down into the view: the free part of the view begins below them.
func view_bar_px() -> float:
	return _ribbon.view_bar().size.y + FLOAT_MARGIN if _ribbon != null and _ribbon.view_bar().is_visible_in_tree() else 0.0


func set_corner_card(card: Control) -> void:
	_corner_card = card
	_floating_layer.add_child(card)
	_floating_layer.move_child(card, 0)  # under every panel that floats
	_focus.register(REGION_CORNER, card, REGION_CORNER_ORDER)
	place_corner_card()


## Places the corner card anew, after its content or its form has changed.
func place_corner_card() -> void:
	if _corner_card == null or _view_container == null:
		return
	var wanted: Vector2 = _corner_card.call(&"fit_in", corner_room().size) if _chrome_visible and _world_shown() else Vector2.ZERO
	_corner_card.visible = wanted != Vector2.ZERO
	if _corner_card.visible:
		var at := corner_rect(wanted)
		_set_rect(_corner_card, Rect2(at.position - _floating_layer.global_position, wanted))


## The free part of the 3D view the corner card may take, in the view's own pixels.
func corner_room() -> Rect2:
	return largest_free_rect(Rect2(Vector2.ZERO, view_rect().size), view_exclusions(false, true, false)).grow(-FLOAT_MARGIN)


## Where a corner card of `wanted` pixels stands, in window pixels.
func corner_rect(wanted: Vector2) -> Rect2:
	var room := corner_room()
	var top: float = _corner_card.call(&"from_top")
	var at := Vector2(room.end.x - wanted.x, room.position.y + top if top >= 0.0 else room.end.y - wanted.y)
	return Rect2((_view_container.global_position + at).round(), wanted)

# --- end T-328 ---


## Every [DockPanel] the shell can show: its own panels, the issue list, and any panel another addon floats in the floating layer (the
## Cross-section card and the Library's pop-over sit there when the panels float). Each panel once.
func _dock_panels() -> Array[DockPanel]:
	var panels: Array[DockPanel] = []
	for id: StringName in _panels:
		var own := _panels[id] as DockPanel
		if own != null and not panels.has(own):
			panels.append(own)
	if _issues_panel != null and not panels.has(_issues_panel):
		panels.append(_issues_panel)
	for child: Node in _floating_layer.get_children():
		var card := child as DockPanel
		if card != null and not panels.has(card):
			panels.append(card)
	return panels


## The largest rectangle of the 3D view, in the view's own pixels, that no floating dock, no open data popover and no open change report
## covers (T-199 items 1 and 19). A fly-to centres its target there, and a placement card keeps to it.
## Without `with_view_bar` the bar of the cameras does not count.
func free_view_rect(with_view_bar := true) -> Rect2:
	var view := view_rect()
	var blocked := view_exclusions(false, with_view_bar, false)  # the map in the corner (T-328) does not shift what a fly-to frames
	var windows: Array[Rect2] = []
	var covered := _change_report.covered_rect()
	if covered.size != Vector2.ZERO:
		windows.append(covered)
	if _data_popover != null and _data_popover.visible:
		windows.append(Rect2(Vector2(_data_popover.position), Vector2(_data_popover.size)))
	for window: Rect2 in windows:
		var over := window.intersection(view)
		if over.has_area():
			blocked.append(Rect2(over.position - view.position, over.size))
	return largest_free_rect(Rect2(Vector2.ZERO, view.size), blocked)


## The largest axis-aligned rectangle inside `bounds` that no rectangle of `blocked` overlaps, or an empty rectangle when every point is
## covered (T-199 item 1). Each candidate's height runs between two horizontal edges of the rectangles, so a rectangle of the best area is
## always found: its width is the widest free span of the strip it crosses.
static func largest_free_rect(bounds: Rect2, blocked: Array[Rect2]) -> Rect2:
	var clipped: Array[Rect2] = []
	var edges: Array[float] = [bounds.position.y, bounds.end.y]
	for rect: Rect2 in blocked:
		var cut := rect.intersection(bounds)
		if cut.has_area():
			clipped.append(cut)
			edges.append(cut.position.y)
			edges.append(cut.end.y)
	var best := Rect2()
	for first: float in edges:
		for second: float in edges:
			var top := minf(first, second)
			var bottom := maxf(first, second)
			if bottom <= top:
				continue
			var strip: Array[Rect2] = []
			for rect: Rect2 in clipped:
				if rect.position.y < bottom and rect.end.y > top:
					strip.append(rect)
			var span := _widest_free_x(bounds, strip)
			var area := (span.y - span.x) * (bottom - top)
			if area > best.size.x * best.size.y:
				best = Rect2(span.x, top, span.y - span.x, bottom - top)
	return best


## The bar the T-103 overlay's information moved into; [method Main.status_overlay] returns it.
func status_bar() -> Control:
	return _status_bar


func ribbon() -> Ribbon:
	return _ribbon


## The placer of the side cards (T-214 B, contract 10): an addon adds its card to it and shows it there, and every layout places it.
func side_cards() -> SideCards:
	return _side_cards


## The one [DockPanel] of `id` (&"layers", &"inspector", &"timeline"), docked or floating alike.
func panel(id: StringName) -> DockPanel:
	return _panels.get(id)


## The Profile tab of the bottom slot (T-137 B), which holds the panel's data and cursor.
func profile_panel() -> ProfilePanel:
	return _profile_panel


## The Timeline tab of the bottom slot (T-141): the transport row and the scrub row.
func timeline_bar() -> TimelineBar:
	return _timeline_bar


## The bottom slot's tab bar: Timeline and Profile.
func bottom_tabs() -> TabContainer:
	return _bottom_tabs


## Binds the transport to `controller` (T-141), or unbinds it with null. Every client of the transport in the shell follows it: the
## timeline bar, the Profile tab, and the transport keys. The shell holds no clock of its own.
func bind_playback(controller: PlaybackController) -> void:
	_playback = controller
	_timeline_bar.bind_playback(controller)
	_profile_panel.bind_playback(controller)


## The bound [PlaybackController], or null when no run is bound.
func playback() -> PlaybackController:
	return _playback


func _on_run_chosen(run_id: String) -> void:
	run_chosen.emit(run_id)


## Shows the bound run on the run picker again (T-146 D), after a choice the playback could not take.
func refresh_run_picker() -> void:
	_timeline_bar.refresh_picker()


## Adds a tab after the shell's own (T-295): `tab_name` is what [method select_bottom_tab] takes, and the slot has the Profile tab's usual
## height while it is chosen, or `height` pixels, at most the `share` of the window (T-311).
func add_bottom_tab(tab_name: StringName, page: Control, title: String, height := PROFILE_H, share := 1.0) -> void:
	_bottom_tabs.add_child(page)
	_added_bottom_tabs[tab_name] = _bottom_tabs.get_tab_count() - 1
	_added_heights[_added_bottom_tabs[tab_name]] = [height, share]
	_bottom_tabs.set_tab_title(_added_bottom_tabs[tab_name], title)
	_queue_tab_row()


## The selected bottom tab, [constant BOTTOM_TAB_TIMELINE] or [constant BOTTOM_TAB_PROFILE]. Not saved: a new session
## starts on the Timeline.
func bottom_tab() -> StringName:
	for tab_name: StringName in _BOTTOM_TAB_INDEX:
		if _bottom_tabs.current_tab == _BOTTOM_TAB_INDEX[tab_name]:
			return tab_name
	for tab_name: StringName in _added_bottom_tabs:
		if _bottom_tabs.current_tab == _added_bottom_tabs[tab_name]:
			return tab_name
	return BOTTOM_TAB_TIMELINE


## Selects a bottom tab by name (T-137 B); the slot grows to [constant PROFILE_H] for the Profile tab. The capture driver and
## the tests use this; an unknown name is an error and changes nothing.
func select_bottom_tab(tab_name: StringName) -> void:
	if not _BOTTOM_TAB_INDEX.has(tab_name) and not _added_bottom_tabs.has(tab_name):
		push_error("UiShell: there is no bottom tab named '%s'" % tab_name)
		return
	var index: int = _BOTTOM_TAB_INDEX.get(tab_name, _added_bottom_tabs.get(tab_name, 0))
	_bottom_tabs.set_tab_hidden(index, false)
	_bottom_tabs.current_tab = index
	_on_bottom_tab_changed(_bottom_tabs.current_tab)


## The Profile tab's height (T-175): the bands under the profile need more room while a design is edited. [constant PROFILE_H]
## restores the usual height.
func set_profile_height(px: float) -> void:
	if is_equal_approx(px, _profile_h):
		return
	_profile_h = px
	_queue_relayout()


func profile_height() -> float:
	return _profile_h


func preset() -> UiPreset:
	return _preset


func panel_opacity() -> float:
	return _opacity


func settings() -> UserSettings:
	return _settings


## The File group's workflow (T-145 B): New, Open, Save, Save As, Open COYPU run and Recent.
func project_files() -> ProjectFiles:
	return _project_files


## The card in the 3D view while no project is open, and F1's manual (T-306).
func _build_start_page() -> void:
	var help := ManualHelp.new()
	help.name = "ManualHelp"
	add_child(help)
	var look_menu := _ribbon.look_menu()  # T-362
	look_menu.about_to_show.connect(func() -> void: _show_look(look_menu.rows()))
	_bind_look_rows(look_menu.rows())
	look_menu.popup().popup_hide.connect(func() -> void: _settings.save())  # the keyboard and the wheel move the slider without a drag
	look_menu.settings_requested.connect(open_settings)
	_ribbon.help_menu().add_source(func(menu: HelpMenu) -> void:  # T-323
		menu.entry(tr("Connect a headset…"), tr("Gets a VR headset ready step by step, and finds the fault when VR does not start"),
			func() -> void: _ribbon.command_invoked.emit(&"vr.connect"))
		menu.entry(tr("Manual (F1)"), tr("Open the user manual that comes with the application"), func() -> void: help.open()))
	_ribbon.help_menu().add_source(func(menu: HelpMenu) -> void:
		menu.entry(tr("Find a command… (Ctrl+K)"), tr("Find a command, an object, a stop or a chainage (Ctrl+K)"),
			func() -> void: open_command_field.call_deferred()), true)
	_save_notice = SaveNotice.new()
	add_child(_save_notice)
	_save_notice.setup(_project_files, _save_notice_room)
	_start_page = StartPage.new()
	add_child(_start_page)
	_start_page.setup(_project_files, _settings, help, func() -> Rect2:
		return Rect2(view_rect().position + free_view_rect().position, free_view_rect().size) if _world_shown() else Rect2())


## The card takes the keys from the view as it appears, so Enter starts a new project, and leaves them where the user has put them.
func _on_start_page_shown() -> void:
	if _start_page.visible and (_focus.current() == REGION_VIEW or _focus.current().is_empty()):
		_focus.focus(REGION_START)


## Where the notice of a failed save stands: the free 3D view, or a page below its toolbar.
func _save_notice_room() -> Rect2:
	var view := view_rect()
	if _world_shown():
		var free := free_view_rect()
		return Rect2(view.position + free.position, free.size)
	var page := _view_pages.get(_shown_page) as Control
	if page != null and page.has_method(&"toolbar"):
		var bar: Rect2 = (page.call(&"toolbar") as Control).get_global_rect()
		return Rect2(view.position.x, bar.end.y, view.size.x, view.end.y - bar.end.y)
	return view


func save_notice() -> SaveNotice:
	return _save_notice


func start_page() -> StartPage:
	return _start_page


## The Run tab's Compute runs (T-170 B2).
func run_compute() -> RunCompute:
	return _run_compute


## The window title the shell last set, "<name> — COYPU Builder" with "• " when the project is dirty (T-145 B).
func current_window_title() -> String:
	return _window_title


func export_dialog() -> EnvelopeExportDialog:
	return _export_dialog


func import_dialog() -> ImportDialog:
	return _import_dialog


func ifc_export_dialog() -> IfcExportDialog:
	return _ifc_export_dialog


## The references (T-312): the store, the References window, "Pack project…" and the status bar's notice.
func references() -> ReferencesUi:
	return _references


func gltf_export_dialog() -> GltfExportDialog:
	return _gltf_export_dialog


func setting_out_dialog() -> SettingOutExportDialog:
	return _setting_out_dialog


func ifc_alignment_import() -> IfcAlignmentImport:
	return _ifc_import


func settings_dialog() -> SettingsDialog:
	return _settings_dialog


## The Layers panel, in the left dock (T-142).
func layers_panel() -> LayersPanel:
	return _layers_panel


## The Inspector, in the right dock (T-143).
func inspector_panel() -> InspectorPanel:
	return _inspector_panel


## The findings under the properties (T-350).
func findings() -> FindingsSection:
	return _findings


## The confirmation before a source leaves the project (T-142).
func remove_source_dialog() -> RemoveSourceDialog:
	return _remove_dialog


## Passes the terrain field to the Layers panel, whose eyes wait for its listings (T-142). Null unbinds it.
func bind_terrain_field(field: TerrainField) -> void:
	_layers_panel.bind_terrain_field(field)


## Asks to remove a listed source from the project, after the confirmation (T-142). An id that no source has does nothing.
func request_remove_source(source_id: String) -> void:
	for source: Dictionary in Session.sources():
		if String(source.get("id", "")) == source_id:
			_remove_dialog.ask(source_id, String(source.get("name", "")))
			return


func is_chrome_visible() -> bool:
	return _chrome_visible


## Uses `settings` for the preference reads and writes, and applies what they say.
func use_settings(settings: UserSettings) -> void:
	_settings = settings
	if _project_files != null:
		_project_files.settings = settings
		_project_files.publish_recent()
	if _layers_panel != null:
		_layers_panel.dxf_files().use_settings(settings)
	_apply_kept_style()
	set_source_boundaries(_settings.terrain_source_boundaries())
	apply_view_settings()
	if _issue_list != null:
		_issue_list.set_details_size(_settings.issue_details_size())
	if _start_page != null:
		_start_page.use_settings(_settings)


## Restores the view's mode, quantity and scale from the user's settings into [Session.view] (T-144 A). Writes nothing.
## A saved mode the Mode menu does not offer yet is restored as Realistic, so the label and the drawn view always agree (T-144 A).
func apply_view_settings() -> void:
	var view := Session.view()
	var mode := _settings.view_mode()
	view.set_mode(mode if Ribbon.VIEW_MODE_ITEMS.has(mode) else ViewState.REALISTIC)
	view.set_quantity(_settings.view_quantity())
	view.set_scale(_settings.view_scale())
	view.set_look(_settings.view_look())
	view.set_show_overlays(_settings.show_overlays())
	view.set_ground_grid(_settings.ground_grid())


## The Layers slider moved to `percent` (T-144 B): the value is kept for the next start. The file is written 0.5 s after the last change
## (a wheel or a click leaves no drag to end) and when a drag ends (review item 6).
func _on_terrain_opacity_changed(percent: float) -> void:
	_settings.set_terrain_opacity(percent / 100.0)
	_opacity_save_timer.start()


func _on_terrain_opacity_drag_ended(_changed: bool) -> void:
	_opacity_save_timer.stop()
	_settings.save()


func _on_opacity_save_due() -> void:
	_settings.save()


## The Mode menu chose `mode`: the view changes and the choice is kept for the next start (T-144 A).
func _on_view_mode_chosen(mode: StringName) -> void:
	Session.view().set_mode(mode)
	_settings.set_view_mode(mode)
	_settings.save()


## The Look switch chose `look` (T-234): the view changes, and the choice is kept for the next start. Sends no request.
func set_look(look: StringName) -> void:
	Session.view().set_look(look)
	_settings.set_view_look(look)
	_settings.save()


## "Show editing overlays" (T-234) was ticked or cleared: the view changes, and the choice is kept for the next start.
func set_show_overlays(on: bool) -> void:
	Session.view().set_show_overlays(on)
	_settings.set_show_overlays(on)
	_settings.save()


## "Show ground grid" (T-306) was ticked or cleared: the view changes, and the choice is kept for the next start.
func set_ground_grid(on: bool) -> void:
	Session.view().set_ground_grid(on)
	_settings.set_ground_grid(on)
	_settings.save()


## The Diagnostics quantity the menu chose: the view changes to Diagnostics, so the choice is seen (T-144 C review item 6), and the
## choice is kept for the next start.
func _on_view_quantity_chosen(quantity: StringName) -> void:
	Session.view().set_mode(ViewState.DIAGNOSTICS)
	Session.view().set_quantity(quantity)
	_settings.set_view_mode(ViewState.DIAGNOSTICS)
	_settings.set_view_quantity(quantity)
	_settings.save()


## The Diagnostics scale the menu chose: the view changes to Diagnostics, so the choice is seen (T-144 C review item 6), and the choice is
## kept for the next start.
func _on_view_scale_chosen(scale: StringName) -> void:
	Session.view().set_mode(ViewState.DIAGNOSTICS)
	Session.view().set_scale(scale)
	_settings.set_view_mode(ViewState.DIAGNOSTICS)
	_settings.set_view_scale(scale)
	_settings.save()


## A Diagnostics limit changed in Settings (T-144 C): kept at once, and the diagnostics reapplied.
func _on_settings_diagnostics_limit_changed(mode: String, key: String, value: float) -> void:
	_settings.set_diagnostics_limit(mode, key, value)
	_settings.save()
	diagnostics_changed.emit()


func _on_view_changed() -> void:
	if _ribbon != null:
		_ribbon.set_view_mode(Session.view().mode())
		_ribbon.set_view_diagnostics(Session.view().quantity(), Session.view().scale())
	_queue_relayout()


## The Diagnostics legend (T-144 C): shown in Diagnostics only, with the quantity, the scale, the range of the drawn alignment and the
## limit in use (0 for none). Its place follows the 3D view at the next relayout.
func show_diagnostics_legend(on: bool, quantity: StringName, scale: StringName, value_range: Vector2, limit: float) -> void:
	_legend_on = on
	_diagnostics_legend.show_state(on, quantity, scale, value_range, limit)
	if not _world_shown():
		_diagnostics_legend.visible = false
	_queue_relayout()


func diagnostics_legend() -> DiagnosticsLegend:
	return _diagnostics_legend


## The mode of the drawn alignment (T-144 C): Settings marks its limits as in use. The scene sets it with each refresh.
func set_drawn_mode(mode: String) -> void:
	_drawn_mode = mode


## V (T-144 A): the next mode of the Mode menu's offered modes, wrapping round; a mode not offered goes to the first one.
func cycle_view_mode() -> void:
	var offered := Ribbon.VIEW_MODE_ITEMS
	var index := offered.find(Session.view().mode())
	_on_view_mode_chosen(offered[(index + 1) % offered.size()])


## Shows or hides the terrain's source boundaries (T-135 Part B) in the terrain scene and on the ribbon. Writes no
## settings: [method _on_command] stores the user's choice, the capture driver poses a shot with this.
func set_source_boundaries(on: bool) -> void:
	Session.set_source_boundaries(on)
	if _ribbon != null:
		_ribbon.set_checked(Ribbon.CMD_SOURCE_BOUNDARIES, on)


func source_boundaries() -> bool:
	return Session.source_boundaries()


## Lets the camera buttons drive `manager` and show its mode.
func bind_camera_manager(manager: CameraManager) -> void:
	_camera_manager = manager
	_ribbon.set_camera_mode(manager.mode())


## Passes the context field to the shell: a fly-to from the change report selects and marks objects through it (T-156 B1).
func bind_context_field(field: ContextField) -> void:
	_context_field = field


## The panels' place and the colours the settings hold.
func _apply_kept_style() -> void:
	_theme_choice = _settings.theme()
	_accent = _settings.accent()
	_chart_colours = _settings.chart_colours()
	apply_preset(_settings.preset_id(), _settings.panel_opacity())


# --- presets ----------------------------------------------------------------------------------------------

## Switches the interface style: sets the theme, moves the panels and the ribbon between the dock slots and the
## floating layer, restyles them and lays everything out again. Nothing is rebuilt. Writes no settings.
## `opacity` below 0 keeps the current one.
func apply_preset(id: StringName, opacity: float = -1.0) -> void:
	var next := UiPreset.builtin(id)
	if opacity >= 0.0:
		_opacity = UiPreset.clamp_opacity(opacity)
	elif _preset == null:
		_opacity = next.panel_opacity
	_preset = next
	_preset.theme = ShellTheme.of(look(), _accent, _chart_colours, _preset.panel_mode == UiPreset.PanelMode.FLOATING)
	theme = _preset.theme
	# The attribution button copies the status label's theme tokens, so it is restyled with each theme.
	if _status_sources != null:
		_apply_status_label_metrics(_status_sources, _status_message)
	if _status_variant != null:
		for button: Button in [_status_variant, _status_train, _status_issues]:
			_apply_status_label_metrics(button, _status_crs)
		_references.style_notice(_status_crs)
	_refresh_status()  # the backend's state is in the theme's colours

	var floating := _preset.panel_mode == UiPreset.PanelMode.FLOATING
	_place(_ribbon, _ribbon_slot, floating)
	_place(_panels[PANEL_LAYERS], _left_slot, floating)
	_place(_panels[PANEL_INSPECTOR], _right_slot, floating)
	_place(_panels[PANEL_TIMELINE], _bottom_slot, floating)
	_ribbon_slot.visible = not floating
	_left_slot.visible = not floating
	_right_slot.visible = not floating
	_bottom_slot.visible = not floating

	_ribbon.set_compact(floating)
	if _status_project != null:
		_show_status_project()
	_ribbon.set_icon_size(_preset.icon_size_px)
	if _timeline_bar != null:
		_timeline_bar.set_icon_size(_preset.icon_size_px)
	(_panels[PANEL_TIMELINE] as DockPanel).set_pill(floating)
	_fit_bottom_tabs(floating)
	for panel_id: StringName in _panels:
		var dock_panel: DockPanel = _panels[panel_id]
		var radius := PILL_RADIUS_PX if panel_id == PANEL_TIMELINE else _preset.corner_radius_px
		dock_panel.apply_style(floating, _opacity, radius)
	DockPanel.fit_panel_style(_ribbon, floating, _opacity, _preset.corner_radius_px)
	DockPanel.fit_panel_style(_status_bar, floating, _opacity, 0)
	_place_issue_list(floating)
	_view_container.mouse_filter = Control.MOUSE_FILTER_STOP

	_relayout()
	_refresh_look_rows()
	preset_changed.emit(_preset.id)


## Gives the interface its colours (T-362): a theme of [method UserSettings.themes] or &"", an accent and a palette of [CoypuLook]. Writes no
## settings. Who follows the style hears [signal preset_changed].
func apply_colours(theme_choice: StringName, accent: StringName, chart_colours: StringName) -> void:
	_theme_choice = theme_choice
	_accent = accent
	_chart_colours = chart_colours
	if _preset != null:
		apply_preset(_preset.id)


## The theme in effect, one of [constant CoypuLook.THEMES].
func look() -> StringName:
	if _theme_choice == UserSettings.THEME_SYSTEM:
		return &"dark" if DisplayServer.is_dark_mode() else &"light"
	if _theme_choice != &"":
		return _theme_choice
	return &"dark" if _preset != null and _preset.panel_mode == UiPreset.PanelMode.FLOATING else &"light"


func is_dark() -> bool:
	return look() == &"dark"


func _on_system_theme_changed() -> void:
	if _theme_choice == UserSettings.THEME_SYSTEM and _preset != null:
		apply_preset(_preset.id)


## Changes only the floating-panel opacity (live, from the settings slider). Writes no settings.
func set_panel_opacity(value: float) -> void:
	_opacity = UiPreset.clamp_opacity(value)
	var floating := _preset.panel_mode == UiPreset.PanelMode.FLOATING
	for panel_id: StringName in _panels:
		var dock_panel: DockPanel = _panels[panel_id]
		dock_panel.apply_style(floating, _opacity, PILL_RADIUS_PX if panel_id == PANEL_TIMELINE else _preset.corner_radius_px)
	_issues_panel.apply_style(floating, _opacity, _preset.corner_radius_px)
	DockPanel.fit_panel_style(_ribbon, floating, _opacity, _preset.corner_radius_px)
	DockPanel.fit_panel_style(_status_bar, floating, _opacity, 0)


## Shows or hides every piece of chrome. Hidden, the 3D view fills the window: what the capture driver uses
## for "ui": "hidden" shots, and what a future full-screen mode would use.
func set_chrome_visible(chrome_visible: bool) -> void:
	_chrome_visible = chrome_visible
	_chrome.visible = chrome_visible
	_floating_layer.visible = chrome_visible
	_relayout()


func status_message_text() -> String:
	return _status_message.text


## The status bar's message label, which takes the room the attribution button leaves.
func status_message_label() -> Label:
	return _status_message


func show_message(text: String) -> void:
	_status_message.text = text
	_status_message.tooltip_text = text


# --- dialogs ----------------------------------------------------------------------------------------------

func open_envelope_export() -> void:
	_export_dialog.open(Session.alignments())


func open_import_dialog() -> void:
	_import_dialog.overpass_endpoint = _settings.overpass_endpoint()
	_import_dialog.open(Session.alignments())


## A drawing dropped on the window (T-283) opens the import dialog at its preview, as choosing it there does. Other files, and a drop while
## a dialog is open, are answered on the status line. Resolves to whether the dialog opened.
func open_dropped_files(paths: PackedStringArray) -> bool:
	var drawings := PackedStringArray(Array(paths).filter(func(path: String) -> bool: return path.get_extension().to_lower() == "dxf"))
	if drawings.is_empty():
		show_message(tr("Only a DXF drawing can be dropped here. Open other files with Import… on the Project tab."))
		return false
	if _modal_open():
		show_message(tr("Close the open window first, then drop the drawing again."))
		return false
	open_import_dialog()
	_import_dialog.set_files(drawings.slice(0, 1))
	if not _import_dialog.reason_for_step(ImportDialog.STEP_SOURCE).is_empty():
		return true
	await _import_dialog.go_next()
	if _import_dialog.step() == ImportDialog.STEP_INSPECT and _import_dialog.reason_for_step(ImportDialog.STEP_INSPECT).is_empty():
		await _import_dialog.go_next()
	return true


## Opens the menu IFC ▾ of the ribbon, as a press does; the capture driver uses it.
func open_ifc_menu() -> void:
	_ribbon.set_active_tab(Ribbon.TAB_MODEL)
	_ribbon.menu(&"ifc").show_popup()


## The menu IFC ▾, for the tests and the capture driver.
func ifc_menu() -> PopupMenu:
	return _ribbon.menu(&"ifc").get_popup()


func open_gltf_export() -> void:
	_gltf_export_dialog.open(Session.variants(), Session.active_variant_id(), Session.alignments())


## Setting-out table… (T-309): the dialog with the tracks of the variant shown, the selected one chosen.
func open_setting_out() -> void:
	_setting_out_dialog.open(Session.alignments(), Session.selection().id() if Session.selection().kind() == InspectorPanel.SUBJECT_ALIGNMENT else "", Session.crs())


## Export IFC… (T-227): the dialog with the project's variants, the preferred one chosen.
func open_ifc_export() -> void:
	_ifc_export_dialog.open(Session.variants())


## Import IFC alignments… (T-227): the file picker, then the import; a re-import opens the change report.
func open_ifc_alignment_import() -> void:
	await _ifc_import.run()


## The opacity the panels have or would have over the 3D view.
func _floating_opacity() -> float:
	if _preset.panel_mode == UiPreset.PanelMode.FLOATING:
		return _opacity
	return _settings.panel_opacity() if _settings.has_panel_opacity() else UiPreset.builtin(UiPreset.SANDBOX).panel_opacity


func open_settings() -> void:
	if _settings_dialog.visible:  # what is being typed there stays
		_settings_dialog.grab_focus()
		return
	_settings_project = Session.project_id()
	_show_look(_settings_dialog.look_rows())
	_settings_dialog.show_render(_settings.msaa(), _settings.taa())
	_settings_dialog.show_diagnostics_limits(_settings.diagnostics_limits_by_mode(), _drawn_mode)
	_settings_dialog.show_overpass(_settings.overpass_endpoint())
	_settings_dialog.popup_centered()


## Dialogs by the name the capture scenarios use. `offset` moves the opened window (capture use: to put it over
## the ribbon or a panel).
func show_dialog(dialog_name: StringName, offset: Vector2i = Vector2i.ZERO) -> bool:
	var window: Window
	match dialog_name:
		&"envelope_export":
			open_envelope_export()
			window = _export_dialog
		&"import":
			open_import_dialog()
			window = _import_dialog
		&"setting_out":
			open_setting_out()
			window = _setting_out_dialog
		&"ifc_export":
			open_ifc_export()
			window = _ifc_export_dialog
		&"settings":
			open_settings()
			window = _settings_dialog
		&"data_sources":
			show_data_sources(offset)
			return true
		&"unsaved_changes":
			_project_files.show_prompt_preview()
			window = _project_files.prompt()
		&"replaced_on_save":
			_project_files.show_replaced_preview(true)
			window = _project_files.replaced_dialog()
		&"replaced_on_focus":
			_project_files.show_replaced_preview(false)
			window = _project_files.replaced_dialog()
		&"opening":
			_project_files.show_opening_preview(String(Session.project_state().get("name", tr("Untitled"))))
			window = _project_files.opening_window()
		&"recent_menu":
			_project_files.open_recent_menu(_ribbon.anchor_of(Ribbon.CMD_FILE_RECENT))
			return true
		&"ifc_menu":
			open_ifc_menu()
			return true
		&"view_mode_menu":
			_ribbon.open_view_mode_menu()
			return true
		&"references":
			_references.open()
			window = _references.panel()
		&"pack_project":
			_references.open_pack()
			window = _references.pack_dialog()
		&"variants":
			open_variants()
			window = _variants_dialog
		&"compare":
			var others := Session.variants().filter(func(variant: Dictionary) -> bool:
				return String(variant.get("id", "")) != Session.active_variant_id())
			if others.is_empty():
				return false
			open_compare(Session.active_variant_id(), String(others[0].get("id", "")))
			window = _compare_dialog
		&"stages":
			open_stages()
			window = _stages_dialog
		&"remove_source":
			var selected := Session.selection()
			if selected.kind() != SelectionState.KIND_SOURCE:
				return false
			request_remove_source(selected.id())
			if not _remove_dialog.visible:
				return false
			window = _remove_dialog
		_:
			return false
	window.position += offset
	return true


## The History tab (T-182).
func history_panel() -> HistoryPanel:
	return _history_panel


func variants_dialog() -> VariantsDialog:
	return _variants_dialog


func compare_dialog() -> CompareDialog:
	return _compare_dialog


func stages_dialog() -> StagesDialog:
	return _stages_dialog


## The status bar's variant button (T-182).
func status_variant() -> Button:
	return _status_variant


## Opens the Variants dialog (T-182).
func open_variants() -> void:
	_variants_dialog.open()


## Opens the Compare dialog for variants `a` and `b` (T-182).
func open_compare(a: String, b: String) -> void:
	_compare_dialog.open(a, b)


## Opens the Stages dialog (T-182).
func open_stages() -> void:
	_stages_dialog.open()


## A stage renamed, added or deleted changes the Inspector's Stage dropdown: it is read again when the dialog closes.
func _on_stages_dialog_visibility() -> void:
	if not _stages_dialog.visible and _inspector_panel != null and _inspector_panel.design_sections().is_visible_in_tree():
		_inspector_panel.design_sections().reload()


func close_dialogs() -> void:
	_export_dialog.hide()
	_import_dialog.hide()
	_settings_dialog.hide()
	_remove_dialog.hide()
	_change_report.hide()
	_hidden_dialog.hide()
	_height_dialog.hide()
	_variants_dialog.hide()
	_compare_dialog.hide()
	_stages_dialog.hide()
	_references.close()
	_project_files.dismiss_prompt()
	_project_files.dismiss_failure()
	_project_files.dismiss_opening()
	_project_files.close_recent_menu()
	ifc_menu().hide()
	_ribbon.close_view_mode_menu()
	close_data_sources()


## The Data sources popover (T-135 Part B): one entry per source in view with its full attribution and notices.
func data_sources_popover() -> PopupPanel:
	return _data_popover


## The text of every label in the Data sources popover, in order (the tests read the entries through it).
func popover_texts() -> PackedStringArray:
	var texts := PackedStringArray()
	if _popover_entries == null:
		return texts
	for child in _popover_entries.find_children("*", "Label", true, false):
		texts.append((child as Label).text)
	return texts


## Opens the popover above the right end of the status bar, moved by `offset` (capture use, as for the dialogs).
func show_data_sources(offset: Vector2i = Vector2i.ZERO) -> void:
	# Deferred: a popover closed in the same frame (see close_dialogs) would otherwise be hidden again.
	_popover_request += 1
	_refresh_data_popover()  # the storage and the state of a reference may be new (T-312)
	_open_popover.call_deferred(offset, _popover_request)


## The popover is sized while it is still hidden and then shown once, at its final height and position (T-156 B2, F88, fix
## round 1), so it is never visible at any other size. The height comes from its parts' minimum sizes, which need no layout
## frame. A request that a close or a newer open has overtaken is dropped.
func _open_popover(offset: Vector2i, request: int) -> void:
	if request != _popover_request:
		return
	var box := Vector2i(DATA_POPOVER_SIZE.x, _fit_data_popover())
	_data_popover.popup(Rect2i(_popover_at(box.y, offset), box))
	_popover_close.grab_focus()


## Where the popover's window goes for a height: its right edge at the status bar's, its bottom above the bar, moved by `offset`.
func _popover_at(height: int, offset: Vector2i) -> Vector2i:
	var anchor := _status_bar.get_global_rect()
	return Vector2i(int(anchor.end.x) - DATA_POPOVER_SIZE.x - int(FLOAT_MARGIN), int(anchor.position.y) - height - 8) + offset


func _popover_cap() -> int:
	var height := popover_window_height if popover_window_height > 0.0 else get_viewport_rect().size.y
	return int(height * POPOVER_MAX_HEIGHT_FRACTION)


## Sizes the list to its entries and returns the popover's height. The list is between [constant POPOVER_LIST_MIN_PX]
## and the room the cap leaves beside the other parts (title, hint, close button, separators) and the panel's frame. The
## height is built from those parts, not read back from the column, since a minimum size changed here propagates only later.
func _fit_data_popover() -> int:
	if _popover_column == null:
		return int(DATA_POPOVER_SIZE.y)
	var frame := _popover_frame_px()
	var rest := 0.0
	for child: Node in _popover_column.get_children():
		if child != _popover_scroll and child is Control:
			rest += (child as Control).get_combined_minimum_size().y
	rest += float(_popover_column.get_theme_constant(&"separation")) * maxi(_popover_column.get_child_count() - 1, 0)
	var room := _popover_cap() - frame - rest
	var list := clampf(_popover_entries.get_combined_minimum_size().y, POPOVER_LIST_MIN_PX, maxf(room, POPOVER_LIST_MIN_PX))
	_popover_scroll.custom_minimum_size.y = list
	return mini(int(rest + list + frame), _popover_cap())


## The vertical space the popover's panel takes around its column: the top and bottom content margins of the panel's
## theme stylebox, so the window carries no more blank space above Close than the frame itself.
func _popover_frame_px() -> float:
	var style := _data_popover.get_theme_stylebox(&"panel")
	return style.get_content_margin(SIDE_TOP) + style.get_content_margin(SIDE_BOTTOM)


func close_data_sources() -> void:
	_popover_request += 1
	if _data_popover != null:
		_data_popover.hide()


## The attribution the status bar shows, or "" when no source is in view.
func attribution_text() -> String:
	return _status_sources.text if _status_sources.visible else ""


## The status bar's attribution button, which opens the popover (a flat button, reachable with Tab).
func attribution_button() -> Button:
	return _status_sources


## What the status bar shows for `entries` (dictionaries of `source_id`, `attribution` and `notices`, as
## `Session.data_sources()` holds them): each distinct real attribution text once, joined with " · ". An OpenStreetMap entry in view adds
## "© OpenStreetMap contributors" (T-155 Part C). When sources are in view but none has a text, "N data sources" (or "1 data source").
## Empty when there are no entries.
static func attribution_summary(entries: Array) -> String:
	if entries.is_empty():
		return ""
	var lines := PackedStringArray()
	for entry: Variant in entries:
		var text := String((entry as Dictionary).get("attribution", "")).strip_edges()
		if not text.is_empty() and not lines.has(text):
			lines.append(text)
	if has_osm_source(entries) and not lines.has(ContextField.osm_attribution()):
		lines.append(ContextField.osm_attribution())
	if lines.is_empty():
		return TranslationServer.translate_plural("%s data source", "%s data sources", entries.size()) % Fmt.count(entries.size())
	return ATTRIBUTION_JOIN.join(lines)


## Whether one of `entries` is an OpenStreetMap source, which carries the client's copyright link (T-155 Part C).
static func has_osm_source(entries: Array) -> bool:
	for entry: Variant in entries:
		if String((entry as Dictionary).get("link", "")) == ContextField.OSM_COPYRIGHT_URL:
			return true
	return false


## Opens `url` in the browser through [member open_url_seam], or with `OS.shell_open` when no seam is set (T-155 Part C).
static func open_url(url: String) -> void:
	if open_url_seam.is_valid():
		open_url_seam.call(url)
	else:
		OS.shell_open(url)


## The popover's OpenStreetMap link: its press opens the client's copyright constant (T-155 Part C).
func _copyright_link() -> LinkButton:
	var link := LinkButton.new()
	link.text = tr("OpenStreetMap copyright and licence")
	link.tooltip_text = ContextField.OSM_COPYRIGHT_URL
	link.pressed.connect(open_url.bind(ContextField.OSM_COPYRIGHT_URL))
	return link


## The popover's heading for one entry: "Kind · name", or the kind alone when the source has no name.
static func source_heading(entry: Dictionary) -> String:
	var kind: String = kind_titles().get(String(entry.get("kind", "")), TranslationServer.translate("Data"))
	var name := String(entry.get("name", "")).strip_edges()
	return kind if name.is_empty() else "%s · %s" % [kind, name]


## Window rectangles (in window coordinates) of everything that is chrome: the visible ribbon, panels, status
## bar and open dialogs, the latter including their title bar. The capture driver masks them out of the frame
## statistics so that only the 3D render decides whether a shot is empty.
## Every chrome rectangle that is drawn: the docked chrome, then each open window's frame (title bar included).
func chrome_rects() -> Array[Rect2]:
	var rects := docked_chrome_rects()
	var windows: Array[Window] = [_export_dialog, _import_dialog, _settings_dialog, _project_files.recent_menu(), _ifc_export_dialog]
	windows.append(_gltf_export_dialog)
	windows.append(_setting_out_dialog)
	windows.append_array(_project_files.windows())
	windows.append(_remove_dialog)
	windows.append_array([_change_report, _hidden_dialog, _height_dialog])
	windows.append_array([_variants_dialog, _compare_dialog, _stages_dialog])
	windows.append_array(_references.windows())
	windows.append(_run_compute_dialog)
	windows.append(_layers_panel.context_menu())
	for window: Window in windows:
		if window.visible:
			rects.append(Rect2(Vector2(window.position) - Vector2(1.0, 36.0), Vector2(window.size) + Vector2(2.0, 37.0)))
	return rects


## The docked chrome: the status bar, the ribbon, the panels, the overlay and the data popover. The change report keeps clear of these, and
## of no other window: a window open on the Result step may lie under it (T-156 B1, fix round 3).
func docked_chrome_rects() -> Array[Rect2]:
	var rects: Array[Rect2] = []
	if _chrome_visible:
		rects.append(_status_bar.get_global_rect())
		rects.append(_ribbon.get_global_rect())
		for panel_id: StringName in _panels:
			rects.append((_panels[panel_id] as Control).get_global_rect())
		if _issues_panel.visible:
			rects.append(_issues_panel.get_global_rect())
	if _overlay != null:
		rects.append(_overlay.get_global_rect())
	if _data_popover != null and _data_popover.visible:
		rects.append(Rect2(Vector2(_data_popover.position), Vector2(_data_popover.size)))
	return rects


## Capture-only: shows `text` in a themed box at the centre of the 3D view (the scenarios' `overlay_text`), to
## prove that glyphs render in each style's default font. An empty text removes it.
func show_capture_text(text: String) -> void:
	if _overlay != null:
		_overlay.queue_free()
		_overlay = null
	if text.is_empty():
		return
	var box := PanelContainer.new()
	box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var label := Label.new()
	label.text = text
	label.add_theme_font_size_override(&"font_size", 28)
	box.add_child(label)
	add_child(box)
	_overlay = box
	await get_tree().process_frame
	box.position = view_rect().get_center() - box.size * 0.5


# --- internals --------------------------------------------------------------------------------------------

## The Layers dock holds the Layers panel (T-142): the placeholder line goes, and the panel fills the dock.
func _build_layers_dock() -> void:
	var layers := _panels[PANEL_LAYERS] as DockPanel
	layers.placeholder_label().visible = false
	_layers_panel = LayersPanel.new()
	_layers_panel.name = "LayersPanel"
	_layers_panel.remove_requested.connect(request_remove_source)
	_layers_panel.reimport_requested.connect(_on_reimport_requested)
	_layers_panel.changes_requested.connect(_on_changes_requested)
	_layers_panel.findings_requested.connect(_show_issues_of)
	_checks.changed.connect(func() -> void: _layers_panel.set_findings(_checks.findings()))
	_layers_panel.hidden_objects_requested.connect(_on_hidden_objects_requested)
	layers.body().add_child(_layers_panel)
	# The terrain opacity slider (T-144 B): the value is kept as the user moves it, and written to the settings file 0.5 s after the last change
	# and when the drag ends (review item 6). One timer serves both.
	_opacity_save_timer = Timer.new()
	_opacity_save_timer.name = "TerrainOpacitySave"
	_opacity_save_timer.one_shot = true
	_opacity_save_timer.wait_time = OPACITY_SAVE_DELAY_S
	_opacity_save_timer.timeout.connect(_on_opacity_save_due)
	add_child(_opacity_save_timer)
	_layers_panel.opacity_slider().value_changed.connect(_on_terrain_opacity_changed)
	_layers_panel.opacity_slider().drag_ended.connect(_on_terrain_opacity_drag_ended)


## The Inspector dock holds the Inspector (T-143): the placeholder line goes, and the panel fills the dock. Its remove button asks
## through [method request_remove_source], as the Layers panel's menu does.
func _build_inspector_dock() -> void:
	var inspector := _panels[PANEL_INSPECTOR] as DockPanel
	inspector.placeholder_label().visible = false
	inspector.bound_width()  # T-268 (F376): the Inspector scrolls only up and down
	_inspector_panel = InspectorPanel.new()
	_inspector_panel.name = "InspectorPanel"
	_inspector_panel.remove_requested.connect(request_remove_source)
	_inspector_panel.height_requested.connect(_on_height_requested)
	_inspector_panel.stages_requested.connect(open_stages)
	inspector.body().add_child(_inspector_panel)
	_inspector_panel.size_flags_vertical = Control.SIZE_FILL  # the findings follow right below
	inspector.set_title(_inspector_panel.title())
	_inspector_panel.title_changed.connect(inspector.set_title)
	_findings = FindingsSection.new()
	inspector.body().add_child(_findings)
	_findings.setup(_checks)
	_findings.all_requested.connect(_show_issues_of.bind(""))


## The removal the user confirmed (T-142): the source leaves the project, and the status bar says so, or says why not. The sentence goes
## through [signal EventBus.status_message], so the Layers panel sees it as any other status line.
func _on_removal_confirmed(source_id: String) -> void:
	var source_name := ""
	for source: Dictionary in Session.sources():
		if String(source.get("id", "")) == source_id:
			source_name = String(source.get("name", ""))
	_last_backend_error = ""
	if await Session.remove_source(source_id):
		EventBus.status_message.emit(tr("Removed “%s” from the project.") % source_name)
		return
	EventBus.status_message.emit(
		_last_backend_error if not _last_backend_error.is_empty() else tr("Could not remove “%s” from the project.") % source_name
	)


## "Re-import…" (T-156 B1, B2). A file source opens the import dialog for its files. An online source is fetched again only after the
## confirmation names its server and area (T-156 B2).
func _on_reimport_requested(source_id: String) -> void:
	var detail: Dictionary = await Session.fetch_source_detail(source_id)
	var origin: Variant = detail.get("origin")
	if origin is Dictionary and (origin as Dictionary).has("provider_id"):
		await _ask_provider_fetch(source_id, detail, origin as Dictionary)
		return
	_import_dialog.overpass_endpoint = _settings.overpass_endpoint()
	await _import_dialog.begin_reimport(source_id, Session.alignments())


## Coroutine (T-156 B2): the confirmation for an online source's re-import. Its server is the provider's own (from `import.formats`), or for
## Overpass the one Settings holds. With no valid server the confirmation offers Open Settings… instead of Fetch. A stored request that
## cannot be read is not sent: the status line says so. A provider the list does not know, and a list that did not answer, are told apart
## (fix round 2): the first gets Cancel only and names the provider, the second gets Retry, and neither gets Fetch.
func _ask_provider_fetch(source_id: String, detail: Dictionary, origin: Dictionary) -> void:
	var name := String(detail.get("name", ""))
	var stored := ImportDialog.stored_query(String(origin.get("query", "")))
	if stored.is_empty():
		EventBus.status_message.emit(tr("“%s” cannot be fetched again: its stored request cannot be read. Nothing was changed.") % name)
		return
	var provider_id := String(origin.get("provider_id", ""))
	var area := ProviderReimportDialog.area_text(stored, Session.alignments())
	var answer := await _provider_server(provider_id)
	# An import in progress offers no Fetch, and says why (T-156 B2, fix round 1): the import's own wording.
	if _import_dialog.is_busy():
		_provider_fetch.ask(source_id, name, "", area, ProviderReimportDialog.Offer.BUSY)
		return
	var server := String(answer["server"])
	match int(answer["answer"]):
		ProviderAnswer.SERVER:
			if server.is_empty():
				# Overpass with an address Settings refuse: Settings is the one place that changes it (fix round 1, item 6).
				_provider_fetch.ask(source_id, name, "", area, ProviderReimportDialog.Offer.OPEN_SETTINGS)
			else:
				_provider_fetch.ask(source_id, name, server, area, ProviderReimportDialog.Offer.FETCH)
		ProviderAnswer.UNKNOWN_PROVIDER:
			# Retry would ask the same list again and get the same answer, so the confirmation offers Cancel only (fix round 2, S2).
			_provider_fetch.ask(source_id, name, "", area, ProviderReimportDialog.Offer.UNKNOWN, provider_id)
		_:
			_provider_fetch.ask(source_id, name, "", area, ProviderReimportDialog.Offer.RETRY)


## Coroutine (T-156 B2, fix rounds 1 and 2): what the backend says about the server of `provider_id`. Overpass takes its server from Settings:
## SERVER with "" when that address is refused. Any other provider names its server in `import.formats`: SERVER with it; UNKNOWN_PROVIDER when
## the list answered without the provider, or with no server for it; NO_ANSWER when the list did not answer (the call failed or timed out).
## Returns `{"answer": ProviderAnswer, "server": String}`.
func _provider_server(provider_id: String) -> Dictionary:
	if provider_id == ImportDialog.OSM_PROVIDER_ID:
		var endpoint := _settings.overpass_endpoint()
		if not UserSettings.overpass_refusal(endpoint).is_empty():
			return {"answer": ProviderAnswer.SERVER, "server": ""}
		return {"answer": ProviderAnswer.SERVER, "server": ProviderReimportDialog.scheme_and_host(endpoint)}
	var catalogue := await Session.read_provider_catalogue()
	if not bool(catalogue["answered"]):
		return {"answer": ProviderAnswer.NO_ANSWER, "server": ""}
	for info: Dictionary in catalogue["providers"]:
		if String(info.get("provider_id", "")) == provider_id and not String(info.get("server", "")).is_empty():
			return {"answer": ProviderAnswer.SERVER, "server": String(info["server"])}
	return {"answer": ProviderAnswer.UNKNOWN_PROVIDER, "server": ""}


## The operator confirmed the fetch (T-156 B2, fix round 1): the import dialog runs the source's stored request straight away, with no
## wizard steps. Only Overpass is given the Settings address; no other provider's run carries an endpoint. When an import started since
## the confirmation was shown, the import dialog says so on the status line.
func _on_provider_fetch_confirmed(source_id: String) -> void:
	var detail: Dictionary = await Session.fetch_source_detail(source_id)
	var origin: Variant = detail.get("origin")
	var provider_id := String((origin as Dictionary).get("provider_id", "")) if origin is Dictionary else ""
	_import_dialog.overpass_endpoint = _settings.overpass_endpoint() if provider_id == ImportDialog.OSM_PROVIDER_ID else ""
	await _import_dialog.begin_provider_fetch(source_id, Session.alignments())


## A re-import finished (T-156 B1). With changes, the report opens and the status line counts them; without, the status line says there
## were none. The overrides are read again, since the re-import dropped the ones whose object is gone. The project's warnings are read
## again too (T-156 B2): a re-import that repairs an unavailable source drops the warning that named it.
func _on_reimported(result: Dictionary, overrides: Array) -> void:
	var source_name := String(result.get("name", ""))
	await Session.refresh_project_warnings()
	await Session.fetch_overrides()
	var changes: Variant = result.get("changes")
	if not changes is Dictionary or not _has_changes(changes):
		EventBus.status_message.emit(tr("'%s' re-imported: no changes.") % source_name)
		return
	var report: Dictionary = changes
	_show_change_report(source_name, report, _typed_overrides(overrides), true)
	EventBus.status_message.emit(tr("'%s' re-imported: %s added, %s changed, %s removed.") % [
		source_name,
		Fmt.count(int(report.get("added_count", 0)), true),
		Fmt.count(int(report.get("changed_count", 0)), true),
		Fmt.count(int(report.get("removed_count", 0)), true),
	])


## "Changes…" (T-156 B1): the source's last report. Its dropped overrides are no longer known, so the report only counts them.
func _on_changes_requested(source_id: String) -> void:
	var changes := await Session.fetch_source_changes(source_id)
	if changes.is_empty():
		return
	_show_change_report(_name_of_source(source_id), changes, _typed_overrides(Session.overrides_of_source(source_id)), false)


## Opens the change report at the right edge of the 3D view (T-156 B1, D7), so the view's centre stays clear for the fly-to. The report
## takes the free area the chrome leaves: in Sandbox the view is full-bleed under the floating panels (T-156 B1, fix round 2).
func _show_change_report(source_name: String, report: Dictionary, overrides: Array[Dictionary], overrides_known: bool) -> void:
	_change_report.set_view(view_rect(), docked_chrome_rects())
	_change_report.show_report(source_name, report, overrides, overrides_known)


## The follow key pressed in the change report (T-156 B1, D2): the camera manager gets the event, as the 3D view gives it its own keys.
func _on_report_follow_requested(event: InputEvent) -> void:
	if _camera_manager != null:
		_camera_manager.forward_input(event)


## A stacked window hid: the next visible one takes the keyboard, so Esc keeps working in the window the user still sees (T-156 B1, fix round 4).
func _on_stacked_window_visibility(window: Window) -> void:
	if window.visible:
		return
	for other: Window in [_height_dialog, _hidden_dialog, _change_report, _import_dialog]:
		if other != window and other.visible:
			other.grab_focus()
			return


## "Hidden objects…" (T-156 B1): the objects the user hid in the source, each with its note and "Show again".
func _on_hidden_objects_requested(source_id: String) -> void:
	_hidden_dialog.show_for(_name_of_source(source_id), Session.overrides_of_source(source_id))


## "Show again" (T-156 B1): the object's hidden flag is cleared, and its height and note are kept.
func _on_show_again_requested(object_id: String) -> void:
	var override := Session.override_of(object_id)
	if override.is_empty():
		return
	var source_id := String(override.get("source_id", ""))
	var reply: Dictionary = await Session.set_context_override(
		object_id, _kind_of_source(source_id), false, override.get("height_m"), String(override.get("note", ""))
	)
	if reply.has("error"):
		EventBus.status_message.emit(tr("Could not show the object: %s") % Messages.of_error(reply))
		return
	_hidden_dialog.show_for(_name_of_source(source_id), Session.overrides_of_source(source_id))


## "Override height…" (T-156 B1): the dialog opens with the building's height and the note the user had.
func _on_height_requested(info: Dictionary) -> void:
	var object_id := String(info.get("id", ""))
	var override := Session.override_of(object_id)
	_height_dialog.show_for(object_id, float(info.get("height_m", 0.0)), String(override.get("note", "")))


## The height the dialog checked (T-156 B1): the building's whole override is sent, its hidden flag kept. A refusal stays in the dialog.
func _on_height_confirmed(object_id: String, height_m: float, note: String) -> void:
	var override := Session.override_of(object_id)
	var reply: Dictionary = await Session.set_context_override(
		object_id, "buildings", bool(override.get("hidden", false)), height_m, note
	)
	if reply.has("error"):
		_height_dialog.show_error(Messages.of_error(reply))
		return
	_height_dialog.hide()


## A fly-to from the change report (T-156 B1): the orbit camera flies to the anchor and holds it. An added or changed object is selected
## once its tile loads; a removed one is marked where it stood for 5 s, and the selection is cleared (T-156 B1, fix round 6). The status
## line says how to follow the train again.
## Enter on an alignment row, or a double-click (T-162): the camera flies to the alignment's start, taken from its baked table, and holds
## there as a change report's anchor is held. The table is fetched first when it is not cached. A source row never gets here.
## Goes to the object a compare row named (T-206): when the row carries a span, the camera goes to the middle of that span in the
## second variant, not to the start of the whole design.
func _on_compare_fly_to(object_id: String) -> void:
	var span := _compare_dialog.framed_span()
	if span.is_empty():
		_on_layers_fly_to(object_id)
		return
	var table := Session.alignment_table(object_id)
	if table == null:
		table = await Session.fetch_alignment_table(object_id)
	if table == null or _camera_manager == null:
		return
	_camera_manager.fly_to_span(
		table.position64_at(float(span["after_start"])),
		table.position64_at(float(span["after_end"])),
		framing_offset_px(),
		free_view_rect().size,
		view_rect().size,
	)


func _on_layers_fly_to(alignment_id: String) -> void:
	var table := Session.alignment_table(alignment_id)
	if table == null:
		table = await Session.fetch_alignment_table(alignment_id)
	if table == null or _camera_manager == null:
		return
	_camera_manager.fly_to(table.position64_at(table.station_start()), framing_offset_px())


## Flies the orbit camera to `point` (base-relative, float64) and holds it there, framed in the part of the view the chrome leaves free
## (T-190: going to an issue).
func frame_point(point: PackedFloat64Array) -> void:
	if _camera_manager != null:
		_camera_manager.fly_to(point, framing_offset_px())


func _on_fly_to_requested(target: Dictionary) -> void:
	if _camera_manager == null:
		return
	var anchor: PackedFloat64Array = target["anchor"]
	_camera_manager.fly_to(anchor, framing_offset_px())
	EventBus.status_message.emit(tr("Camera held at the object. Press %s to follow the train again.") % _follow_key_text())
	if String(target["mode"]) == "removed":
		Session.selection().clear()
		if _context_field != null:
			_context_field.clear_selection()
			_context_field.show_pin(anchor, REPORT_PIN_S)
	elif _context_field != null:
		_context_field.request_select(String(target["id"]), SELECT_WAIT_S)


## The screen offset, in pixels from the view's centre (right and down positive), that puts a fly-to's target at the centre of the largest
## free rectangle of the view ([method free_view_rect]; T-199 item 1). Zero when nothing covers the view.
func framing_offset_px() -> Vector2:
	var free := free_view_rect()
	var only_view_bar := free_view_rect(false).size == Vector2(view_rect().size)  # the bar alone does not shift the centre
	if free.size == Vector2.ZERO or only_view_bar:
		return Vector2.ZERO
	return free.get_center() - Vector2(view_rect().size) * 0.5


## The widest horizontal interval (left, right) of `view` on the line `y` that no rectangle of `blocked` covers. Rectangles that miss the
## line or the view are ignored. Zero when everything is covered.
static func widest_free_span(view: Rect2, blocked: Array[Rect2], y: float) -> Vector2:
	var at_y: Array[Rect2] = []
	for rect: Rect2 in blocked:
		if y >= rect.position.y and y < rect.end.y:
			at_y.append(rect)
	return _widest_free_x(view, at_y)


## The widest x span of `view` that no rectangle of `blocked` covers, whatever their heights (T-199 item 1). Ties keep the leftmost.
static func _widest_free_x(view: Rect2, blocked: Array[Rect2]) -> Vector2:
	var cuts: Array[Vector2] = []
	for rect: Rect2 in blocked:
		var left := clampf(rect.position.x, view.position.x, view.end.x)
		var right := clampf(rect.end.x, view.position.x, view.end.x)
		if right > left:
			cuts.append(Vector2(left, right))
	cuts.sort_custom(func(a: Vector2, b: Vector2) -> bool: return a.x < b.x)
	var best := Vector2.ZERO
	var cursor := view.position.x
	for cut: Vector2 in cuts:
		if cut.x > cursor and cut.x - cursor > best.y - best.x:
			best = Vector2(cursor, cut.x)
		cursor = maxf(cursor, cut.y)
	if view.end.x - cursor > best.y - best.x:
		best = Vector2(cursor, view.end.x)
	return best


func _follow_key_text() -> String:
	for event: InputEvent in InputMap.action_get_events(FOLLOW_ACTION):
		if event is InputEventKey:
			return (event as InputEventKey).as_text_keycode()
	return FOLLOW_FALLBACK_KEY


func _has_changes(report: Dictionary) -> bool:
	return int(report.get("added_count", 0)) + int(report.get("changed_count", 0)) + int(report.get("removed_count", 0)) > 0


func _typed_overrides(entries: Array) -> Array[Dictionary]:
	var typed: Array[Dictionary] = []
	for entry: Variant in entries:
		if entry is Dictionary:
			typed.append(entry)
	return typed


func _name_of_source(source_id: String) -> String:
	for source: Dictionary in Session.sources():
		if String(source.get("id", "")) == source_id:
			return String(source.get("name", ""))
	return ""


func _kind_of_source(source_id: String) -> String:
	for source: Dictionary in Session.sources():
		if String(source.get("id", "")) == source_id:
			return String(source.get("kind", ""))
	return ""


## Whether a source of the project's listing has `source_id` (T-142).
func _is_listed_source(source_id: String) -> bool:
	for source: Dictionary in Session.sources():
		if String(source.get("id", "")) == source_id:
			return true
	return false


func _on_backend_error(_code: String, message: String) -> void:
	_last_backend_error = message


## The timeline panel's body becomes a tab bar: Timeline (the timeline bar, T-141) and Profile (T-137 B). The title bar goes, because the
## tab bar names the panel; the timeline's scroll does not scroll, since the slot is sized to its tab. The tab bar takes no keyboard focus,
## so the transport keys still reach the playback after a click on a tab (T-141).
func _build_bottom_tabs() -> void:
	var timeline := _panels[PANEL_TIMELINE] as DockPanel
	timeline.set_header_visible(false)
	timeline.scroll().vertical_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED

	_bottom_tabs = TabContainer.new()
	_bottom_tabs.name = "BottomTabs"
	_bottom_tabs.theme_type_variation = &"BottomTabs"
	_bottom_tabs.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_bottom_tabs.size_flags_vertical = Control.SIZE_EXPAND_FILL
	# The tab bar takes the focus, so the Timeline and Profile tabs are reachable by Tab and switched by the arrows (T-162).
	_bottom_tabs.get_tab_bar().focus_mode = Control.FOCUS_ALL
	# The panel's own text line is not shown any more: the timeline bar is the Timeline tab's content (T-141).
	timeline.placeholder_label().visible = false
	_timeline_bar = TimelineBar.new()
	_timeline_bar.name = "Timeline"
	_timeline_bar.run_chosen.connect(_on_run_chosen)
	_timeline_bar.run_text_changed.connect(_show_status_train)
	_bottom_tabs.add_child(_timeline_bar)
	_profile_panel = ProfilePanel.new()
	_profile_panel.name = "Profile"
	_bottom_tabs.add_child(_profile_panel)
	_history_panel = HistoryPanel.new()
	_bottom_tabs.add_child(_history_panel)
	_bottom_tabs.set_tab_title(_BOTTOM_TAB_INDEX[BOTTOM_TAB_TIMELINE], tr("Ride", "bottom tab"))
	_bottom_tabs.set_tab_title(_BOTTOM_TAB_INDEX[BOTTOM_TAB_PROFILE], tr("Profile"))
	_bottom_tabs.set_tab_title(_BOTTOM_TAB_INDEX[BOTTOM_TAB_HISTORY], tr("History"))
	timeline.body().add_child(_bottom_tabs)
	_bottom_tabs.tab_changed.connect(_on_bottom_tab_changed)
	_more_tabs = MenuButton.new()
	_more_tabs.name = "MoreTabs"
	_more_tabs.flat = true
	_more_tabs.focus_mode = Control.FOCUS_ALL
	_more_tabs.theme_type_variation = &"ViewBarMenu"
	_more_tabs.text = tr("More ▾", "bottom tabs")
	_more_tabs.tooltip_text = tr("The other tabs of this panel")
	_more_tabs.visible = false
	_more_tabs.get_popup().id_pressed.connect(func(index: int) -> void:
		_bottom_tabs.set_tab_hidden(index, false)  # a hidden tab cannot be the current one
		_bottom_tabs.current_tab = index
		_bottom_tabs.get_tab_bar().grab_focus())
	_bottom_tabs.get_tab_bar().add_child(_more_tabs)
	_bottom_tabs.resized.connect(_queue_tab_row)
	_timeline_bar.head().minimum_size_changed.connect(_queue_tab_row)


func _queue_tab_row() -> void:
	if _tab_row_queued:
		return
	_tab_row_queued = true
	_fit_tab_row.call_deferred()


## Puts the transport beside the tabs, and the tabs there is no room for into the menu More (T-351). The chosen tab is always in the row.
func _fit_tab_row() -> void:
	_tab_row_queued = false
	if not is_inside_tree():
		return
	var bar := _bottom_tabs.get_tab_bar()
	var count := _bottom_tabs.get_tab_count()
	var current := _bottom_tabs.current_tab
	var room := _bottom_tabs.size.x
	if current == _BOTTOM_TAB_INDEX[BOTTOM_TAB_TIMELINE]:
		var least := _tab_width(bar, current) + _more_tabs.get_combined_minimum_size().x
		room -= _timeline_bar.fit_head(room - least)
	room -= _place_tab_head(bar, current)
	var widths := PackedFloat32Array()
	var all := 0.0
	for index in count:
		widths.append(_tab_width(bar, index))
		all += widths[index]
	var fits := all <= room
	var left := room - widths[current] - (0.0 if fits else _more_tabs.get_combined_minimum_size().x)
	var popup := _more_tabs.get_popup()
	popup.clear()
	for index in count:
		var shown := index == current or fits
		if not shown and popup.item_count == 0 and widths[index] <= left:
			left -= widths[index]
			shown = true
		if _bottom_tabs.is_tab_hidden(index) == shown:
			_bottom_tabs.set_tab_hidden(index, not shown)
		if not shown:
			popup.add_item(_bottom_tabs.get_tab_title(index), index)
	_more_tabs.visible = popup.item_count > 0
	var end := 0.0
	for index in count:
		if not _bottom_tabs.is_tab_hidden(index):
			end += widths[index]
	_more_tabs.size = _more_tabs.get_combined_minimum_size()
	_more_tabs.position = Vector2(end, (bar.size.y - _more_tabs.size.y) * 0.5).round()
	_timeline_bar.place_head(bar.size.y)


## Puts the controls a page offers with `tab_head() -> Control` at the right end of the row, and hides those of the other pages (T-359).
## Returns the width they take.
func _place_tab_head(bar: TabBar, current: int) -> float:
	var taken := 0.0
	for index in _bottom_tabs.get_tab_count():
		var page := _bottom_tabs.get_tab_control(index)
		if not page.has_method(&"tab_head"):
			continue
		var head: Control = page.call(&"tab_head")
		if head.get_parent() != bar:
			head.reparent(bar, false)
			head.minimum_size_changed.connect(_queue_tab_row)
		head.visible = index == current
		if head.visible:
			if page.has_method(&"fit_tab_head"):
				page.call(&"fit_tab_head", bar.size.x - _tab_width(bar, index) - _more_tabs.get_combined_minimum_size().x - TAB_HEAD_GAP_PX)
			head.size = head.get_combined_minimum_size()
			head.position = Vector2(bar.size.x - head.size.x, (bar.size.y - head.size.y) * 0.5).round()
			taken = head.size.x + TAB_HEAD_GAP_PX + _bottom_tabs.size.x - bar.size.x
	return taken


static func _tab_width(bar: TabBar, index: int) -> float:
	var font := bar.get_theme_font(&"font")
	var text := font.get_string_size(bar.get_tab_title(index), HORIZONTAL_ALIGNMENT_LEFT, -1, bar.get_theme_font_size(&"font_size")).x
	return ceilf(text) + maxf(bar.get_theme_stylebox(&"tab_selected").get_minimum_size().x, bar.get_theme_stylebox(&"tab_unselected").get_minimum_size().x) \
		+ bar.get_theme_constant(&"tab_separation")


## The global rectangle of the tab at `index`, or of the menu that holds it while the row has no room for it.
func bottom_tab_rect(index: int) -> Rect2:
	if _bottom_tabs.is_tab_hidden(index):
		return _more_tabs.get_global_rect()
	var bar := _bottom_tabs.get_tab_bar()
	var rect := bar.get_tab_rect(index)
	rect.position += bar.get_global_rect().position
	return rect


## The menu of the tabs the row has no room for.
func more_tabs() -> MenuButton:
	return _more_tabs


## The tabs' sizing for a style: the margins the tab bar and its page share.
func _fit_bottom_tabs(floating: bool) -> void:
	if _bottom_tabs == null:
		return
	var timeline := _panels[PANEL_TIMELINE] as DockPanel
	var margin := _PILL_TABS_MARGIN_PX if floating else _BOTTOM_MARGIN_PX
	timeline.set_body_margins_px(margin, margin)
	_queue_tab_row()


## The height of the bottom slot (docked) or of the timeline pill (floating) for the selected tab (T-137 B, T-141).
func _bottom_height(floating: bool) -> float:
	if _bottom_tabs != null and _bottom_tabs.current_tab == _BOTTOM_TAB_INDEX[BOTTOM_TAB_PROFILE]:
		return _profile_h
	if _bottom_tabs != null and _added_heights.has(_bottom_tabs.current_tab):
		var wanted: Array = _added_heights[_bottom_tabs.current_tab]
		return maxf(minf(wanted[0], float(wanted[1]) * size.y), PROFILE_H)
	if _bottom_tabs != null and _bottom_tabs.current_tab >= _BOTTOM_TAB_INDEX[BOTTOM_TAB_HISTORY]:
		return PROFILE_H
	if not floating:
		return DOCK_BOTTOM_H
	return TIMELINE_PILL_H


func _on_bottom_tab_changed(_tab: int) -> void:
	_queue_relayout()
	_queue_tab_row()


func _place(node: Control, slot: Control, floating: bool) -> void:
	var target: Control = _floating_layer if floating else slot
	if node.get_parent() != target:
		node.reparent(target, false)
	if not floating:
		node.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)


func _queue_relayout() -> void:
	if _relayout_queued:
		return
	_relayout_queued = true
	_relayout.call_deferred()


func _relayout() -> void:
	_relayout_queued = false
	if not is_node_ready() or _preset == null:
		return
	if _start_page != null:
		_start_page.place.call_deferred()
		_save_notice.place.call_deferred()
	var width := size.x
	var height := size.y
	if not _chrome_visible:
		_set_rect(_view_container, Rect2(0.0, 0.0, width, height))
		_place_view_pages(Rect2(0.0, 0.0, width, height))
		_place_diagnostics_legend(FLOAT_MARGIN, height - FLOAT_MARGIN)
		place_corner_card()
		return

	var status_h := _status_bar.get_combined_minimum_size().y
	_set_rect(_status_bar, Rect2(0.0, height - status_h, width, status_h))
	var ribbon_min := _ribbon.get_combined_minimum_size()

	var inner := Rect2()
	var ribbon_bottom := 0.0
	var legend_left := FLOAT_MARGIN
	var legend_bottom := height - FLOAT_MARGIN
	if _preset.panel_mode == UiPreset.PanelMode.DOCKED:
		var ribbon_h := ribbon_min.y
		var middle_h := height - ribbon_h - status_h
		# A side card may widen its column while it is shown (T-214 B, contract 10); the view keeps the placer's least width, and the
		# bottom panel under it its own.
		var view_min := maxf(SideCards.DOCKED_VIEW_MIN_W, _panels[PANEL_TIMELINE].get_combined_minimum_size().x)
		var left_w := _side_cards.docked_width(SideCards.Column.LEFT, DOCK_LEFT_W, width - DOCK_RIGHT_W - view_min)
		var right_w := _side_cards.docked_width(SideCards.Column.RIGHT, DOCK_RIGHT_W, width - left_w - view_min)
		var centre_w := width - left_w - right_w
		var bottom_h := minf(_bottom_height(false), maxf(middle_h - VIEW_MIN_H, PROFILE_MIN_H))
		_set_rect(_ribbon_slot, Rect2(0.0, 0.0, width, ribbon_h))
		_set_rect(_left_slot, Rect2(0.0, ribbon_h, left_w, middle_h))
		var issues_h := floorf(middle_h * _issues_share()) if _issues_panel.visible else 0.0
		_set_rect(_right_slot, Rect2(width - right_w, ribbon_h, right_w, middle_h - issues_h))
		if _issues_panel.visible:
			_set_rect(_issues_panel, Rect2(width - right_w, ribbon_h + middle_h - issues_h, right_w, issues_h))
		_set_rect(_bottom_slot, Rect2(left_w, height - status_h - bottom_h, centre_w, bottom_h))
		inner = Rect2(left_w, ribbon_h, centre_w, middle_h - bottom_h)
		_side_cards.place_docked(SideCards.Column.LEFT, _left_slot, _panels[PANEL_LAYERS], _opacity, _preset.corner_radius_px)
		_side_cards.place_docked(SideCards.Column.RIGHT, _right_slot, _panels[PANEL_INSPECTOR], _opacity, _preset.corner_radius_px)
		ribbon_bottom = ribbon_h
		legend_left = inner.position.x + FLOAT_MARGIN
		legend_bottom = inner.end.y - FLOAT_MARGIN
	else:
		var bar_w := minf(ribbon_min.x, width - 2.0 * FLOAT_MARGIN)
		_set_rect(_ribbon, Rect2((width - bar_w) * 0.5, FLOAT_MARGIN, bar_w, ribbon_min.y))
		var top := FLOAT_MARGIN * 2.0 + ribbon_min.y
		var bottom := height - status_h - FLOAT_MARGIN
		var card_w := floating_card_width(width)
		_set_rect(_panels[PANEL_LAYERS], Rect2(FLOAT_MARGIN, top, card_w, bottom - top))
		var issues_card_h := floorf((bottom - top - FLOAT_MARGIN) * _issues_share()) if _issues_panel.visible else 0.0
		var inspector_h := bottom - top - (issues_card_h + FLOAT_MARGIN if _issues_panel.visible else 0.0)
		_set_rect(_panels[PANEL_INSPECTOR], Rect2(width - FLOAT_MARGIN - card_w, top, card_w, inspector_h))
		var pill_x := FLOAT_MARGIN * 2.0 + card_w
		var pill_h := _bottom_height(true)
		_set_rect(_panels[PANEL_TIMELINE], Rect2(pill_x, bottom - pill_h, width - 2.0 * pill_x, pill_h))
		if _issues_panel.visible:
			_set_rect(_issues_panel, Rect2(width - FLOAT_MARGIN - card_w, bottom - issues_card_h, card_w, issues_card_h))
		# The side cards: one column right of the Layers card and one left of the Inspector card, above the pill (T-214 B, contract 10).
		# The left one starts under the view bar, which keeps its place (T-348).
		_side_cards.place_floating(_floating_layer, FLOAT_MARGIN + card_w + SideCards.GAP_PX, width - FLOAT_MARGIN - card_w - SideCards.GAP_PX,
			top, bottom - pill_h - SideCards.GAP_PX, _opacity, _preset.corner_radius_px, _ribbon.view_bar().get_combined_minimum_size().y + FLOAT_MARGIN)
		# The side cards float over the 3D view, so a page in the view's place hides them until the view is back (T-221 A).
		if not _world_shown():
			for side: SideCards.Column in [SideCards.Column.LEFT, SideCards.Column.RIGHT]:
				for card: Dictionary in _side_cards.shown(side):
					(card["dock"] as DockPanel).visible = false
		inner = Rect2(0.0, ribbon_bottom, width, height - ribbon_bottom - status_h)
		# The floating Layers card fills the left column down to the timeline pill, so the legend sits right of it, above the pill.
		legend_left = FLOAT_MARGIN + card_w + FLOAT_MARGIN
		legend_bottom = bottom - pill_h - FLOAT_MARGIN
	# Data-driven: the preset says whether the view fills the window; otherwise it takes what the docks leave.
	var view_rect := Rect2(0.0, 0.0, width, height) if _preset.viewport_full_bleed else inner
	_set_rect(_view_container, view_rect)
	_place_view_pages(view_rect)
	_place_view_bar(Vector2(legend_left, maxf(view_rect.position.y, _ribbon.get_rect().end.y if _preset.viewport_full_bleed else 0.0) + FLOAT_MARGIN))
	_place_diagnostics_legend(legend_left, legend_bottom)
	place_corner_card()


## Every page of [method add_view_page] takes the 3D view's rectangle, shown or not, so a page shown later is already in place (T-221 A).
func _place_view_pages(rect: Rect2) -> void:
	for page: Control in _view_pages.values():
		if is_instance_valid(page):
			_set_rect(page, rect)


## The issue list (T-190): its panel, hidden until the Checks group's count button shows it. Docked, it takes the lower part of the right
## column under the Inspector; floating, it is a card in the lower part of the Inspector's column, and the Inspector card shortens.
func _build_issue_list() -> void:
	_issues_panel = DockPanel.create(PANEL_ISSUES, tr("Issues"), "")
	_issues_panel.placeholder_label().visible = false
	_issue_list = IssueList.new()
	_issues_panel.body().add_child(_issue_list)
	_issue_list.setup(_checks)
	_issue_list.close_requested.connect(show_issue_list.bind(false))
	EventBus.project_changed.connect(_issue_list.set_filter.bind("object", ""))
	_check_report = CheckReportView.beside(_issue_list, _checks)
	_check_report.shown_changed.connect(_relayout)
	_issue_list.set_details_size(_settings.issue_details_size())
	_issue_list.details_resized.connect(func(sizes: Vector2) -> void:
		_settings.set_issue_details_size(sizes)
		_settings.save())
	_issues_panel.visible = false
	_chrome.add_child(_issues_panel)


func _issues_share() -> float:
	return REPORT_DOCK_SHARE if _check_report.visible else ISSUES_DOCK_SHARE


func _place_issue_list(floating: bool) -> void:
	var target: Control = _floating_layer if floating else _chrome
	if _issues_panel.get_parent() != target:
		_issues_panel.reparent(target, false)


## The windows of the checks' controls (T-190): while one is open the keys are the dialog's.
func _checks_windows() -> Array[Window]:
	var windows: Array[Window] = []
	if _issue_list != null:
		windows.append_array(_issue_list.windows())
		windows.append_array(_check_report.windows())
	if _ribbon != null and _ribbon.checks_group() != null:
		windows.append_array(_ribbon.checks_group().windows())
	return windows


func checks() -> ChecksSession:
	return _checks


func issue_list() -> IssueList:
	return _issue_list


func check_report() -> CheckReportView:
	return _check_report


func issues_panel() -> DockPanel:
	return _issues_panel


## Shows or hides the issue list (T-190). Shown, it takes the keys, on its rows (contract item 1: in the F6 cycle).
func show_issue_list(on: bool) -> void:
	if _issues_panel.visible == on:
		return
	_issues_panel.visible = on
	_findings.visible = not on
	_relayout()
	if on:
		_issue_list.refresh()
		if _check_report.visible:
			_check_report.fetch()
		_focus.focus(REGION_ISSUES)
	elif _focus.current() == REGION_ISSUES or _focus.current().is_empty():
		_focus.focus(REGION_VIEW)


## The list of issues with those of one object (T-349).
func _show_issues_of(object_id: String) -> void:
	show_issue_list(true)
	if _check_report.visible:
		_check_report.show_report(false)
	_issue_list.set_filter("object", object_id)


func is_issue_list_open() -> bool:
	return _issues_panel.visible


func toggle_issue_list() -> void:
	show_issue_list(not _issues_panel.visible)


## The cameras and the menu of the view at its upper left corner (T-347), while the 3D view is shown.
func _place_view_bar(at: Vector2) -> void:
	var bar := _ribbon.view_bar()
	bar.visible = _world_shown()
	_set_rect(bar, Rect2(at, bar.get_combined_minimum_size()))


## The Diagnostics legend's card, with its left edge at `left` and its bottom edge at `bottom` (T-144 C). The anchor is the 3D view's lower-left
## corner, moved clear of the floating Layers card in the floating style.
func _place_diagnostics_legend(left: float, bottom: float) -> void:
	if _diagnostics_legend == null:
		return
	var card := _diagnostics_legend.get_combined_minimum_size()
	_set_rect(_diagnostics_legend, Rect2(left, bottom - card.y, card.x, card.y))


## The width of a floating card in a window `window_width` wide (T-141): [constant FLOAT_CARD_W] at and above
## [constant FLOAT_CARD_WIDE_WINDOW_W], [constant FLOAT_CARD_NARROW_W] at and below [constant FLOAT_CARD_MIN_WINDOW_W], linear between.
static func floating_card_width(window_width: float) -> float:
	var t := clampf(
		(window_width - FLOAT_CARD_MIN_WINDOW_W) / (FLOAT_CARD_WIDE_WINDOW_W - FLOAT_CARD_MIN_WINDOW_W), 0.0, 1.0
	)
	return lerpf(FLOAT_CARD_NARROW_W, FLOAT_CARD_W, t)


func _set_rect(control: Control, rect: Rect2) -> void:
	control.set_anchors_preset(Control.PRESET_TOP_LEFT)
	control.position = rect.position
	control.size = rect.size


## The File-group shortcut for a key press, or &"" when the key is not one or may not fire now (T-145 B): a text field has the
## focus, a dialog or the Recent menu is open, or a project switch is in flight.
func file_command_for_key(event: InputEventKey) -> StringName:
	var action := ProjectFiles.action_for_key(event)
	if action.is_empty() or not shortcuts_allowed():
		return &""
	return FILE_SHORTCUTS[action]


## The history action a key press asks for (T-166 B1): Ctrl+Z undoes, and Ctrl+Y or Ctrl+Shift+Z redoes. Only a press that is not a
## key repeat counts, and Alt or Meta held makes it another shortcut. Returns &"" when the key is none of them.
static func history_action_for_key(event: InputEventKey) -> StringName:
	if not event.pressed or event.echo or event.alt_pressed or event.meta_pressed or not event.ctrl_pressed:
		return &""
	if event.keycode == KEY_Z:
		return HISTORY_REDO if event.shift_pressed else HISTORY_UNDO
	if event.keycode == KEY_Y and not event.shift_pressed:
		return HISTORY_REDO
	return &""


## The history shortcut for a key press, or &"" when it is not one or may not fire now (T-166 B1). The same gate as the other shortcuts
## ([method shortcuts_allowed]): a LineEdit or a TextEdit has the focus, a dialog is open, or a project switch is in flight. A focused text
## field therefore keeps its own undo.
func history_command_for_key(event: InputEventKey) -> StringName:
	var action := history_action_for_key(event)
	if action.is_empty() or not shortcuts_allowed():
		return &""
	return action


## Runs a history action: the session undoes or redoes the last change, and its panes follow the `document.changed` event.
func _run_history(action: StringName) -> void:
	if action == HISTORY_UNDO:
		Session.undo()
	else:
		Session.redo()


## The transport action a key press asks for (T-141), or &"" when it asks for none: Space toggles, the arrows step (Shift for ten
## seconds, Ctrl for the previous and next stop), Home and End go to the ends, and `[` and `]` slow down and speed up. Only a press
## counts, and an arrow key may repeat while it is held. `[` and `]` match the character typed, whatever modifiers made it: on the Czech
## layout they are AltGr+F and AltGr+G, which Godot reports with Ctrl and Alt held.
static func transport_action_for_key(event: InputEventKey) -> StringName:
	if not event.pressed:
		return &""
	for action: StringName in TRANSPORT_ACTIONS:
		if event.is_action_pressed(action, _REPEATING_TRANSPORT_ACTIONS.has(action), true):
			return TRANSPORT_ACTIONS[action]
	# `[` and `]` match the character typed, whatever modifiers made it: on the Czech layout they are AltGr+F and AltGr+G (T-141).
	if event.echo or not event.pressed:
		return &""
	match event.unicode:
		UNICODE_BRACKET_LEFT:
			return TRANSPORT_SLOWER
		UNICODE_BRACKET_RIGHT:
			return TRANSPORT_FASTER
	return &""


## The File shortcuts and the transport keys (T-145 B, T-141). The File key is handled first; then a transport key goes to the bound
## playback. Both keep to [method shortcuts_allowed], so neither fires in a text field, under an open dialog or popover, or during a
## project switch. A key with no bound playback is left to the rest of the application.
func _unhandled_key_input(event: InputEvent) -> void:
	if not (event is InputEventKey):
		return
	var key := event as InputEventKey
	if _region_key(key):
		get_viewport().set_input_as_handled()
		return
	var command := file_command_for_key(key)
	if not command.is_empty():
		get_viewport().set_input_as_handled()
		_on_command(command)
		return
	var history := history_command_for_key(key)
	if not history.is_empty():
		get_viewport().set_input_as_handled()
		_run_history(history)
		return
	if _source_key(key):
		get_viewport().set_input_as_handled()
		return
	if _view_key(key):
		get_viewport().set_input_as_handled()
		return
	if _follow_key(key):
		get_viewport().set_input_as_handled()
		return
	if _ribbon_key(key):
		get_viewport().set_input_as_handled()
		return
	if _transport_key(key):
		get_viewport().set_input_as_handled()


## Runs the transport call of a transport key (T-141), when the view has the keys (T-162). Returns true when it took the key.
func _transport_key(key: InputEventKey) -> bool:
	var transport := transport_action_for_key(key)
	if transport.is_empty() or not is_instance_valid(_playback) or not _playback.is_bound() or not _view_keys_allowed():
		return false
	# T-175: in the plan view Space is the pan modifier (Space+drag), so the play toggle leaves it to the plan view there.
	if transport == TRANSPORT_TOGGLE and _camera_manager != null and _camera_manager.mode() == CameraManager.Mode.PLAN:
		return false
	_run_transport(transport)
	return true


## The keys that move between the regions and that the view takes back (T-162): F6 and Shift+F6 move to the next or previous region, and
## Esc returns the focus to the view from any other region. Neither works while a dialog or a menu is open; F6 works from a text field,
## which loses the focus without committing (the Inspector abandons its edit before the key reaches here). Returns true when taken.
func _region_key(key: InputEventKey) -> bool:
	if not key.pressed or key.echo or key.alt_pressed or key.ctrl_pressed or key.meta_pressed or _modal_open():
		return false
	if key.keycode == KEY_F6:
		# Taken only when a region moved: a key that moved nothing goes on to the controls (T-162).
		return _focus.previous() if key.shift_pressed else _focus.next()
	if key.keycode == KEY_ESCAPE and not key.shift_pressed and _focus.current() != REGION_VIEW:
		_focus.focus(REGION_VIEW)
		return true
	return false


## The ribbon's shortcuts (T-162): each command's input action, matched here and not by the button. The camera commands are view keys,
## so they act only while the view has the focus; the others act wherever the File shortcuts do. Returns true when a command ran.
func _ribbon_key(key: InputEventKey) -> bool:
	if not key.pressed or key.echo:
		return false
	var command := _ribbon.command_for_key(key)
	if command.is_empty() or not _ribbon.is_command_enabled(command):
		return false
	# The camera commands and the source boundaries (B) are view keys: they act only while the view has the focus (T-162).
	if Ribbon.CAMERA_COMMANDS.has(command) or command == Ribbon.CMD_SOURCE_BOUNDARIES:
		if not _view_keys_allowed():
			return false
	elif not shortcuts_allowed():
		return false
	# Through the ribbon's signal (T-202), so a command an addon carries out (the Measure tool's M) reaches it as its button would.
	_ribbon.command_invoked.emit(command)
	return true


## Tab and Shift+Tab stay inside the focused region, and a left press takes the focus to the region it lands in (T-162). Both run before the
## GUI, so Godot's own Tab navigation, which would leave the region, never sees the key. Neither works while a dialog or a menu is open.
func _input(event: InputEvent) -> void:
	if _focus == null or event is InputEventMouseMotion or _modal_open():
		return
	if _command_key(event):
		get_viewport().set_input_as_handled()
		return
	if _command_field.is_open():
		var beside := event as InputEventMouseButton
		if beside == null or not beside.pressed or beside.button_index > MOUSE_BUTTON_MIDDLE or _command_field.get_global_rect().has_point(beside.global_position):
			return
		_command_field.close(false)
	var key := event as InputEventKey
	if key != null:
		if key.pressed and not key.echo and key.keycode == KEY_TAB and not (key.ctrl_pressed or key.alt_pressed or key.meta_pressed):
			var focused := get_viewport().gui_get_focus_owner()
			if focused == null or focused.get_window() == get_window():
				_focus.cycle(not key.shift_pressed)
				get_viewport().set_input_as_handled()
		# F6 moves between the regions from a text field too, and a focused LineEdit takes the keys it does not act on before the unhandled
		# input sees them, so F6 is offered here, before the GUI (T-162).
		elif key.keycode == KEY_F6 and _region_key(key):
			get_viewport().set_input_as_handled()
		# The arrows step the run while the view has the focus. Godot's own focus navigation takes a plain arrow before the unhandled
		# input sees it, so the arrows are offered here, before the GUI (T-162).
		elif (key.keycode == KEY_LEFT or key.keycode == KEY_RIGHT) and _transport_key(key):
			get_viewport().set_input_as_handled()
		return
	var press := event as InputEventMouseButton
	if press != null and press.pressed and press.button_index == MOUSE_BUTTON_LEFT:
		_focus_at(press.global_position)


## Ctrl+K opens the command field, from a text field too (T-352).
func _command_key(event: InputEvent) -> bool:
	var key := event as InputEventKey
	if key == null or not key.pressed or key.echo:
		return false
	if key.keycode == KEY_K and key.ctrl_pressed and not (key.alt_pressed or key.shift_pressed or key.meta_pressed):
		open_command_field()
		return true
	return false


## Opens the command field over the field of the header, or in the Sandbox style, which has none, under the command bar.
func open_command_field() -> void:
	if _modal_open():
		return
	var button := _ribbon.search_button()
	if button.is_visible_in_tree():
		_command_field.open(button.get_global_rect().end.x, button.get_global_rect().position.y)
	else:
		_command_field.open((size.x + CommandField.WIDTH_PX) * 0.5, _ribbon.get_global_rect().end.y + 8.0)


func command_field() -> CommandField:
	return _command_field


## The stops of the run that is played.
func _run_stops() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	if _playback == null or _playback.run_table() == null:
		return out
	for stop: Dictionary in _playback.stop_times():
		var at: Dictionary = stop["stop"]
		if not String(at.get("name", "")).strip_edges().is_empty():
			out.append({"name": String(at["name"]), "station": float(at["station_m"]), "alignment_id": _playback.alignment_id()})
	return out


## The track a typed kilometre is on: the selected one, else the one the view shows ([member shown_track]).
func _asked_track() -> Dictionary:
	var wanted := Session.selection().id() if Session.selection().kind() == SelectionState.KIND_ALIGNMENT else ""
	if wanted.is_empty() and shown_track.is_valid():
		wanted = shown_track.call()
	for alignment: Dictionary in Session.alignments():
		if String(alignment.get("alignment_id", "")) == wanted:
			return alignment
	return {}


## The focus moves to the region under `at`, and to the control under it when that takes the focus (T-162). A press on a control that
## keeps the view's focus (a transport control, the scrub) returns the focus to the view once the press has taken it, so the arrow keys
## still step the run.
func _focus_at(at: Vector2) -> void:
	var region := _region_at(at)
	if region.is_empty():
		return
	if region == REGION_VIEW:
		_focus.focus(REGION_VIEW)
		return
	var was_view := _focus.current() == REGION_VIEW
	var target := _focusable_at(region, at)
	_pointer_focus = true
	if target == null:
		_focus.focus(region)
	elif was_view and target.has_meta(KEEPS_VIEW_FOCUS_META):
		_keep_view_focus.call_deferred()
	else:
		target.grab_focus()
	_pointer_focus = false


func _keep_view_focus() -> void:
	_focus.focus(REGION_VIEW)


## The region under `at` (T-162): the smallest visible region whose rectangle holds the point. The view fills the window in the Sandbox
## style, so a panel that floats over it is the smaller rectangle and wins; a point in no region answers `&""`.
func _region_at(at: Vector2) -> StringName:
	var found := &""
	var found_area := INF
	for region: StringName in _focus.names():
		var region_root := _focus.root(region)
		if not region_root.is_visible_in_tree():
			continue
		var rect := region_root.get_global_rect()
		if rect.has_point(at) and rect.get_area() < found_area:
			found = region
			found_area = rect.get_area()
	return found


## The focusable control of `region` under `at`: the last one in tree order, which is the deepest, or null.
func _focusable_at(region: StringName, at: Vector2) -> Control:
	var found: Control = null
	for control: Control in _focus.focusables(region):
		if control.get_global_rect().has_point(at):
			found = control
	return found


## Makes the transport call of `action` (see [method transport_action_for_key]).
func _run_transport(action: StringName) -> void:
	match action:
		TRANSPORT_TOGGLE:
			_playback.toggle()
		TRANSPORT_STEP_BACK:
			_playback.step(-STEP_S)
		TRANSPORT_STEP_FORWARD:
			_playback.step(STEP_S)
		TRANSPORT_JUMP_BACK:
			_playback.step(-JUMP_S)
		TRANSPORT_JUMP_FORWARD:
			_playback.step(JUMP_S)
		TRANSPORT_PREVIOUS_STOP:
			_playback.previous_stop()
		TRANSPORT_NEXT_STOP:
			_playback.next_stop()
		TRANSPORT_START:
			_playback.seek(0.0)
		TRANSPORT_END:
			_playback.seek(_playback.duration())
		TRANSPORT_SLOWER:
			_playback.slower()
		TRANSPORT_FASTER:
			_playback.faster()


## The source keys (T-142). Delete removes the selected source, after the confirmation. Ctrl+Shift+D opens the Data sources popover, as
## the Sources button does, while that button is shown. Both keep to [method shortcuts_allowed]. Returns true when the key was taken.
func _source_key(key: InputEventKey) -> bool:
	if not key.pressed or key.echo or not _source_keys_allowed():
		return false
	if key.keycode == KEY_DELETE and not (key.ctrl_pressed or key.shift_pressed or key.alt_pressed or key.meta_pressed):
		var selected := Session.selection()
		if selected.kind() != SelectionState.KIND_SOURCE or not _is_listed_source(selected.id()):
			return false
		request_remove_source(selected.id())
		return true
	if key.keycode == KEY_D and key.ctrl_pressed and key.shift_pressed and not (key.alt_pressed or key.meta_pressed):
		if not _status_sources.visible:
			return false
		show_data_sources()
		return true
	return false


## The View key (T-144 A): V cycles the Mode menu's modes, as the Mode button's tooltip names it. Keeps to [method shortcuts_allowed].
## Returns true when the key was taken.
func _view_key(key: InputEventKey) -> bool:
	if not key.is_action_pressed(&"shell_view_mode", false, true) or not _view_keys_allowed():
		return false
	cycle_view_mode()
	return true


## The camera's follow key (F, T-162): it goes through the gate, and only while the view has the focus. The change report's own F key
## reaches the camera by [method CameraManager.forward_input] directly, as it did.
func _follow_key(key: InputEventKey) -> bool:
	if not key.is_action_pressed(FOLLOW_ACTION, false, true) or not _view_keys_allowed() or _camera_manager == null:
		return false
	_camera_manager.forward_input(key)
	return true


## Whether a keyboard shortcut may fire now (T-145 B): not while a text field has the focus, a dialog or the Recent menu or the Data
## sources popover is open, or a project switch is in flight. The File shortcuts, the transport keys and the source keys share this gate.
## The removal confirmation and the Layers panel's context menu count as dialogs (T-142).
func shortcuts_allowed() -> bool:
	var focus := get_viewport().gui_get_focus_owner()
	if focus is LineEdit or focus is TextEdit:
		return false
	return not _modal_open()


## Whether a dialog, a menu, a popover or a project switch holds the keyboard (T-141, T-145 B, T-162): the File shortcuts, the view keys
## and the region keys all wait for it. The run picker's and the rate menu's popups count, as menus do.
func _modal_open() -> bool:
	if _project_files.is_busy():
		return true
	for window: Window in [_export_dialog, _import_dialog, _settings_dialog, _project_files.recent_menu(), _remove_dialog, _layers_panel.context_menu(),
			_variants_dialog, _compare_dialog, _stages_dialog, _ifc_export_dialog, _gltf_export_dialog, _setting_out_dialog]:
		if window.visible:
			return true
	if _ribbon.has_open_menu():
		return true
	for window: Window in _project_files.windows():
		if window.visible:
			return true
	if _data_popover.visible:
		return true
	for window: Window in _checks_windows() + _references.windows():
		if window.visible:
			return true
	return _timeline_bar != null and (_timeline_bar.run_picker().get_popup().visible or _timeline_bar.rate_menu().get_popup().visible)


## The view keys (T-162): the transport keys, V and the camera keys act only while the view has the focus, and no dialog, menu or text field
## holds the keyboard. A page in the view's place (T-221 A) takes the view's focus region, and the view keys do not act on it.
func _view_keys_allowed() -> bool:
	return _focus != null and _world_shown() and _focus.current() == REGION_VIEW and shortcuts_allowed()


## The keys that act on the selected source, Delete and Ctrl+Shift+D (T-162): they act while the view or the Layers panel has the focus, where
## the selection is the one the user sees, and no dialog, menu or text field holds the keyboard. The view counts only while it is shown
## (T-221 A).
func _source_keys_allowed() -> bool:
	if _focus == null or not shortcuts_allowed():
		return false
	return _focus.current() == REGION_LAYERS or (_focus.current() == REGION_VIEW and _world_shown())


func _on_file_busy_changed(busy: bool) -> void:
	_ribbon.set_group_enabled(Ribbon.FILE_GROUP, not busy)


## A joined connection replaced the backend's project (F70): the File group reloads the scene to mirror it.
func _on_project_switched_elsewhere() -> void:
	_project_files.follow_switch()


func _on_project_state_changed() -> void:
	var state := Session.project_state()
	_ribbon.set_project_open(not String(state.get("project_id", "")).is_empty())
	_ribbon.set_project_name(String(state.get("name", "")))
	_window_title = ProjectFiles.window_title(String(state.get("name", "")), bool(state.get("dirty", false)), bool(state.get("read_only", false)))
	# The "Saved <name>" line does not outlive the change that makes the project dirty again (review item 8).
	if bool(state.get("dirty", false)) and status_message_text() == ProjectFiles.saved_text() % String(state.get("name", "")):
		show_message("")
	get_window().title = _window_title
	_refresh_status()


## The status line of a project opened with `count` warnings: "Opened with 1 warning…", "Opened with 2 warnings…".
static func open_warnings_text(count: int) -> String:
	return TranslationServer.translate_plural("Opened with %s warning — see Data sources", "Opened with %s warnings — see Data sources", count) % Fmt.count(count)


## What a shell says about the switch that made it (T-145 B): the warnings of an open, then the status note of an assistant's switch
## (F70), then a sentence that a failed open, run import or restart left for it (decision 3). The later one is the more important,
## so it is shown last, in the status bar, and a failed sentence also in the message dialog. A start-up open calls it once its
## project is open.
func show_switch_notices() -> void:
	var warnings := Session.project_warnings()
	if not warnings.is_empty():
		show_message(open_warnings_text(warnings.size()))
	var status := Session.take_pending_status()
	if not status.is_empty():
		show_message(status)
	var pending := Session.take_pending_message()
	if not pending.is_empty():
		_project_files.show_failure(pending)


func _on_command(id: StringName) -> void:
	match id:
		Ribbon.CMD_FILE_NEW:
			_project_files.new_project()
		Ribbon.CMD_FILE_OPEN:
			_project_files.open_project()
		Ribbon.CMD_FILE_SAVE:
			_project_files.save_project()
		Ribbon.CMD_FILE_SAVE_AS:
			_project_files.save_project_as()
		Ribbon.CMD_FILE_OPEN_RUN:
			_project_files.open_coypu_run()
		Ribbon.CMD_FILE_RECENT:
			_project_files.open_recent_menu(_ribbon.anchor_of(Ribbon.CMD_FILE_RECENT))
		Ribbon.CMD_FILE_PACK:
			_references.open_pack()
		Ribbon.CMD_IMPORT_SOURCES:
			open_import_dialog()
		Ribbon.CMD_REFERENCES:
			_references.open()
		Ribbon.CMD_EXPORT_ENVELOPE:
			open_envelope_export()
		Ribbon.CMD_UNDO:
			Session.undo()
		Ribbon.CMD_REDO:
			Session.redo()
		Ribbon.CMD_STAGES:
			open_stages()
		Ribbon.CMD_SETTING_OUT:
			open_setting_out()
		Ribbon.CMD_IFC_EXPORT:
			open_ifc_export()
		Ribbon.CMD_GLTF_EXPORT:
			open_gltf_export()
		Ribbon.CMD_IFC_IMPORT_ALIGNMENTS:
			open_ifc_alignment_import()
		Ribbon.CMD_RUNS_COMPUTE:
			_run_compute.toggle()
		Ribbon.CMD_SETTINGS:
			open_settings()
		Ribbon.CMD_SOURCE_BOUNDARIES:
			var on := not _settings.terrain_source_boundaries()
			_settings.set_terrain_source_boundaries(on)
			_settings.save()
			set_source_boundaries(on)
		_:
			if Ribbon.CAMERA_COMMANDS.has(id) and _camera_manager != null:
				_camera_manager.set_mode(Ribbon.CAMERA_COMMANDS[id])


## Keeps the attribution button and the popover in step with the sources in view.
func _on_data_sources_changed() -> void:
	if _status_sources == null:
		return
	var entries := Session.data_sources()
	var warned := not Session.imagery_warnings().is_empty() or not Session.project_warnings().is_empty()
	var summary := attribution_summary(entries)
	if entries.is_empty() and warned:
		summary = tr("Imagery warnings") if not Session.imagery_warnings().is_empty() else tr("Project warnings")
	var shown := not entries.is_empty() or warned
	_status_sources.visible = shown
	_status_sources.text = summary
	_status_sources.tooltip_text = tr("%s (%s)") % [tr("Click to see where the terrain, imagery, buildings, vegetation and water come from."), DATA_SOURCES_SHORTCUT_TEXT]
	_fit_attribution_button()
	_refresh_data_popover()


## The attribution button opens the popover, or closes it when it is open. A flat button, so Tab reaches it and
## Enter presses it. A press just after the popover hid (its light-dismiss) does not reopen it.
func _on_sources_pressed() -> void:
	if _data_popover.visible:
		close_data_sources()
		return
	if Time.get_ticks_msec() - _popover_hidden_msec < REOPEN_GUARD_MSEC:
		return
	show_data_sources()


func _on_popover_hidden() -> void:
	_popover_hidden_msec = Time.get_ticks_msec()


func _build_data_popover() -> void:
	_data_popover = PopupPanel.new()
	_data_popover.name = "DataSources"
	_data_popover.popup_hide.connect(_on_popover_hidden)
	add_child(_data_popover)

	# A fixed width before the first layout: autowrapping labels in a zero-width column report a huge height, and the
	# popover would open far too tall.
	var column := VBoxContainer.new()
	column.add_theme_constant_override(&"separation", 10)
	column.custom_minimum_size = Vector2(DATA_POPOVER_SIZE.x - 2 * int(POPOVER_PADDING_PX), 0)
	_data_popover.add_child(column)
	_popover_column = column

	var title := Label.new()
	title.text = tr("Data sources")
	column.add_child(title)

	var hint := Label.new()
	hint.theme_type_variation = &"HintLabel"
	hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	hint.custom_minimum_size = Vector2(POPOVER_WRAP_PX, 0)
	hint.text = tr("Where the terrain, imagery, buildings, vegetation and water on screen come from.")
	column.add_child(hint)

	var scroll := ScrollContainer.new()
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.custom_minimum_size = Vector2(DATA_POPOVER_SIZE.x - 2 * POPOVER_PADDING_PX, POPOVER_LIST_MIN_PX)
	column.add_child(scroll)
	_popover_scroll = scroll
	_popover_entries = VBoxContainer.new()
	_popover_entries.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_popover_entries.add_theme_constant_override(&"separation", 8)
	_popover_entries.custom_minimum_size = Vector2(POPOVER_WRAP_PX, 0)
	scroll.add_child(_popover_entries)

	var actions := HBoxContainer.new()
	actions.alignment = BoxContainer.ALIGNMENT_END
	actions.add_theme_constant_override(&"separation", 8)
	column.add_child(actions)
	actions.add_child(_references.popover_button())
	_popover_close = Button.new()
	_popover_close.name = "Close"
	_popover_close.text = tr("Close")
	_popover_close.pressed.connect(close_data_sources)
	actions.add_child(_popover_close)


## A label that wraps at [constant POPOVER_WRAP_PX]: the width is fixed, so the popover's first layout is already right.
func _wrapped_label(text: String, variation: StringName) -> Label:
	var label := Label.new()
	if variation != &"":
		label.theme_type_variation = variation
	label.text = text
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.custom_minimum_size = Vector2(POPOVER_WRAP_PX, 0)
	return label


## The popover's order of `entries` (S4): by kind in POPOVER_KIND_ORDER, then by name case-insensitively, then by source id. A copy.
static func popover_order(entries: Array[Dictionary]) -> Array[Dictionary]:
	var ordered: Array[Dictionary] = entries.duplicate()
	ordered.sort_custom(_popover_before)
	return ordered


static func _popover_before(a: Dictionary, b: Dictionary) -> bool:
	var rank_a := _kind_rank(String(a.get("kind", "")))
	var rank_b := _kind_rank(String(b.get("kind", "")))
	if rank_a != rank_b:
		return rank_a < rank_b
	var name_a := String(a.get("name", "")).to_lower()
	var name_b := String(b.get("name", "")).to_lower()
	if name_a != name_b:
		return name_a < name_b
	return String(a.get("source_id", "")) < String(b.get("source_id", ""))


static func _kind_rank(kind: String) -> int:
	var index := POPOVER_KIND_ORDER.find(kind)
	return index if index >= 0 else POPOVER_KIND_ORDER.size()


## The text an entry shows in the popover (S3): its own attribution, or for an OpenStreetMap entry with none, the attribution
## the status bar names it by. Empty when the entry has neither.
static func popover_text(entry: Dictionary) -> String:
	var text := String(entry.get("attribution", "")).strip_edges()
	if text.is_empty() and String(entry.get("link", "")) == ContextField.OSM_COPYRIGHT_URL:
		return ContextField.osm_attribution()
	return text


## Rebuilds the popover's entries from `Session.data_sources()`: each source's heading and swatch, its full attribution,
## its licence line, then its notices; the imagery warnings of `Session.imagery_warnings()` come last.
func _refresh_data_popover() -> void:
	if _popover_entries == null:
		return
	for child in _popover_entries.get_children():
		_popover_entries.remove_child(child)
		# A swatch row's ColorRect and Label are its children: freed with it, or they outlive the frame as orphans.
		for inner in child.find_children("*", "", true, false):
			inner.queue_free()
		child.queue_free()
	var entries := Session.data_sources()
	if entries.is_empty() and Session.imagery_warnings().is_empty() and Session.project_warnings().is_empty():
		_popover_entries.add_child(_wrapped_label(tr("Nothing imported is shown, so there are no sources to list."), &"HintLabel"))
	for source: Dictionary in popover_order(entries):
		if _popover_entries.get_child_count() > 0:
			_popover_entries.add_child(HSeparator.new())
		_popover_entries.add_child(_heading_row(source))
		var text := popover_text(source)
		if text.is_empty():
			_popover_entries.add_child(_wrapped_label(tr("No attribution recorded for this file."), &"HintLabel"))
		else:
			_popover_entries.add_child(_wrapped_label(text, &""))
		var kept := _references.line_of(String(source.get("source_id", "")))
		if not kept.is_empty():
			_popover_entries.add_child(_wrapped_label(kept, &"HintLabel"))
		var licence := licence_line(source)
		if not licence.is_empty():
			_popover_entries.add_child(_wrapped_label(licence, &"HintLabel"))
		if String(source.get("link", "")) == ContextField.OSM_COPYRIGHT_URL:
			_popover_entries.add_child(_copyright_link())
		var notices: PackedStringArray = source.get("notices", PackedStringArray())
		for notice in notices:
			_popover_entries.add_child(_wrapped_label(notice, &"HintLabel"))
	_add_project_warnings()
	_add_imagery_warnings()


## The popover's heading for one entry, with the entry's swatch before it when it has an overlay index (a terrain source
## the listing names). The heading's text starts at the same edge whether or not it has a swatch on its own row.
func _heading_row(source: Dictionary) -> Control:
	var heading := _wrapped_label(source_heading(source), &"HintLabel")
	var index := int(source.get("overlay_index", -1))
	if index < 0:
		return heading
	heading.custom_minimum_size.x = POPOVER_WRAP_PX - SWATCH_PX - SWATCH_GAP_PX
	var swatch := ColorRect.new()
	swatch.color = TerrainMaterial.overlay_colour(index)
	swatch.custom_minimum_size = Vector2(SWATCH_PX, SWATCH_PX)
	swatch.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	swatch.mouse_filter = Control.MOUSE_FILTER_PASS
	swatch.tooltip_text = tr("Its colour in the source boundaries overlay")
	var row := HBoxContainer.new()
	row.add_theme_constant_override(&"separation", SWATCH_GAP_PX)
	row.add_child(swatch)
	row.add_child(heading)
	return row


## The licence line an entry shows: "Licensed under <licence>" for a recorded licence. Nothing for an empty licence, the
## placeholder, or a licence that one of the entry's notices already states (a provider's notice begins with its licence).
static func licence_line(source: Dictionary) -> String:
	var licence := String(source.get("licence", "")).strip_edges()
	if licence.is_empty() or licence == UNKNOWN_LICENCE:
		return ""
	var notices: PackedStringArray = source.get("notices", PackedStringArray())
	for notice in notices:
		if notice.contains(licence):
			return ""
	return TranslationServer.translate("Licensed under ") + licence


## The warnings of the last project open (T-145 B), under their own heading: a source the file did not open with its data
## is named here, with its reason.
func _add_project_warnings() -> void:
	var warnings := Session.project_warnings()
	if warnings.is_empty():
		return
	if _popover_entries.get_child_count() > 0:
		_popover_entries.add_child(HSeparator.new())
	_popover_entries.add_child(_wrapped_label(tr("Project warnings"), &"HintLabel"))
	for warning in warnings:
		_popover_entries.add_child(_wrapped_label(warning, &""))


## The imagery warnings of the last listing, under one heading after the entries (also when no entry is shown). Each
## warning is a plain sentence that names no source, so none of them is placed under a source.
func _add_imagery_warnings() -> void:
	var warnings := Session.imagery_warnings()
	if warnings.is_empty():
		return
	if _popover_entries.get_child_count() > 0:
		_popover_entries.add_child(HSeparator.new())
	_popover_entries.add_child(_wrapped_label(tr("Imagery warnings"), &"HintLabel"))
	for warning in warnings:
		_popover_entries.add_child(_wrapped_label(warning, &""))


func _on_camera_changed(mode: int) -> void:
	if _ribbon != null:
		_ribbon.set_camera_mode(mode)


## An export's summary in the status line. The ODbL note, once per session when the project holds an OpenStreetMap source,
## is given in its message dialog and never in the status line (T-154 C).
func _on_exported(_result: Dictionary, summary: String) -> void:
	show_message(summary)
	if await Session.odbl_note_due():
		_project_files.show_odbl_notice(Session.odbl_note())


## A kept Overpass address is stored in the user's settings file, which is never part of a project (T-154 C).
func _on_settings_overpass_endpoint_changed(endpoint: String) -> void:
	_settings.set_overpass_endpoint(endpoint)
	_settings.save()


## The panels' place. The theme stays as it is seen, also for a user who never chose one (T-362).
func _on_settings_preset_selected(id: StringName) -> void:
	if _settings.theme() == &"":
		_settings.set_theme(look())
		_theme_choice = _settings.theme()
	_settings.set_preset_id(id)
	_settings.save()
	apply_preset(id, _settings.panel_opacity())


## Does what is chosen in `rows`: those of the menu Appearance or of the settings (T-362, T-363).
func _bind_look_rows(rows: LookRows) -> void:
	rows.chosen.connect(_on_look_chosen.bind(rows))
	rows.opacity_changed.connect(_on_settings_opacity_changed)
	rows.opacity_slider().drag_ended.connect(func(_changed: bool) -> void: _settings.save())


## The rows that are open show what holds now.
func _refresh_look_rows() -> void:
	if _ribbon.look_menu().is_open():
		_show_look(_ribbon.look_menu().rows())
	if _settings_dialog != null and _settings_dialog.visible:
		_show_look(_settings_dialog.look_rows())


## A choice shows at once and is kept.
func _on_look_chosen(what: StringName, id: StringName, rows: LookRows) -> void:
	match what:
		LookRows.LANGUAGE:
			_on_settings_language_selected(String(id))
			_refresh_look_rows()
		LookRows.PANELS:
			# The ribbon moves to its other place with the menu, which takes the keyboard from the segment.
			var pressed := rows.segment(what, id)
			var by_keyboard := pressed.has_focus(true)
			_on_settings_preset_selected(id)
			if pressed.is_visible_in_tree() and not pressed.has_focus():
				pressed.grab_focus(not by_keyboard)
		_:
			if what == LookRows.THEME:
				_settings.set_theme(id)
			elif what == LookRows.ACCENT:
				_settings.set_accent(id)
			else:
				_settings.set_chart_colours(id)
			_settings.save()
			_apply_kept_style()


func _show_look(rows: LookRows) -> void:
	rows.show_values({
		LookRows.LANGUAGE: StringName(_settings.language()), LookRows.THEME: _theme_choice if _theme_choice != &"" else look(),
		LookRows.ACCENT: _accent, LookRows.CHARTS: _chart_colours, LookRows.PANELS: _preset.id,
	}, look(), _floating_opacity())


func _on_settings_opacity_changed(value: float) -> void:
	_settings.set_panel_opacity(value)
	set_panel_opacity(value)


## The interface's language (T-307): stored at once, and taken at the next start.
func _on_settings_language_selected(code: String) -> void:
	_settings.set_language(code)
	_settings.save()


## Anti-aliasing (T-144 A): stored at once, and the scene applies it at once.
func _on_settings_msaa_selected(samples: int) -> void:
	_settings.set_msaa(samples)
	_settings.save()
	render_changed.emit()


## The sun's answer, or a refusal, for the Sun row of the Settings dialog (T-234).
func show_sun_answer(answer: Dictionary) -> void:
	_settings_dialog.show_sun(answer)


func show_sun_refusal(message: String) -> void:
	_settings_dialog.show_sun_refusal(message)


func _on_settings_taa_toggled(on: bool) -> void:
	_settings.set_taa(on)
	_settings.save()
	render_changed.emit()


func _on_settings_visibility_changed() -> void:
	if not _settings_dialog.visible:
		_settings.save()


func _build_status_bar() -> void:
	_segments.add_theme_constant_override(&"separation", STATUS_GAP_PX)
	_status_backend = _status_label(false)
	_segments.add_child(_status_backend)
	# The header names the project; the Sandbox style has no header.
	_status_project = _status_label(false)
	_segments.add_child(_status_project)
	_status_crs = _status_label(false)
	_segments.add_child(_status_crs)
	_status_variant = _status_button("StatusVariant", tr("The variant you edit in. Click to manage the variants."))
	_status_variant.pressed.connect(open_variants)
	_status_train = _status_button("StatusTrain", tr("The train that runs. Click to choose another one."))
	_status_train.pressed.connect(func() -> void: _timeline_bar.toggle_options(_status_train))
	_segments.add_child(_references.notice())
	_status_message = _status_label(true)
	_status_message.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	_segments.add_child(_status_message)

	# The attribution of the sources in view, on the right; a click opens the Data sources popover (T-135 B). The
	# message takes the room the attribution leaves, and the attribution is only as wide as its text (see
	# _fit_attribution_button), so a status or export message is not cut to a fraction of the bar.
	_status_sources = Button.new()
	_status_sources.flat = true
	# No keyboard focus, as the ribbon's buttons: a focused button took Space and re-opened the popover (T-141 re-review).
	_status_sources.focus_mode = Control.FOCUS_NONE
	_status_sources.alignment = HORIZONTAL_ALIGNMENT_RIGHT
	_status_sources.clip_text = true
	_status_sources.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_status_sources.size_flags_horizontal = Control.SIZE_SHRINK_END
	_status_sources.custom_minimum_size = Vector2(0, 0)
	_status_sources.visible = false
	_status_sources.pressed.connect(_on_sources_pressed)
	_segments.add_child(_status_sources)
	_status_issues = _status_button("StatusIssues", tr("Open issues of the checks. Click to open their list."))
	_status_issues.pressed.connect(toggle_issue_list)
	_status_bar.resized.connect(_fit_attribution_button)


## A flat button of the status bar, hidden until it has a text. The keys have the same commands elsewhere, so it takes no focus.
func _status_button(button_name: String, tip: String) -> Button:
	var button := Button.new()
	button.name = button_name
	button.flat = true
	button.focus_mode = Control.FOCUS_NONE
	button.visible = false
	button.tooltip_text = tip
	_segments.add_child(button)
	return button


func _show_status_train(text: String) -> void:
	_status_train.visible = not text.is_empty()
	_status_train.text = tr("Train: %s") % text


func _show_status_issues() -> void:
	_status_issues.visible = not Session.project_id().is_empty() and (_checks.has_result() or _checks.is_running())
	if _checks.is_running():
		_status_issues.text = tr("Checking…")
		return
	var count := FindingsSection.ordered(_checks.issues(), "").size()
	_status_issues.text = tr_n("%s issue", "%s issues", count) % Fmt.count(count)
	if _checks.is_stale():
		_status_issues.text = tr("%s, out of date", "issues") % _status_issues.text


func _status_label(expand: bool) -> Label:
	var label := Label.new()
	label.theme_type_variation = &"StatusLabel"
	label.mouse_filter = Control.MOUSE_FILTER_PASS
	if expand:
		label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		label.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
		label.clip_text = true
	return label


## Gives `button` the metrics of the status `label`: its font, font size and colour from the label's theme tokens, no
## content margins and empty flat style boxes for the normal, hover, pressed and disabled states, so the button is no
## taller than the label and the status bar keeps its height when the button appears. The focus style is the theme's own,
## so keyboard focus shows; a focus style does not change the minimum size. On hover the text takes the accent the ribbon's
## active buttons use (the accent of the look), since the theme gives no separate hover colour to them.
static func _apply_status_label_metrics(button: Button, label: Label) -> void:
	button.add_theme_font_override(&"font", label.get_theme_font(&"font"))
	button.add_theme_font_size_override(&"font_size", label.get_theme_font_size(&"font_size"))
	var colour := label.get_theme_color(&"font_color")
	var accent := CoypuLook.of(label, &"accent")
	button.add_theme_color_override(&"font_color", colour)
	button.add_theme_color_override(&"font_pressed_color", colour)
	button.add_theme_color_override(&"font_focus_color", colour)
	button.add_theme_color_override(&"font_disabled_color", colour)
	button.add_theme_color_override(&"font_hover_color", accent)
	button.add_theme_color_override(&"font_hover_pressed_color", accent)
	for style_name: StringName in [&"normal", &"hover", &"pressed", &"hover_pressed", &"disabled"]:
		button.add_theme_stylebox_override(style_name, _flat_empty_style())


static func _flat_empty_style() -> StyleBoxEmpty:
	var style := StyleBoxEmpty.new()
	style.content_margin_left = 0.0
	style.content_margin_top = 0.0
	style.content_margin_right = 0.0
	style.content_margin_bottom = 0.0
	return style


## Sizes the attribution button to its text plus [constant ATTRIBUTION_PAD_PX], between [constant ATTRIBUTION_MIN_PX]
## and [constant ATTRIBUTION_MAX_SHARE] of the status bar's width. Called when the text changes and when the bar is
## resized.
func _fit_attribution_button() -> void:
	if _status_sources == null:
		return
	var font := _status_sources.get_theme_font(&"font")
	var font_px := _status_sources.get_theme_font_size(&"font_size")
	var text_px := font.get_string_size(_status_sources.text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_px).x
	var widest := maxf(ATTRIBUTION_MIN_PX, _status_bar.size.x * ATTRIBUTION_MAX_SHARE)
	_status_sources.custom_minimum_size.x = clampf(text_px + ATTRIBUTION_PAD_PX, ATTRIBUTION_MIN_PX, widest)


## What the user wants to know once everything runs: whether the work is saved (T-346).
static func work_word(project: Dictionary) -> String:
	if bool(project.get("dirty", false)):
		return TranslationServer.translate("Not saved", "status of the project")
	if String(project.get("project_id", "")).is_empty() or project.get("path") == null:
		return TranslationServer.translate("Ready", "status of the project")
	return TranslationServer.translate("Saved", "status of the project")


func _state_word(state: Backend.State) -> String:
	match state:
		Backend.State.SPAWNING:
			return tr("starting", "backend state")
		Backend.State.CONNECTING, Backend.State.HANDSHAKING:
			return tr("connecting", "backend state")
		Backend.State.RECONNECTING:
			return tr("reconnecting", "backend state")
		Backend.State.FAILED:
			return tr("failed", "backend state")
	return tr("disconnected", "backend state")


func _state_text(state: Backend.State) -> StringName:
	match state:
		Backend.State.READY:
			return ThemeText.SUCCESS
		Backend.State.FAILED, Backend.State.DISCONNECTED:
			return ThemeText.ERROR
	return ThemeText.WARNING


## The information the T-103 overlay showed, in one line of segments.
func _refresh_status() -> void:
	if _status_backend == null:
		return
	var state := Backend.state()
	var unsaved := state == Backend.State.READY and bool(Session.project_state().get("dirty", false))
	_status_backend.text = work_word(Session.project_state()) if state == Backend.State.READY else tr("Calculation service: %s") % _state_word(state)
	_status_backend.add_theme_color_override(&"font_color", ThemeText.colour(self, &"StatusLabel" if unsaved else _state_text(state)))
	_status_backend.tooltip_text = tr("Server %s, protocol %s") % [Backend.server_version(), Fmt.count(Backend.protocol_version())]

	var project_id := Session.project_id()
	var crs := Session.crs()
	_status_crs.text = crs if not crs.is_empty() else tr("No coordinate system")
	_status_crs.tooltip_text = tr("Coordinate system of the project")
	_status_crs.visible = not project_id.is_empty()
	var variant_name := Session.active_variant_name() if not project_id.is_empty() else ""
	_status_variant.text = tr("Variant: %s") % variant_name
	_status_variant.visible = not variant_name.is_empty()
	_ribbon.set_project_tip(_project_tip())
	DataText.show(_status_project, String(Session.project_state().get("name", "")))
	_status_project.tooltip_text = _project_tip()
	_show_status_project()


## The project's file and its tracks with their lengths: the tooltip of its name in the header.
func _show_status_project() -> void:
	_status_project.visible = _ribbon.is_compact() and not _status_project.text.is_empty()


func _project_tip() -> String:
	if Session.project_id().is_empty():
		return ""
	var path: Variant = Session.project_state().get("path")
	var lines := PackedStringArray([String(path) if path != null else tr("Not saved yet")])
	var alignments := Session.alignments()
	var total_m := 0.0
	var names := PackedStringArray()
	for alignment: Dictionary in alignments:
		total_m += float(alignment.get("length", 0.0))
		names.append(tr("%s [%s] %s m") % [alignment.get("name", "?"), alignment.get("mode", "?"), Fmt.number(float(alignment.get("length", 0.0)), 1)])
	if not alignments.is_empty():
		lines.append(tr("Alignments: %s, %s km") % [Fmt.count(alignments.size()), Fmt.number(total_m / 1000.0, 2)])
		lines.append_array(names)
	return "\n".join(lines)
