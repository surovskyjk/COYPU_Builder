class_name CorridorEditor
extends Node
## Sections and the corridor in the client (T-180): the Track and junctions tab's Sections group, Build corridor and Cross-section; the corridor's
## surfaces in the 3D view ([CorridorSurfaces]); the cross-section dock ([CrossSectionView]); the volumes row under the profile
## ([VolumesBand]); and the Inspector's section regions ([SectionRegionsPanel]) and section parameters ([SectionParameterForm]) under a
## design.
##
## "Build corridor" runs the `corridor.build` job: its progress goes to the status bar, and a second press cancels it. A build that answers
## replaces the corridor shown, fetching only the chunks it names (`changed_chunks`); a cancelled or failed one leaves the corridor shown as
## it was. Whether the corridor shown is stale is the backend's answer: after every `document.changed` the controller reads
## `corridor.volumes` again, whose `stale` flag compares the corridor's inputs with the document's (ADR 0013 §8), and whose bins feed the
## volumes row. A stale corridor is drawn subdued, with a badge on its Layers group; it is built again on demand, or at once when the
## "Auto rebuild" setting is on (off by default).
##
## Picking the corridor (T-260, contracts 4 and 5): a click on a shown surface in the 3D view ([method pick], joined to the view's clicks
## by the composition root) or on a link of the cross-section selects that place, `{design_id, station, link_code, region_id, offset,
## side}` ([method SelectionState.select_corridor]); the surface under the pointer is highlighted as a strip along the line, and the
## selected place as another. The Inspector then shows the place ([CorridorInspectorSection]), whose edits build the corridor again.
## The regions panel's target picker reads `section.targets`.
##
## The client computes no geometry here: the surfaces, the sections, the volumes and the staleness are the backend's.

## A build answered and its surfaces are shown: `fetched` is how many surface requests it sent.
signal corridor_built(design_id: String, fetched: int)
## The volumes of `design_id` were read again: `stale` is the backend's flag.
signal volumes_read(design_id: String, stale: bool)
signal _section_answered()

const PANEL_ID := &"cross_section"
const DOCK_SPLIT := 0.5
## The cross-section's card when the panels float (the Sandbox style).
const FLOATING_SIZE := Vector2(460.0, 360.0)
## The least height of the floating card, kept even when the bottom panel reaches higher: its header, its footer and a section a few
## metres high at the scale its width gives. At 1280 x 720 the Profile tab's edit height leaves it 132 px.
const FLOATING_MIN_HEIGHT_PX := 120.0
## A floating card shorter than this folds to its header (T-199 item 15), until its header's control opens it.
const FLOATING_COLLAPSE_BELOW_PX := 160.0
const BUILD_TIMEOUT_SEC := 900.0
const SPACING_M := 1.0
const BIN_M := 100.0
const NOT_FOUND := "E_NOT_FOUND"
const KEY_NO_SECTIONS := "corridor.no_sections"
## The methods that change nothing: every other one drops the sections read before it.
const READS: Array[String] = ["corridor.section", "corridor.volumes", "corridor.surface_mesh", "design.get", "section.list", "section.targets",
	"section.get_text"]

## Test seam: a Callable `() -> bool` that stands for the "Auto rebuild" setting. Nothing in the application sets it.
var auto_rebuild_override := Callable()

var _main: Node
var _world: SubViewport
var _shell: UiShell
var _request := Callable()
var _surfaces := CorridorSurfaces.new()
var _view := CrossSectionView.new()
var _band := VolumesBand.new()
var _dialog := SectionTextDialog.new()
var _dock: DockPanel
var _panel_shown := false
## The user's fold of the floating card: -1 follows the height, 1 folds it, 0 opens it (T-199 item 15).
var _user_fold := -1
var _job := ""
var _building := ""
var _stopping := false
var _region_offer := AddRegionOffer.new()
var _refusal := ""  # the last refused build's sentence, taken off the status bar once the document changes
var _builds: Dictionary = {}  # design id -> the last `corridor.build` result shown
var _volumes: Dictionary = {}
var _stale := false
var _reading := false
var _read_again := false
var _cursor: Dictionary = {}  # design id -> the shared cursor's last station on it
var _selected_region: Dictionary = {}  # design id -> region index
var _inspector: VBoxContainer
var _regions_panel: SectionRegionsPanel
var _form: SectionParameterForm
var _inspector_design := ""
var _volume_reads := 0
var _corridor_section: CorridorInspectorSection
var _regions_of: Dictionary = {}  # design id -> its regions, as `design.get` gave them after its last build
var _panel_states: Dictionary = {}  # T-321: design id -> what is open in its regions' parameters, kept across the Inspector's rebuilds
var _form_state: Dictionary = {"folded": true}  # T-321: what is open and searched in the section's own parameters
var _inspector_locale := ""
## T-321: "design|station" -> {"reply": IpcEnvelope}, null while it is read: the cross-section and the regions panel follow one cursor, so a
## station is asked for once.
var _section_replies: Dictionary = {}
var _structure_selector := Callable()  # T-262: `(id: String) -> void`, what a click on a structure in the cross-section calls


func _init() -> void:
	name = "CorridorEditor"


func setup(main: Node, world: SubViewport, shell: UiShell) -> void:
	_main = main
	_world = world
	_shell = shell
	_request = Callable()
	# The earthworks are placed through Origin (T-233), so they sit under the world node when one is bound.
	if Origin.world_node() != null:
		Origin.world_node().add_child(_surfaces)
	elif _world != null:
		_world.add_child(_surfaces)
	else:
		add_child(_surfaces)
	_dock = DockPanel.create(PANEL_ID, tr("Cross-section"), "")
	_dock.placeholder_label().visible = false
	_dock.body().add_child(_view)
	_dock.visible = false
	add_child(_dock)
	add_child(_band)
	_dialog.saved.connect(func(_old: String, _new: String) -> void: _reload_inspector())
	(_shell as Node if _shell != null else self as Node).add_child(_dialog)
	(_shell as Node if _shell != null else self as Node).add_child(_region_offer)
	_region_offer.setup(Callable(self, "_send"))
	_region_offer.added.connect(func(id: String) -> void:
		_reload_inspector()  # the design's first region (T-323): the Inspector may still say that there is none
		await build(id))
	_view.build_requested.connect(func() -> void: build(_view.design_id()))
	_view.station_stepped.connect(_on_station_stepped)
	_view.link_clicked.connect(_on_link_clicked)
	_view.structure_clicked.connect(_on_structure_clicked)
	_surfaces.hover_enabled = true
	_view.auto_rebuild_box().toggled.connect(_on_auto_toggled)
	if _shell != null:
		_band.setup(_shell.profile_panel().strip(), Callable(_shell.profile_panel(), "design_id"))
		_shell.inspector_panel().rebuilt.connect(_on_inspector_rebuilt)
		_shell.side_cards().add(PANEL_ID, _dock, SideCards.Column.RIGHT, {"order": 1, "keep": DOCK_SPLIT, "size": FLOATING_SIZE,
			"min_size": Vector2(SideCards.DEFAULT_MIN.x, FLOATING_MIN_HEIGHT_PX), "placed": Callable(self, "_on_card_placed")})
		if _shell.settings() != null:
			_view.auto_rebuild_box().set_pressed_no_signal(_shell.settings().corridor_auto_rebuild())
	_set_request_on_parts()
	Backend.document_changed.connect(_on_document_changed)
	Backend.job_progress.connect(_on_job_progress)
	EventBus.project_changed.connect(_on_project_changed)
	EventBus.selection_changed.connect(_on_selection_changed)
	EventBus.station_hovered.connect(_on_station_hovered)
	_refresh_ribbon()


## Test seam: the Callable `(method, params) -> IpcEnvelope` every request goes through. Empty restores `Backend.request`.
func set_request_override(override: Callable) -> void:
	_request = override
	_set_request_on_parts()


func _set_request_on_parts() -> void:
	var send := Callable(self, "_send")
	_surfaces.set_request(send)
	_view.set_request(send)
	_dialog.set_request(send)


func surfaces() -> CorridorSurfaces:
	return _surfaces


func view() -> CrossSectionView:
	return _view


func dock() -> DockPanel:
	return _dock


func band() -> VolumesBand:
	return _band


## The question a build without a section asks (T-299).
func region_offer() -> AddRegionOffer:
	return _region_offer


func text_dialog() -> SectionTextDialog:
	return _dialog


func regions_panel() -> SectionRegionsPanel:
	return _regions_panel if _regions_panel != null and is_instance_valid(_regions_panel) else null


func parameter_form() -> SectionParameterForm:
	return _form if _form != null and is_instance_valid(_form) else null


## The Inspector's section of the selected place on a corridor, or null (T-260).
func corridor_section() -> CorridorInspectorSection:
	return _corridor_section if _corridor_section != null and is_instance_valid(_corridor_section) else null


func is_building() -> bool:
	return not _job.is_empty()


func job_id() -> String:
	return _job


func is_stale() -> bool:
	return _stale


func volumes() -> Dictionary:
	return _volumes


func volume_reads() -> int:
	return _volume_reads


## The last build shown for `design_id`, or an empty dictionary.
func build_of(design_id: String) -> Dictionary:
	return _builds.get(design_id, {})


func on_command(id: StringName) -> void:
	if id == Ribbon.CMD_BUILD_CORRIDOR:
		if is_building():
			await cancel()
		else:
			await build()
	elif id == Ribbon.CMD_CROSS_SECTION:
		set_panel_shown(not _panel_shown)


## The design the corridor commands act on: the selected design, or the design of the selected imported alignment, else the project's only
## design.
static func target_design() -> String:
	var designs: Array[String] = []
	if Session.selection().kind() == SelectionState.KIND_CORRIDOR:
		return String(Session.selection().detail().get("design_id", ""))
	var selected := Session.selection().id() if Session.selection().kind() == SelectionState.KIND_ALIGNMENT else ""
	for entry: Dictionary in Session.alignments():
		if not bool(entry.get("design", false)):
			continue
		var id := String(entry.get("alignment_id", ""))
		designs.append(id)
		var source: Variant = entry.get("source_alignment_id")
		if not selected.is_empty() and (id == selected or source is String and source == selected):
			return id
	return designs[0] if designs.size() == 1 else ""


## The first and the last station of `alignment_id`, from the project's alignments.
static func station_range(alignment_id: String) -> Vector2:
	var ends := station_ends(alignment_id)
	return Vector2(ends[0], ends[1])


## [method station_range] in 64 bits, for a station that goes to the backend: a `Vector2` rounds the design's end by up to 16 mm, and
## the backend refuses a region that reaches past it (F464).
static func station_ends(alignment_id: String) -> PackedFloat64Array:
	for entry: Dictionary in Session.alignments():
		if String(entry.get("alignment_id", "")) == alignment_id:
			return PackedFloat64Array([float(entry.get("station_start", 0.0)), float(entry.get("station_end", 0.0))])
	return PackedFloat64Array([0.0, 0.0])


## Shows or hides the cross-section dock.
func set_panel_shown(shown: bool) -> void:
	_panel_shown = shown
	_place_panel()
	_refresh_ribbon()
	if shown:
		await _show_target()


func is_panel_shown() -> bool:
	return _panel_shown


## Coroutine. Builds the corridor of `design_id` (the target design when empty) as a job. Returns the reply, or null when nothing was sent.
func build(design_id: String = "") -> IpcEnvelope:
	var design := design_id if not design_id.is_empty() else target_design()
	if design.is_empty():
		EventBus.status_message.emit(tr("Select a design to build its corridor."))
		return null
	if is_building():
		return null
	var job := Backend.new_job_id()
	_job = job
	_building = design
	_stopping = false
	_show_busy(true)
	EventBus.status_message.emit(tr("Building the corridor…"))
	var envelope: IpcEnvelope = await _send("corridor.build", {"design_id": design, "spacing_m": SPACING_M, "job_id": job}, BUILD_TIMEOUT_SEC)
	if not is_instance_valid(self):
		return envelope
	_job = ""
	_building = ""
	_stopping = false
	_show_busy(false)
	if Backend.is_cancelled(envelope):
		EventBus.status_message.emit(tr("The build was stopped; the corridor shown is as it was."))
		return envelope
	if envelope == null or envelope.type != "res":
		var message := Messages.of_error(envelope.error) if envelope != null else ""
		if envelope != null and String(envelope.error.get("key", "")) == KEY_NO_SECTIONS:
			_refusal = message
			EventBus.status_message.emit(message)
			_region_offer.offer(design, message)
			return envelope
		_refusal = tr("Build corridor failed: %s") % message
		EventBus.status_message.emit(_refusal)
		return envelope
	var result: Dictionary = envelope.result
	if not await _surfaces.show_build(design, result):
		EventBus.status_message.emit(tr("The corridor's surfaces could not be read; the corridor shown is as it was."))
		return envelope
	_builds[design] = result
	await _read_regions(design)
	corridor_built.emit(design, _surfaces.last_fetched().size())
	EventBus.corridor_built.emit(design)
	await read_volumes(design)
	if _view.design_id() == design:
		_view.show_design(design, true, float(result.get("spacing_m", SPACING_M)))
		await _view.refresh()
	var line := built_text(int(result.get("section_count", 0)), int(result.get("recomputed", 0)), _surfaces.last_fetched().size())
	var notes := Messages.ref_lines(result.get("notes", []))
	EventBus.status_message.emit(line if notes.is_empty() else line + " " + notes.replace("\n", " "))
	return envelope


## The status bar's line for a finished build: its sections, how many of them were computed, and the surface chunks read.
static func built_text(sections: int, computed: int, chunks: int) -> String:
	return TranslationServer.translate("Corridor built: %s, %s computed, %s.") % [
		TranslationServer.translate_plural("%s section", "%s sections", sections) % Fmt.count(sections), Fmt.count(computed),
		TranslationServer.translate_plural("%s surface chunk read", "%s surface chunks read", chunks) % Fmt.count(chunks)]


## Coroutine. Stops the build in flight (`job.cancel`): the backend keeps nothing of it, so the corridor shown stays as it was.
func cancel() -> void:
	if _job.is_empty() or _stopping:
		return
	_stopping = true
	EventBus.status_message.emit(tr("Stopping the build…"))
	await _send("job.cancel", {"job_id": _job}, Backend.JOB_CANCEL_TIMEOUT_SEC)


## Coroutine. Reads `corridor.volumes` of `design_id` (the corridor shown when empty): the volumes row, and whether the corridor is stale.
## Reads that overlap are coalesced into one more read.
func read_volumes(design_id: String = "") -> void:
	if _reading:
		_read_again = true
		return
	_reading = true
	while true:
		_read_again = false
		await _read_volumes_once(design_id if not design_id.is_empty() else _surfaces.design_id())
		if not _read_again or not is_instance_valid(self):
			break
	_reading = false


func _read_volumes_once(design: String) -> void:
	if design.is_empty():
		return
	var envelope: IpcEnvelope = await _send("corridor.volumes", {"design_id": design, "bin_m": BIN_M})
	if not is_instance_valid(self) or envelope == null:
		return
	_volume_reads += 1
	if envelope.type != "res":
		if String(envelope.error.get("code", "")) == NOT_FOUND:
			_volumes = {}
			_band.set_volumes({})
			_set_stale(false)
		return
	_volumes = envelope.result
	_band.set_volumes(_volumes)
	var stale := bool(_volumes.get("stale", false)) and design == _surfaces.design_id()
	_set_stale(stale)
	volumes_read.emit(design, stale)
	if stale and stale_reason().is_empty() and auto_rebuild() and not is_building():
		build(design)


## Why the corridor has no volumes and a new build does not help: a terrain of the project is not available (T-302). Empty otherwise.
func stale_reason() -> String:
	var reason: Variant = _volumes.get("stale_reason")
	return Messages.ref_text(reason as Dictionary) if reason is Dictionary else ""


func auto_rebuild() -> bool:
	if auto_rebuild_override.is_valid():
		return bool(auto_rebuild_override.call())
	return _shell != null and _shell.settings() != null and _shell.settings().corridor_auto_rebuild()


func _set_stale(on: bool) -> void:
	_stale = on
	_surfaces.set_stale(on)
	_band.set_stale(on)
	if _shell != null:
		var badge := ""
		if on:
			badge = tr("The corridor is stale: the design, its sections or the ground changed since it was built. Build it again.")
			if not stale_reason().is_empty():
				badge = tr("The corridor has no volumes: %s") % stale_reason()
		_shell.layers_panel().set_corridor_stale(badge)


func _send(method: String, params: Dictionary, timeout_sec: float = Backend.REQUEST_TIMEOUT_SEC) -> IpcEnvelope:
	if method == "corridor.section":
		return await _shared_section(params, timeout_sec)
	if READS.has(method):
		return await _ask(method, params, timeout_sec)
	_drop_sections()
	var envelope: IpcEnvelope = await _ask(method, params, timeout_sec)
	_drop_sections()
	return envelope


## Forgets the sections read: what changed may have changed them. A read under way is answered, and not kept.
func _drop_sections() -> void:
	_section_replies = {}


## Coroutine. One `corridor.section` per station: a second one for the same station waits for the first one's answer.
func _shared_section(params: Dictionary, timeout_sec: float) -> IpcEnvelope:
	var kept := _section_replies
	var key := "%s|%s" % [params.get("design_id", ""), String.num(float(params.get("station", 0.0)), 9)]
	if not kept.has(key):
		if kept.size() >= SectionRegionsPanel.KEPT_STATIONS:
			_section_replies = {}
			kept = _section_replies
		var held := {"reply": null}
		kept[key] = held
		held["reply"] = await _ask("corridor.section", params, timeout_sec)
		if held["reply"] == null or (held["reply"] as IpcEnvelope).type != "res":
			kept.erase(key)
		_section_answered.emit()
		return held["reply"]
	var shared: Dictionary = kept[key]
	while shared["reply"] == null:
		await _section_answered
		if not kept.has(key):
			break
	return shared["reply"]


func _ask(method: String, params: Dictionary, timeout_sec: float) -> IpcEnvelope:
	if _request.is_valid():
		return await _request.call(method, params)
	return await Backend.request(method, params, timeout_sec)


func _show_busy(busy: bool) -> void:
	if _shell == null or _shell.ribbon() == null:
		return
	if busy:
		_shell.ribbon().relabel(Ribbon.CMD_BUILD_CORRIDOR, tr("Stop building"), tr("Stop the build in progress. The corridor shown stays as it was."))
	else:
		_shell.ribbon().relabel(Ribbon.CMD_BUILD_CORRIDOR, tr("Build corridor"),
			tr("Build the corridor of the selected design from its sections: its surfaces in 3D and its volumes. Press again to cancel."))


func _on_job_progress(job: String, progress: Dictionary) -> void:
	if job.is_empty() or job != _job or _stopping:
		return
	EventBus.status_message.emit(progress_text(progress))


## The status bar's line for one `job.progress` of a build.
static func progress_text(progress: Dictionary) -> String:
	var done: Variant = progress.get("done")
	var total: Variant = progress.get("total")
	if done != null and total != null and int(total) > 0:
		return TranslationServer.translate_plural("Building the corridor: %s of %s section…", "Building the corridor: %s of %s sections…", int(total)) % [
			Fmt.count(int(done)), Fmt.count(int(total))]
	return TranslationServer.translate("Building the corridor…")


func _on_document_changed(change: Dictionary) -> void:
	_drop_sections()
	_read_regions_again(int(change.get("revision", 0)))
	# T-299: a refusal does not outlive the edit that may have removed its cause.
	if not _refusal.is_empty() and _shell != null and _shell.status_message_text() == _refusal:
		EventBus.status_message.emit("")
	_refusal = ""
	if not _surfaces.design_id().is_empty():
		await read_volumes(_surfaces.design_id())
	if _panel_shown and _view.is_built():
		await _view.refresh()


## Coroutine. The regions of the Inspector's panel after a change of the document at `revision`, whoever made it: an undo, another
## connection, a section's edit. The panel holds back its edits until they are read; its own edit's reply gave them already.
func _read_regions_again(revision: int) -> void:
	var panel := regions_panel()
	var design := _inspector_design
	if panel == null or design.is_empty() or panel.regions().is_empty() and panel.revision() == 0 or revision != 0 and revision == panel.revision():
		return
	panel.mark_stale()
	var got: IpcEnvelope = await _send("design.get", {"design_id": design})
	if not is_instance_valid(panel) or panel != _regions_panel:
		return
	if got == null or got.type != "res" or design != _inspector_design:
		panel.refresh_failed()
		return
	var regions: Array = got.result.get("section_regions", [])
	if panel.knows(regions):
		panel.refresh(got.result)
	else:
		await _load_inspector(design)
		if is_instance_valid(panel):
			panel.refresh_failed()
	if not is_instance_valid(panel) or panel != _regions_panel:
		return
	_regions_of[design] = panel.regions().duplicate(true)
	_show_regions_in_view(design, panel.regions())
	var chosen := panel.selected()
	if chosen >= 0 and parameter_form() != null and _form.section_ref() != String((panel.regions()[chosen] as Dictionary).get("section_ref", "")):
		await _on_region_selected(chosen)


## The cross-section names the parameters that change at its station, from the regions of its design (T-321).
func _show_regions_in_view(design: String, regions: Array) -> void:
	if design == _view.design_id():
		_view.set_regions(regions)


func _on_project_changed() -> void:
	_surfaces.clear()
	_builds.clear()
	_volumes = {}
	_band.set_volumes({})
	_cursor.clear()
	_selected_region.clear()
	_regions_of.clear()
	_panel_states.clear()
	_set_stale(false)
	_view.show_design("", false)


func _on_selection_changed() -> void:
	var detail := Session.selection().detail() if Session.selection().kind() == SelectionState.KIND_CORRIDOR else {}
	_surfaces.set_selected(detail)
	_view.set_selection(detail)
	if _panel_shown:
		await _show_target()
		if not detail.is_empty() and absf(float(detail.get("station", NAN)) - _view.station()) > CrossSectionView.SAME_STATION_M:
			await _view.request_station(float(detail["station"]))


## Coroutine. Points the cross-section view at the target design: built when this session built it, or when `corridor.volumes` finds a
## corridor for it.
func _show_target() -> void:
	var design := target_design()
	var built := _builds.has(design)
	if not design.is_empty() and not built:
		var probe: IpcEnvelope = await _send("corridor.volumes", {"design_id": design, "bin_m": BIN_M})
		built = probe != null and probe.type == "res"
	var spacing := float((_builds.get(design, {}) as Dictionary).get("spacing_m", SPACING_M))
	_view.show_design(design, built, spacing)
	if built:
		await _read_view_regions(design)
	if built and is_nan(_view.station()):
		var at := float(_cursor.get(design, NAN))
		if is_nan(at):
			at = station_ends(design)[0]
		await _view.request_station(at)


func _on_station_hovered(alignment_id: String, station: float, source: StringName) -> void:
	if source == CrossSectionView.CURSOR_SOURCE or is_nan(station):
		return
	_cursor[alignment_id] = station
	if _regions_panel != null and is_instance_valid(_regions_panel) and alignment_id == _inspector_design:
		_regions_panel.set_cursor(station)
	if _panel_shown and alignment_id == _view.design_id():
		await _view.request_station(station)


func _on_station_stepped(station: float) -> void:
	var design := _view.design_id()
	_cursor[design] = station
	if _regions_panel != null and is_instance_valid(_regions_panel) and design == _inspector_design:
		_regions_panel.set_cursor(station)
	EventBus.station_hovered.emit(design, station, CrossSectionView.CURSOR_SOURCE)


func _on_auto_toggled(on: bool) -> void:
	if _shell == null or _shell.settings() == null:
		return
	_shell.settings().set_corridor_auto_rebuild(on)
	_shell.settings().save()
	if on and _stale and stale_reason().is_empty() and not is_building():
		await build(_surfaces.design_id())


func _on_inspector_rebuilt(kind: StringName, id: String) -> void:
	# T-321: the rows of the same design are kept over the rebuild, with their focus and an open dialog; they are read again.
	if kind == &"alignment" and id == _inspector_design and _inspector != null and is_instance_valid(_inspector) \
			and _inspector.is_inside_tree() and _inspector_locale == TranslationServer.get_locale():
		_inspector.get_parent().move_child(_inspector, -1)
		await _load_inspector(id)
		return
	if _inspector != null and is_instance_valid(_inspector):
		_inspector.queue_free()
	_inspector = null
	_regions_panel = null
	_form = null
	_inspector_design = ""
	_corridor_section = null
	if kind == SelectionState.KIND_CORRIDOR and _shell != null and _shell.inspector_panel().content() != null:
		_corridor_section = CorridorInspectorSection.new()
		_corridor_section.set_request(Callable(self, "_send"))
		_corridor_section.edited.connect(func(design: String) -> void: build(design))
		_shell.inspector_panel().content().add_child(_corridor_section)
		await _corridor_section.show_place(Session.selection().detail())
		return
	if kind != &"alignment" or _shell == null:
		return
	var design := ""
	for entry: Dictionary in Session.alignments():
		if bool(entry.get("design", false)) and String(entry.get("alignment_id", "")) == id:
			design = id
	if design.is_empty():
		return
	var content := _shell.inspector_panel().content()
	if content == null:
		return
	_inspector = VBoxContainer.new()
	_inspector.name = "SectionsInspectorSection"
	_inspector.set_meta(InspectorPanel.KEEP_META, true)
	_inspector_locale = TranslationServer.get_locale()
	_inspector.add_theme_constant_override(&"separation", 8)
	_regions_panel = SectionRegionsPanel.new()
	_regions_panel.set_request(Callable(self, "_send"))
	_regions_panel.region_selected.connect(_on_region_selected)
	_regions_panel.station_picked.connect(func(station: float) -> void:
		_regions_panel.set_cursor(station)
		EventBus.station_hovered.emit(_inspector_design, station, SectionRegionsPanel.CURSOR_SOURCE))
	_regions_panel.assigned.connect(func(_reply: IpcEnvelope) -> void: _show_regions_in_view(_inspector_design, _regions_panel.regions()))
	_inspector.add_child(_regions_panel)
	_form = SectionParameterForm.new()
	_form.set_request(Callable(self, "_send"))
	_form.set_dialog(_dialog)
	_form.set_state(_form_state)
	_inspector.add_child(_form)
	content.add_child(_inspector)
	_inspector_design = design
	await _load_inspector(design)


func _reload_inspector() -> void:
	if not _inspector_design.is_empty():
		await _load_inspector(_inspector_design)


## Coroutine. Fills the Inspector's sections of `design`: its regions (`design.get`), the sections (`section.list`), its derived tracks
## (each design's `design.get` that names it as its reference) and the chosen region's section.
func _load_inspector(design: String) -> void:
	var got: IpcEnvelope = await _send("design.get", {"design_id": design})
	var listed: IpcEnvelope = await _send("section.list", {})
	var targets: IpcEnvelope = await _send("section.targets", {"design_id": design})
	if _regions_panel == null or not is_instance_valid(_regions_panel) or design != _inspector_design:
		return
	_regions_panel.set_targets(targets.result if targets != null and targets.type == "res" else {})
	var regions: Array = got.result.get("section_regions", []) if got != null and got.type == "res" else []
	var mode := ""
	for entry: Dictionary in Session.alignments():
		if String(entry.get("alignment_id", "")) == design:
			mode = String(entry.get("mode", ""))
	var sections: Array = []
	if listed != null and listed.type == "res":
		for row: Dictionary in listed.result.get("sections", []):
			if row.get("section_ref") != null and (mode.is_empty() or String(row.get("mode", "")) == mode):
				sections.append(row)
	var derived: Array = []
	for entry: Dictionary in Session.alignments():
		var other := String(entry.get("alignment_id", ""))
		if not bool(entry.get("design", false)) or other == design:
			continue
		var record: IpcEnvelope = await _send("design.get", {"design_id": other})
		if record == null or record.type != "res":
			continue
		var link: Variant = record.result.get("derived")
		if link is Dictionary and String((link as Dictionary).get("reference_id", "")) == design:
			derived.append({"id": other, "name": String(entry.get("name", other.left(8)))})
	if _regions_panel == null or not is_instance_valid(_regions_panel) or design != _inspector_design:
		return
	_regions_panel.set_ends(station_ends(design))
	if not _panel_states.has(design):
		_panel_states[design] = {}
	_regions_panel.set_state(_panel_states[design])
	_regions_panel.set_curves(SectionRegionsPanel.curves_of(got.result) if got != null and got.type == "res" else [])
	_show_regions_in_view(design, regions)
	if got != null and got.type == "res" and int(got.result.get("revision", 0)) < _regions_panel.revision():
		return  # an edit went through while this was read: its document.changed reads the regions again
	_regions_panel.show_regions(design, regions, sections, derived, station_range(design), float(_cursor.get(design, NAN)),
		int(got.result.get("revision", 0)) if got != null and got.type == "res" else 0)
	var index := clampi(int(_selected_region.get(design, 0)), 0, maxi(regions.size() - 1, 0))
	if regions.size() > 0:
		_regions_panel.select(index)
	elif _form != null and is_instance_valid(_form):
		await _form.show_section("", design)


func _on_region_selected(index: int) -> void:
	if _regions_panel == null or _form == null or not is_instance_valid(_form):
		return
	_selected_region[_inspector_design] = index
	var regions := _regions_panel.regions()
	if index >= 0 and index < regions.size():
		var section_ref := String((regions[index] as Dictionary).get("section_ref", ""))
		EventBus.corridor_region_selected.emit(_inspector_design, float((regions[index] as Dictionary).get("station_from", NAN)),
			float((regions[index] as Dictionary).get("station_to", NAN)))
		_form.set_sources(_regions_panel.sources_of(section_ref))  # T-268: the section's sources, as section.list gives them
		await _form.show_section(section_ref, _inspector_design)


## The header's control: a folded card opens, and an open one folds, whatever its height.
func _on_card_fold() -> void:
	_user_fold = 0 if _dock.is_collapsed() else 1
	_place_panel()


## The shell's placer puts the panel beside the Inspector (T-214 B, contract 10): docked, under it in the Inspector's column; floating, in
## the column of cards left of the Inspector's card, ending above the bottom panel (which grows when the Profile tab is open): a floating
## card is see-through, so one laid over another panel would mix the two panels' text. The shell places the cards on every layout, so the
## card follows both.
func _place_panel() -> void:
	if _shell == null:
		_dock.visible = _panel_shown
		return
	if not _dock.collapse_pressed.is_connected(_on_card_fold):
		_dock.collapse_pressed.connect(_on_card_fold)
	_shell.side_cards().set_shown(PANEL_ID, _panel_shown)


## After the placer: a floating card too short for its section folds to its header (T-199 item 15), unless the header's control said
## otherwise; docked, the card is never folded.
func _on_card_placed(rect: Rect2, floating: bool, shown: bool) -> void:
	_dock.set_collapsible(floating and shown)
	if not floating:
		_user_fold = -1
		_dock.set_collapsed(false)
		return
	if not shown:
		return
	var folded := _user_fold == 1 or (_user_fold == -1 and rect.size.y < FLOATING_COLLAPSE_BELOW_PX)
	_dock.set_collapsed(folded)
	if folded:
		_dock.size = Vector2(rect.size.x, _dock.header_height())


func _refresh_ribbon() -> void:
	if _shell == null or _shell.ribbon() == null:
		return
	_shell.ribbon().set_checked(Ribbon.CMD_CROSS_SECTION, _panel_shown)


# --- picking (T-260) -------------------------------------------------------------------------------------------------

## The pick of a click in the 3D view (T-260): the ray from `from` along `direction` (global space) on the corridor's shown surfaces, as
## [method ContextPicker.add_source] takes it: `{t, select}`, or `{}`.
func pick(from: Vector3, direction: Vector3) -> Dictionary:
	var hit := _surfaces.pick_ray(from, direction)
	if hit.is_empty():
		return {}
	var place := place_of(hit)
	return {"t": float(hit["t"]), "select": func() -> void: Session.selection().select_corridor(place)}


## The selection of a surface hit ([method CorridorSurfaces.pick_ray]): its design, station, link code, side and offset, and the region
## of its station among the design's regions as its last build read them.
func place_of(hit: Dictionary) -> Dictionary:
	var design := String(hit.get("design_id", ""))
	var station := float(hit.get("station", 0.0))
	return {"design_id": design, "station": station, "link_code": String(hit.get("code", "")), "region_id": region_at(design, station),
		"offset": float(hit.get("offset", 0.0)), "side": int(hit.get("side", 0))}


## The index of the region of `design` whose range holds `station`, from the regions its last build read (the last region holds its
## end station); -1 when none does.
func region_at(design: String, station: float) -> int:
	var regions: Array = _regions_of.get(design, [])
	for i in regions.size():
		var region: Dictionary = regions[i]
		var last := i == regions.size() - 1
		if station >= float(region.get("station_from", 0.0)) and (station < float(region.get("station_to", 0.0)) or last and
				station <= float(region.get("station_to", 0.0))):
			return i
	return -1


func _read_regions(design: String) -> void:
	var got: IpcEnvelope = await _send("design.get", {"design_id": design})
	if got != null and got.type == "res":
		_regions_of[design] = (got.result.get("section_regions", []) as Array).duplicate(true)
		_show_regions_in_view(design, _regions_of[design])


## Coroutine. The regions of the design the cross-section shows, when this session has not built its corridor.
func _read_view_regions(design: String) -> void:
	if not _regions_of.has(design):
		await _read_regions(design)


## Sets what a click on a structure in the cross-section calls (T-262): `(id: String) -> void`, the Structures addon's selection of a
## structure, so the click selects it as the 3D pick does. The composition root sets it.
func set_structure_selector(select: Callable) -> void:
	_structure_selector = select


func _on_structure_clicked(id: String) -> void:
	if _structure_selector.is_valid():
		_structure_selector.call(id)


func _on_link_clicked(index: int) -> void:
	var place := _view.link_place(index)
	if not place.is_empty():
		Session.selection().select_corridor(place)
