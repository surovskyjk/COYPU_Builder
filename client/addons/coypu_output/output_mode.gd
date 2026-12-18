class_name OutputMode
extends PanelContainer
## The Output mode (T-235 Part A, contract 4; ADR 0025 §5): a panel over the 3D view that lists the outputs, a still and a 360°
## panorama, each with its settings and a Render button; the queue that makes them one at a time, with its progress and Cancel; and the
## results folder, chosen once and kept in [UserSettings]. Part B adds video, T-236 B the offline outputs.
##
## A Render adds an item to the [OutputQueue] with the file name `<project>_<variant>_<kind>_<yyyymmdd-hhmmss>.png` in the results
## folder; without a folder it asks for one first. The still is made by [RealtimeStill] and the panorama by [Panorama360], which wait for
## the view to settle. The panel lives in the 3D view, which has no theme of the app's, so it draws its own dark card.

## An output ended: the queue's result (`{ok: true, path, ...}` or a refusal).
signal rendered(kind: String, result: Dictionary)

const KIND_STILL := "still"
const KIND_PANORAMA := "panorama"
const STILL_SIZES: Array[Vector2i] = [Vector2i(1920, 1080), Vector2i(3840, 2160), Vector2i(7680, 4320)]
const PANORAMA_WIDTHS: Array[int] = [4096, 8192]
const WIDTH_PX := 300.0
const MARGIN_PX := 12.0
const CARD_COLOUR := Color(0.08, 0.09, 0.11, 0.92)
const BORDER_COLOUR := Color(1.0, 1.0, 1.0, 0.16)

var _settings: UserSettings
var _queue := OutputQueue.new()
var _still := RealtimeStill.new()
var _panorama := Panorama360.new()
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
	add_child(_queue)
	add_child(_still)
	add_child(_panorama)
	_queue.set_runner(KIND_STILL, Callable(_still, "capture"), Callable(_still, "cancel"))
	_queue.set_runner(KIND_PANORAMA, Callable(_panorama, "capture"), Callable(_panorama, "cancel"))
	_queue.item_started.connect(_on_item_started)
	_queue.item_finished.connect(_on_item_finished)
	_queue.progress_changed.connect(_on_progress)
	_queue.idle.connect(_on_idle)
	_build()


## Wires the mode to the 3D view (`world`), the active camera (a Callable `() -> Camera3D`), the view's settling and the user's
## settings. The folder dialog goes under `dialog_parent` (the shell), outside the 3D view.
func setup(world: SubViewport, camera_source: Callable, settle: ViewSettle, settings: UserSettings, dialog_parent: Node) -> void:
	_settings = settings
	_dialog_parent = dialog_parent
	_still.setup(world, camera_source, settle)
	_panorama.setup(world, camera_source, settle)
	_refresh_folder()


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
		place_in(get_parent_area_size())


## Places the panel at the top right of a view `bounds` big, clear of the rectangles in `blocked`.
func place_in(bounds: Vector2, blocked: Array[Rect2] = []) -> void:
	reset_size()
	var box := get_combined_minimum_size()
	var at := Vector2(maxf(MARGIN_PX, bounds.x - box.x - MARGIN_PX), MARGIN_PX)
	for rect in blocked:
		if rect.grow(MARGIN_PX - 1.0).intersects(Rect2(at, box)):
			at.y = maxf(at.y, rect.end.y + MARGIN_PX)
	position = at


## The spec of the still as the panel's settings give it, without its path.
func still_spec() -> Dictionary:
	var size: Vector2i = STILL_SIZES[maxi(0, _still_size.selected)]
	return {
		"width": size.x, "height": size.y, "supersample": 2 if _supersample.button_pressed else 1,
		"look": RealtimeStill.LOOKS[maxi(0, _still_look.selected)],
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
	var full := spec.duplicate() if not spec.is_empty() else (still_spec() if kind == KIND_STILL else panorama_spec())
	var time: Dictionary = _clock.call() if _clock.is_valid() else Time.get_datetime_dict_from_system()
	var project := String(Session.project_state().get("name", "")) if Session.project_state().get("name") is String else ""
	full["path"] = OutputQueue.free_path(folder, project, Session.active_variant_name(), kind, time)
	_queue.add(kind, full, _kind_title(kind))
	return String(full["path"])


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
	return tr("Still") if kind == KIND_STILL else tr("360° panorama")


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

	column.add_child(_heading(tr("Results folder")))
	var folder_row := HBoxContainer.new()
	folder_row.name = "FolderRow"
	_folder_label.name = "Folder"
	_folder_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_folder_label.clip_text = true
	_folder_label.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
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
	_folder_label.text = folder if not folder.is_empty() else tr("Not chosen")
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
		render(kind)


func _on_item_started(_index: int, item: Dictionary) -> void:
	_progress_label.text = Messages.fill(tr("Rendering {name}…"), {"name": String(item.get("label", ""))})
	_progress_label.visible = true
	_progress.visible = true
	_cancel.visible = true


func _on_item_finished(_index: int, item: Dictionary, result: Dictionary) -> void:
	if bool(result.get("ok", false)):
		_status.text = Messages.fill(tr("Written: {file}"), {"file": String(result.get("path", "")).get_file()})
	else:
		var args: Dictionary = result.get("args", {})
		_status.text = Messages.text(String(result.get("key", "")), args, String(result.get("message", "")))
	EventBus.status_message.emit(_status.text)
	rendered.emit(String(item.get("kind", "")), result)


func _on_progress(done: int, total: int) -> void:
	_progress.max_value = maxf(1.0, float(total))
	_progress.value = float(done)
	_progress.tooltip_text = Messages.fill(tr("{done} of {total} done"), {"done": done, "total": total})


func _on_idle() -> void:
	_progress_label.visible = false
	_progress.visible = false
	_cancel.visible = false
