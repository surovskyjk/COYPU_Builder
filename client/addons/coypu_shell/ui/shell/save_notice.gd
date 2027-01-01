class_name SaveNotice
extends StateNote
## A save that failed, above the work until the project is saved (T-354): what happened, that the changes are kept, and the two ways on.
## With unsaved changes nothing closes it but a save. A window says it too, but only to a user who is leaving the project ([ProjectFiles]).

const WIDTH_PX := 520.0
const EDGE_PX := 12.0

var _files: ProjectFiles
var _free := Callable()
var _again := Button.new()
var _elsewhere := Button.new()
var _close := Button.new()


## `free` gives the rectangle in window pixels at whose top the notice stands.
func setup(files: ProjectFiles, free: Callable) -> void:
	name = "SaveNotice"
	_files = files
	_free = free
	kind = FAILED
	mouse_filter = Control.MOUSE_FILTER_STOP
	_again.name = "SaveAgain"
	_again.text = tr("Save again")
	_again.pressed.connect(files.retry_save)
	_elsewhere.name = "SaveElsewhere"
	_elsewhere.text = tr("Save As…")
	_elsewhere.pressed.connect(func() -> void: files.save_project_as())
	add_action(_again)
	add_action(_elsewhere)
	_close.name = "Close"
	_close.text = tr("Close")
	_close.pressed.connect(files.forget_save_failure)
	add_action(_close)
	files.save_failure_changed.connect(refresh)
	EventBus.project_state_changed.connect(refresh)
	files.busy_changed.connect(func(busy: bool) -> void:
		_again.disabled = busy
		_elsewhere.disabled = busy)
	minimum_size_changed.connect(place)
	refresh()


func refresh() -> void:
	var failure := _files.save_failure()
	visible = not failure.is_empty()
	if not visible:
		return
	title = tr("%s was not saved") % String(Session.project_state().get("name", ""))
	var dirty := bool(Session.project_state().get("dirty", false))
	text = tr("%s\nYour changes are kept here. Save them again, or to another place.") % failure if dirty else failure
	_close.visible = not dirty  # with changes at stake nothing but a save takes the notice away
	place()


func place() -> void:
	if not visible or not is_inside_tree() or not _free.is_valid():
		return
	var free: Rect2 = _free.call()
	size = Vector2(minf(WIDTH_PX, free.size.x - 2.0 * EDGE_PX), 0.0)
	position = Vector2(free.get_center().x - size.x * 0.5, free.position.y + EDGE_PX).round()
