class_name OutputMode
extends PanelContainer
## The Output mode (T-235 Part A, contract 4; ADR 0025 §5): a panel over the 3D view that lists the outputs, a still and a 360°
## panorama, each with its settings and a Render button; the queue that makes them one at a time, with its progress and Cancel; and the
## results folder, chosen once and kept in [UserSettings]. Part B adds video, T-236 B the offline outputs.
##
## A Render adds an item to the [OutputQueue] with the file name `<project>_<variant>_<kind>_<yyyymmdd-hhmmss>.png` in the results
## folder; without a folder it asks for one first. The still is made by [RealtimeStill] and the panorama by [Panorama360], which wait for
## the view to settle. The panel lives in the 3D view, which has no theme of the app's, so it draws its own dark card.
##
## Part B: a Video tab with the camera paths ([CameraPathEditor]) and the video's settings. A video is a PNG sequence written by
## [VideoWriter] into the folder `<project>_<variant>_video_<path>` in the results folder, so a second Render of the same path resumes
## it. The panel keeps clear of the Measure panel and the panels over the view ([method set_blocked_source], contract 9).
##
## T-236 B: an Offline tab ([OfflineSection]) renders through Blender, the user's own program. Its one job runs beside the real-time queue:
## the job's progress row sits under the queue's, so both show whichever tab is open, each with its own Cancel. "Encode to MP4" offers the
## last finished frame sequence, a video of the Video tab or an offline camera path, from the Video tab and from the Offline tab.

## An output ended: the queue's result (`{ok: true, path, ...}` or a refusal).
signal rendered(kind: String, result: Dictionary)

const KIND_STILL := "still"
const KIND_PANORAMA := "panorama"
const KIND_VIDEO := "video"
const TAB_PICTURES := 0
const TAB_VIDEO := 1
const TAB_OFFLINE := 2
## The pending folder request of an offline output carries this before its kind.
const OFFLINE_PENDING := "offline:"
const STILL_SIZES: Array[Vector2i] = [Vector2i(1920, 1080), Vector2i(3840, 2160), Vector2i(7680, 4320)]
const PANORAMA_WIDTHS: Array[int] = [4096, 8192]
const SNAPSHOT_SIZE := Vector2i(1920, 1080)
const WIDTH_PX := 300.0
const MARGIN_PX := 12.0
const LEAST_SCROLL_PX := 120.0
const CARD_COLOUR := Color(0.08, 0.09, 0.11, 0.92)
const BORDER_COLOUR := Color(1.0, 1.0, 1.0, 0.16)

var _settings: UserSettings
var _queue := OutputQueue.new()
var _still := RealtimeStill.new()
var _panorama := Panorama360.new()
var _video := VideoWriter.new()
var _paths := CameraPathEditor.new()
var _offline := OfflineSection.new()
## The video's and the camera paths' hooks from [method setup_video], kept so a later [method setup] passes them on (T-250, F222).
var _playback_source := Callable()
var _bind_run := Callable()
var _use_camera := Callable()
var _dialog_parent: Node
var _folder_dialog: FileDialog
var _pending_kind := ""  # the output whose Render waits for a folder to be chosen
var _still_size := OptionButton.new()
var _supersample := CheckBox.new()
var _still_look := OptionButton.new()
var _still_render := Button.new()
var _panorama_width := OptionButton.new()
var _panorama_look := OptionButton.new()
var _panorama_render := Button.new()
var _folder_label := Label.new()
var _folder_button := Button.new()
var _progress := ProgressBar.new()
var _progress_label := Label.new()
var _cancel := Button.new()
var _status := Label.new()
var _tabs := TabBar.new()
var _scroll := ScrollContainer.new()
var _scroll_box := MarginContainer.new()
var _scrolled := VBoxContainer.new()
var _replace_queued := false
var _pictures := VBoxContainer.new()
var _video_box := VBoxContainer.new()
var _video_size := OptionButton.new()
var _video_fps := OptionButton.new()
var _video_look := OptionButton.new()
var _video_render := Button.new()
var _video_encode: Button
## T-235 B, contract 9: `() -> Array[Rect2]`, the rectangles over the view (in its pixels) the panel keeps clear of.
var _blocked_source := Callable()
## Test seam: what the file names take as the time (`Time.get_datetime_dict_from_system()` when invalid).
var _clock := Callable()


func _init() -> void:
	name = "OutputMode"
	z_index = 5
	visible = false
	mouse_filter = Control.MOUSE_FILTER_STOP
	custom_minimum_size = Vector2(WIDTH_PX, 0.0)
	add_theme_stylebox_override(&"panel", card_style())
	_queue.name = "Queue"
	_still.name = "Still"
	_panorama.name = "Panorama"
	_video.name = "Video"
	add_child(_queue)
	add_child(_still)
	add_child(_panorama)
	add_child(_video)
	_queue.set_runner(KIND_STILL, Callable(_still, "capture"), Callable(_still, "cancel"))
	_queue.set_runner(KIND_PANORAMA, Callable(_panorama, "capture"), Callable(_panorama, "cancel"))
	_queue.set_runner(KIND_VIDEO, Callable(_video, "write"), Callable(_video, "cancel"))
	_queue.item_started.connect(_on_item_started)
	_queue.item_finished.connect(_on_item_finished)
	_queue.progress_changed.connect(_on_progress)
	_queue.idle.connect(_on_idle)
	_build()


## Wires the mode to the 3D view (`world`), the active camera (a Callable `() -> Camera3D`), the view's settling and the user's
## settings. The folder dialog goes under `dialog_parent` (the shell), outside the 3D view. The hooks of [method setup_video] stay, so
## the two may be called in either order (T-250).
func setup(world: SubViewport, camera_source: Callable, settle: ViewSettle, settings: UserSettings, dialog_parent: Node) -> void:
	_settings = settings
	_dialog_parent = dialog_parent
	_still.setup(world, camera_source, settle)
	_panorama.setup(world, camera_source, settle)
	_video.setup(world, camera_source, settle, _playback_source, _bind_run, _use_camera)
	_paths.setup(camera_source, _use_camera, _playback_source)
	var shell := dialog_parent as UiShell
	if shell != null and shell.settings_dialog() != null:
		shell.settings_dialog().bind_programs(settings)
	var open_settings := Callable(self, "_open_program_settings") if shell != null else Callable()
	_offline.setup(settings, camera_source, _paths, func() -> String: return _settings.output_folder() if _settings != null else "",
			_ask_offline_folder, open_settings, dialog_parent)
	_refresh_folder()


## T-235 B: wires the video and the camera paths to the playback (`() -> PlaybackController`), to binding a run (a coroutine
## `(run_id) -> bool`) and to the view following another camera (`(camera: Camera3D) -> void`, null for the view's own). The mode
## keeps the hooks, so a [method setup] called afterwards passes them on (T-250, F222).
func setup_video(world: SubViewport, camera_source: Callable, settle: ViewSettle, playback_source: Callable, bind_run: Callable,
		use_camera: Callable) -> void:
	_playback_source = playback_source
	_bind_run = bind_run
	_use_camera = use_camera
	_video.setup(world, camera_source, settle, playback_source, bind_run, use_camera)
	_paths.setup(camera_source, use_camera, playback_source)


func video() -> VideoWriter:
	return _video


func camera_paths() -> CameraPathEditor:
	return _paths


## The Offline tab (T-236 B).
func offline() -> OfflineSection:
	return _offline


## T-235 B, contract 9 (see [member _blocked_source]).
func set_blocked_source(source: Callable) -> void:
	_blocked_source = source


## The tab shown: [constant TAB_PICTURES], [constant TAB_VIDEO] or [constant TAB_OFFLINE].
func show_tab(tab: int) -> void:
	_tabs.current_tab = tab
	_on_tab(tab)


func queue() -> OutputQueue:
	return _queue


func still() -> RealtimeStill:
	return _still


func panorama() -> Panorama360:
	return _panorama


## Test seam (see [member _clock]).
func set_clock(clock: Callable) -> void:
	_clock = clock


func is_open() -> bool:
	return visible


## Shows or hides the panel; hiding it does not stop the queue.
func set_open(on: bool) -> void:
	visible = on
	if on:
		_refresh_folder()
		place_in(get_parent_area_size(), _blocked())
		if _tabs.current_tab == TAB_VIDEO:
			_paths.refresh()
	else:
		_paths.stop_preview()


## Places the panel again where it is clear of what is over the view now (a panel opened or closed beside it).
func replace() -> void:
	if visible:
		place_in(get_parent_area_size(), _blocked())


## Places the panel again once the frame's changes are in, as its content has another height.
func _queue_replace() -> void:
	if _replace_queued or not is_inside_tree():
		return
	_replace_queued = true
	(func() -> void:
		_replace_queued = false
		replace()).call_deferred()


## Places the panel in a view `bounds` big, clear of the rectangles in `blocked`: at the top right when that is free, else at the
## free corner nearest it ([method free_corner]).
func place_in(bounds: Vector2, blocked: Array[Rect2] = []) -> void:
	var wanted := _scrolled.get_combined_minimum_size().y
	_scroll.custom_minimum_size.y = wanted
	_scroll_box.add_theme_constant_override(&"margin_right", 0)
	var over := get_combined_minimum_size().y - (bounds.y - 2.0 * MARGIN_PX)
	if over > 0.0:
		_scroll.custom_minimum_size.y = maxf(minf(wanted, LEAST_SCROLL_PX), wanted - over)
		# The bar stands in the card's margin: a wider panel does not fit beside the Measure panel at 1280 px.
		_scroll_box.add_theme_constant_override(&"margin_right", -ceili(_scroll.get_v_scroll_bar().get_combined_minimum_size().x))
	reset_size()
	position = free_corner(bounds, get_combined_minimum_size(), blocked)


## The top-left corner for a box of `box` in a view of `bounds`, a margin from its edges and clear of each of `blocked`: the highest
## of the corners beside or under them, the rightmost first. A box that fits nowhere goes to the top right, under the blocks there.
static func free_corner(bounds: Vector2, box: Vector2, blocked: Array[Rect2]) -> Vector2:
	var right := maxf(MARGIN_PX, bounds.x - box.x - MARGIN_PX)
	var xs: Array[float] = [right, MARGIN_PX]
	var ys: Array[float] = [MARGIN_PX]
	for rect in blocked:
		xs.append_array([rect.position.x - box.x - MARGIN_PX, rect.end.x + MARGIN_PX])
		ys.append(rect.end.y + MARGIN_PX)
	ys.sort()
	xs.sort()
	xs.reverse()
	for y in ys:
		for x in xs:
			var at := Rect2(Vector2(x, y), box)
			if x < MARGIN_PX - 0.5 or y < MARGIN_PX - 0.5 or at.end.x > bounds.x - MARGIN_PX + 0.5 or at.end.y > bounds.y - MARGIN_PX + 0.5:
				continue
			if blocked.all(func(rect: Rect2) -> bool: return not rect.grow(MARGIN_PX - 1.0).intersects(at)):
				return at.position
	var fallback := Vector2(right, MARGIN_PX)
	for rect in blocked:
		if rect.grow(MARGIN_PX - 1.0).intersects(Rect2(fallback, box)):
			fallback.y = maxf(fallback.y, rect.end.y + MARGIN_PX)
	return fallback


func _blocked() -> Array[Rect2]:
	var out: Array[Rect2] = []
	if _blocked_source.is_valid():
		for rect: Rect2 in _blocked_source.call():
			out.append(rect)
	return out


## The spec of the still as the panel's settings give it, without its path.
func still_spec() -> Dictionary:
	var size: Vector2i = STILL_SIZES[maxi(0, _still_size.selected)]
	return {
		"width": size.x, "height": size.y, "supersample": 2 if _supersample.button_pressed else 1,
		"look": RealtimeStill.LOOKS[maxi(0, _still_look.selected)],
	}


## The spec of the video of the chosen camera path as the panel's settings give it, without its folder; `{}` when no path is chosen.
func video_spec() -> Dictionary:
	if _paths.selected_id().is_empty():
		return {}
	var size: Vector2i = VideoWriter.SIZES[maxi(0, _video_size.selected)]
	return {
		"path_id": _paths.selected_id(), "fps": VideoWriter.FPS_CHOICES[maxi(0, _video_fps.selected)], "width": size.x,
		"height": size.y, "look": RealtimeStill.LOOKS[maxi(0, _video_look.selected)],
	}


## The spec of the panorama as the panel's settings give it, without its path.
func panorama_spec() -> Dictionary:
	return {"width": PANORAMA_WIDTHS[maxi(0, _panorama_width.selected)], "look": RealtimeStill.LOOKS[maxi(0, _panorama_look.selected)]}


## Adds the output `kind` with `spec` to the queue, its file in the results folder. Returns the path it will write, or "" when no folder
## is chosen (the folder dialog then opens, and the output is added once a folder is chosen).
func render(kind: String, spec: Dictionary = {}) -> String:
	var folder := _settings.output_folder() if _settings != null else ""
	if folder.is_empty():
		_pending_kind = kind
		_open_folder_dialog()
		return ""
	var full := spec.duplicate() if not spec.is_empty() else _spec_of(kind)
	var project := String(Session.project_state().get("name", "")) if Session.project_state().get("name") is String else ""
	if kind == KIND_VIDEO:
		if full.is_empty():
			_status.text = tr("Choose a camera path first.")
			return ""
		var path_name := String(_paths.selected_entry().get("name", "")) if String(full["path_id"]) == _paths.selected_id() else ""
		full["folder"] = folder.path_join(video_folder_name(project, Session.active_variant_name(), path_name if not path_name.is_empty() else String(full["path_id"])))
		_queue.add(kind, full, _kind_title(kind))
		return String(full["folder"])
	var time: Dictionary = _clock.call() if _clock.is_valid() else Time.get_datetime_dict_from_system()
	full["path"] = OutputQueue.free_path(folder, project, Session.active_variant_name(), kind, time)
	_queue.add(kind, full, _kind_title(kind))
	return String(full["path"])


## Writes a still of the view as it is now, in its own look and shape, with no dialog (T-274, the radial menu's Snapshot): in the results
## folder, or in the user's pictures while none is chosen. The status bar names the file with its folder. Returns the path it will write.
func snapshot() -> String:
	var folder := _settings.output_folder() if _settings != null else ""
	if folder.is_empty():
		folder = OS.get_system_dir(OS.SYSTEM_DIR_PICTURES)
	var project := String(Session.project_state().get("name", "")) if Session.project_state().get("name") is String else ""
	var time: Dictionary = _clock.call() if _clock.is_valid() else Time.get_datetime_dict_from_system()
	var view := (get_viewport() as SubViewport).size if get_viewport() is SubViewport else SNAPSHOT_SIZE
	var size := snapshot_size(view)
	var look := String(Session.view().look())
	var path := OutputQueue.free_path(folder, project, Session.active_variant_name(), KIND_STILL, time)
	_queue.add(KIND_STILL, {
		"width": size.x, "height": size.y, "supersample": 1, "look": look, "path": path, "say_folder": true,
	}, tr("Snapshot"))
	return path


## The size of a snapshot of a view of `view` pixels: the view's own shape, at least as wide as [constant SNAPSHOT_SIZE].
static func snapshot_size(view: Vector2i) -> Vector2i:
	if view.x < 1 or view.y < 1:
		return SNAPSHOT_SIZE
	var scale := maxf(1.0, float(SNAPSHOT_SIZE.x) / float(view.x))
	var size := Vector2(view) * scale
	size *= minf(1.0, minf(RealtimeStill.MAX_WIDTH / size.x, RealtimeStill.MAX_HEIGHT / size.y))
	return Vector2i(size.round())


## The folder of a camera path's video in the results folder: `<project>_<variant>_video_<path>`, the same for each render of the path, so
## a render resumes the last one (T-235 B).
static func video_folder_name(project: String, variant: String, path_name: String) -> String:
	return "%s_%s_video_%s" % [OutputQueue.safe_name(project, "project"), OutputQueue.safe_name(variant, "variant"), OutputQueue.safe_name(path_name, "path")]


func _spec_of(kind: String) -> Dictionary:
	match kind:
		KIND_STILL:
			return still_spec()
		KIND_VIDEO:
			return video_spec()
	return panorama_spec()


func cancel() -> void:
	_queue.cancel()


## The results folder (T-235): kept in the user's settings, which are saved at once.
func set_folder(path: String) -> void:
	if _settings == null:
		return
	_settings.set_output_folder(path)
	_settings.save()
	_refresh_folder()


static func card_style() -> StyleBoxFlat:
	var box := StyleBoxFlat.new()
	box.bg_color = CARD_COLOUR
	box.border_color = BORDER_COLOUR
	box.set_border_width_all(1)
	box.set_corner_radius_all(6)
	box.set_content_margin_all(10)
	return box


## The text of a size, its numbers through [Fmt].
static func size_text(width: int, height: int) -> String:
	return Messages.fill(TranslationServer.translate("{width} × {height} px"), {"width": width, "height": height})


func _kind_title(kind: String) -> String:
	match kind:
		KIND_STILL:
			return tr("Still")
		KIND_VIDEO:
			return tr("Video")
	return tr("360° panorama")


func _build() -> void:
	var column := VBoxContainer.new()
	column.name = "Column"
	column.add_theme_constant_override(&"separation", 4)
	add_child(column)
	var title := Label.new()
	title.name = "Title"
	title.theme_type_variation = &"PanelTitle"
	title.text = tr("Output")
	column.add_child(title)
	_tabs.name = "Tabs"
	_tabs.add_tab(tr("Pictures"))
	_tabs.add_tab(tr("Video"))
	_tabs.add_tab(tr("Offline"))
	_tabs.tab_changed.connect(_on_tab)
	column.add_child(_tabs)
	_pictures.name = "Pictures"
	_pictures.add_theme_constant_override(&"separation", 4)
	# The 3D view is about 500 px high at 1280 x 800, lower than a tab's controls: they scroll, and the folder and the progress stay (T-289).
	_scroll.name = "TabScroll"
	_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	_scroll.follow_focus = true
	column.add_child(_scroll_box)
	_scroll_box.add_child(_scroll)
	_scrolled.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_scrolled.minimum_size_changed.connect(_queue_replace)
	_scroll.add_child(_scrolled)
	_scrolled.add_child(_pictures)
	_build_video()
	_scrolled.add_child(_video_box)
	_scrolled.add_child(_offline)
	_build_pictures()
	_build_rest(column)


func _build_pictures() -> void:
	var column := _pictures
	column.add_child(_heading(tr("Still")))
	_still_size.name = "StillSize"
	for size in STILL_SIZES:
		_still_size.add_item(size_text(size.x, size.y))
	_still_size.select(1)
	_still_size.tooltip_text = tr("The still's size in pixels.")
	column.add_child(_still_size)
	_supersample.name = "Supersample"
	_supersample.text = tr("Supersample 2×")
	_supersample.tooltip_text = tr("Render at twice the size and reduce, for smoother edges. A size the graphics card cannot hold is refused.")
	column.add_child(_supersample)
	_fill_looks(_still_look, "StillLook")
	column.add_child(_still_look)
	_still_render.name = "RenderStill"
	_still_render.text = tr("Render")
	_still_render.tooltip_text = tr("Render the still from the current view once the view has settled.")
	_still_render.pressed.connect(func() -> void: render(KIND_STILL))
	column.add_child(_still_render)

	column.add_child(_heading(tr("360° panorama")))
	_panorama_width.name = "PanoramaWidth"
	for width in PANORAMA_WIDTHS:
		_panorama_width.add_item(size_text(width, width / 2))
	_panorama_width.tooltip_text = tr("The panorama's size in pixels: twice as wide as it is high.")
	column.add_child(_panorama_width)
	_fill_looks(_panorama_look, "PanoramaLook")
	column.add_child(_panorama_look)
	_panorama_render.name = "RenderPanorama"
	_panorama_render.text = tr("Render")
	_panorama_render.tooltip_text = tr("Render a level 360° panorama from the current camera's position, facing its heading.")
	_panorama_render.pressed.connect(func() -> void: render(KIND_PANORAMA))
	column.add_child(_panorama_render)


func _build_video() -> void:
	_video_box.name = "VideoBox"
	_video_box.visible = false
	_video_box.add_theme_constant_override(&"separation", 4)
	_video_box.add_child(_heading(tr("Camera paths")))
	_video_box.add_child(_paths)
	_video_box.add_child(_heading(tr("Video")))
	var row := HBoxContainer.new()
	row.name = "VideoRow"
	_video_size.name = "VideoSize"
	for size in VideoWriter.SIZES:
		_video_size.add_item(size_text(size.x, size.y))
	_video_size.select(1)
	_video_size.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_video_size.tooltip_text = tr("The video's frame size in pixels.")
	row.add_child(_video_size)
	_video_fps.name = "VideoFps"
	for fps in VideoWriter.FPS_CHOICES:
		_video_fps.add_item(Messages.fill(tr("{fps} fps"), {"fps": fps}))
	_video_fps.select(VideoWriter.FPS_CHOICES.find(VideoWriter.DEFAULT_FPS))
	_video_fps.tooltip_text = tr("Frames per second.")
	row.add_child(_video_fps)
	_video_box.add_child(row)
	_fill_looks(_video_look, "VideoLook")
	_video_box.add_child(_video_look)
	_video_render.name = "RenderVideo"
	_video_render.text = tr("Render")
	_video_render.tooltip_text = tr("Write the chosen camera path's frames as PNG pictures, each once the view has settled. A second render of the path goes on where the last one stopped.")
	_video_render.pressed.connect(func() -> void: render(KIND_VIDEO))
	_video_box.add_child(_video_render)
	_video_encode = _offline.make_encode_button()
	_video_box.add_child(_video_encode)


func _on_tab(tab: int) -> void:
	_pictures.visible = tab == TAB_PICTURES
	_video_box.visible = tab == TAB_VIDEO
	_offline.visible = tab == TAB_OFFLINE
	if tab == TAB_OFFLINE and not _offline.has_status():
		_offline.refresh_status()
	if tab == TAB_VIDEO:
		_paths.refresh()
	else:
		_paths.stop_preview()
	if visible:
		place_in(get_parent_area_size(), _blocked())


func _build_rest(column: VBoxContainer) -> void:
	column.add_child(_heading(tr("Results folder")))
	var folder_row := HBoxContainer.new()
	folder_row.name = "FolderRow"
	_folder_label.name = "Folder"
	_folder_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_folder_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_folder_label.mouse_filter = Control.MOUSE_FILTER_PASS
	folder_row.add_child(_folder_label)
	_folder_button.name = "ChooseFolder"
	_folder_button.text = tr("Choose…")
	_folder_button.tooltip_text = tr("Choose the folder the stills and panoramas are written to.")
	_folder_button.pressed.connect(_open_folder_dialog)
	folder_row.add_child(_folder_button)
	column.add_child(folder_row)

	_progress_label.name = "ProgressText"
	_progress_label.visible = false
	column.add_child(_progress_label)
	var progress_row := HBoxContainer.new()
	progress_row.name = "ProgressRow"
	_progress.name = "Progress"
	_progress.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_progress.show_percentage = false
	_progress.min_value = 0.0
	_progress.visible = false
	progress_row.add_child(_progress)
	_cancel.name = "Cancel"
	_cancel.text = tr("Cancel")
	_cancel.tooltip_text = tr("Stop the output being rendered and drop the ones waiting. No partial file is left.")
	_cancel.visible = false
	_cancel.pressed.connect(cancel)
	progress_row.add_child(_cancel)
	column.add_child(progress_row)
	column.add_child(_offline.progress_box())
	_offline.finished.connect(_on_offline_finished)
	_status.name = "Status"
	_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_status.custom_minimum_size = Vector2(WIDTH_PX - 20.0, 0.0)
	column.add_child(_status)


func _heading(text: String) -> Label:
	var label := Label.new()
	label.text = text
	label.add_theme_color_override(&"font_color", Color(1.0, 1.0, 1.0, 0.7))
	return label


func _fill_looks(button: OptionButton, button_name: String) -> void:
	button.name = button_name
	button.add_item(tr("Presentation look"))
	button.add_item(tr("Engineering look"))
	button.tooltip_text = tr("The look the output is drawn in. The view takes it while the output renders.")


func _refresh_folder() -> void:
	var folder := _settings.output_folder() if _settings != null else ""
	# T-289: the folder's own name, its whole path in the tooltip: a path is wider than the panel.
	var short := folder.get_file()
	_folder_label.text = tr("Not chosen") if folder.is_empty() else (short if not short.is_empty() else folder)
	_folder_label.tooltip_text = folder


func _open_folder_dialog() -> void:
	if _folder_dialog == null:
		_folder_dialog = FileDialog.new()
		_folder_dialog.name = "OutputFolderDialog"
		_folder_dialog.title = tr("Results folder")
		_folder_dialog.access = FileDialog.ACCESS_FILESYSTEM
		_folder_dialog.file_mode = FileDialog.FILE_MODE_OPEN_DIR
		_folder_dialog.dir_selected.connect(_on_folder_chosen)
		_folder_dialog.canceled.connect(func() -> void: _pending_kind = "")
		var parent := _dialog_parent if _dialog_parent != null else self
		parent.add_child(_folder_dialog)
	var folder := _settings.output_folder() if _settings != null else ""
	if not folder.is_empty():
		_folder_dialog.current_dir = folder
	_folder_dialog.popup_centered_ratio(0.6)


func _on_folder_chosen(path: String) -> void:
	set_folder(path)
	if not _pending_kind.is_empty():
		var kind := _pending_kind
		_pending_kind = ""
		if kind.begins_with(OFFLINE_PENDING):
			_offline.render(kind.trim_prefix(OFFLINE_PENDING))
		else:
			render(kind)


func _on_item_started(_index: int, item: Dictionary) -> void:
	_progress_label.text = Messages.fill(tr("Rendering {name}…"), {"name": String(item.get("label", ""))})
	_progress_label.visible = true
	_progress.visible = true
	_cancel.visible = true


func _on_item_finished(_index: int, item: Dictionary, result: Dictionary) -> void:
	if bool(result.get("ok", false)):
		var written := String(result.get("path", ""))
		var in_full := bool((item.get("spec", {}) as Dictionary).get("say_folder", false))
		_status.text = Messages.fill(tr("Written: {file}"), {"file": written if in_full else written.get_file()})
	else:
		var args: Dictionary = result.get("args", {})
		_status.text = Messages.text(String(result.get("key", "")), args, String(result.get("message", "")))
	EventBus.status_message.emit(_status.text)
	if String(item.get("kind", "")) == KIND_VIDEO and bool(result.get("ok", false)):
		# The sequence's own rate is the fps it was written at; `frames_per_s` is how fast it was rendered, not its rate.
		var spec: Dictionary = item.get("spec", {})
		_offline.offer_sequence(String(result.get("folder", result.get("path", ""))), int(spec.get("fps", VideoWriter.DEFAULT_FPS)))
	rendered.emit(String(item.get("kind", "")), result)


func _on_progress(done: int, total: int) -> void:
	_progress.max_value = maxf(1.0, float(total))
	_progress.value = float(done)
	_progress.tooltip_text = Messages.fill(tr("{done} of {total} done"), {"done": done, "total": total})


func _on_idle() -> void:
	_progress_label.visible = false
	_progress.visible = false
	_cancel.visible = false


## An offline output asks for the results folder first, as the Pictures tab does, and renders once one is chosen.
func _ask_offline_folder(kind: String) -> void:
	_pending_kind = OFFLINE_PENDING + kind
	_open_folder_dialog()


func _open_program_settings() -> void:
	var shell := _dialog_parent as UiShell
	if shell == null:
		return
	shell.open_settings()
	shell.settings_dialog().show_programs_row()


func _on_offline_finished(_kind: String, result: Dictionary) -> void:
	if bool(result.get("ok", false)):
		_status.text = Messages.fill(tr("Written: {file}"), {"file": String(result.get("path", "")).get_file()})
	else:
		_status.text = Messages.text(String(result.get("key", "")), result.get("args", {}), String(result.get("message", "")))
	EventBus.status_message.emit(_status.text)
	if visible:
		place_in(get_parent_area_size(), _blocked())
