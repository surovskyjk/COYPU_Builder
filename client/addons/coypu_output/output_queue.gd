class_name OutputQueue
extends Node
## The Output mode's queue (T-235 Part A, contract 4): it runs its items in the order they were added, one at a time, and says how far
## it has come. An item is `{kind, spec, label}`; the runner of its kind makes it (a still, a panorama; Part B adds video).
##
## [method cancel] stops the item being made and drops the ones waiting. A cancelled or failed item leaves no file: the runner writes
## through `<path>.part`, and the queue removes that file, and the item's own file when the item made it, once the item has ended.
##
## A runner is a pair of Callables: `run(spec) -> Dictionary`, a coroutine that returns `{ok, ...}`, and `cancel()`, which makes the
## running `run` return soon. The file name of an item comes from [method file_name] when the Output mode adds it.

## An item started: its place in this run (from 0) and the item.
signal item_started(index: int, item: Dictionary)
## An item ended with `result` (`{ok: true, path, ...}`, or `{ok: false, key, args, message}`).
signal item_finished(index: int, item: Dictionary, result: Dictionary)
## The run's progress: `done` items ended of `total` in the run.
signal progress_changed(done: int, total: int)
## The queue is empty and nothing runs.
signal idle()

var _runners := {}  # kind -> {run: Callable, cancel: Callable}
var _waiting: Array[Dictionary] = []
var _current: Dictionary = {}
var _running := false
var _cancelling := false
var _done := 0
var _total := 0
var _results: Array[Dictionary] = []


## The runner of `kind`: `run(spec) -> Dictionary` (a coroutine) and `cancel()`.
func set_runner(kind: String, run: Callable, cancel_item: Callable) -> void:
	_runners[kind] = {"run": run, "cancel": cancel_item}


func has_runner(kind: String) -> bool:
	return _runners.has(kind)


## Adds an item at the end and starts the queue when it is idle. `spec` must hold the `path` the item writes.
func add(kind: String, spec: Dictionary, label: String = "") -> void:
	_waiting.append({"kind": kind, "spec": spec.duplicate(true), "label": label})
	_total += 1
	progress_changed.emit(_done, _total)
	if not _running:
		_run_all()


## Stops the item being made and drops the items waiting.
func cancel() -> void:
	if not _running:
		return
	_cancelling = true
	_waiting.clear()
	_total = _done + 1
	var runner: Dictionary = _runners.get(String(_current.get("kind", "")), {})
	var cancel_item: Callable = runner.get("cancel", Callable())
	if cancel_item.is_valid():
		cancel_item.call()
	progress_changed.emit(_done, _total)


func is_running() -> bool:
	return _running


## The item being made, or an empty Dictionary.
func current() -> Dictionary:
	return _current.duplicate(true)


## The items waiting, in order.
func waiting() -> Array[Dictionary]:
	return _waiting.duplicate(true)


## The results of the items that ended since the queue was last idle, in order.
func results() -> Array[Dictionary]:
	return _results.duplicate(true)


func progress() -> Vector2i:
	return Vector2i(_done, _total)


func _run_all() -> void:
	_running = true
	_done = 0
	_results.clear()
	while not _waiting.is_empty():
		_current = _waiting.pop_front()
		var index := _done
		item_started.emit(index, _current.duplicate(true))
		var result := await _run_one(_current)
		_results.append(result)
		_done += 1
		item_finished.emit(index, _current.duplicate(true), result)
		progress_changed.emit(_done, _total)
	_current = {}
	_running = false
	_cancelling = false
	_total = 0
	_done = 0
	idle.emit()


func _run_one(item: Dictionary) -> Dictionary:
	var spec: Dictionary = item["spec"]
	var path := String(spec.get("path", ""))
	var existed := not path.is_empty() and FileAccess.file_exists(path)
	var runner: Dictionary = _runners.get(String(item["kind"]), {})
	var run: Callable = runner.get("run", Callable())
	var result: Dictionary
	if not run.is_valid():
		result = RealtimeStill.bad_spec("kind")
	else:
		result = await run.call(spec)
	if _cancelling and bool(result.get("ok", false)):
		# The item finished as the cancel arrived: what was cancelled leaves no file either.
		result = RealtimeStill.cancelled()
	if not bool(result.get("ok", false)) and not path.is_empty():
		_remove(RealtimeStill.part_path(path))
		if not existed:
			_remove(path)
	return result


static func _remove(path: String) -> void:
	if FileAccess.file_exists(path):
		DirAccess.remove_absolute(path)


## The file name of an output: `<project>_<variant>_<kind>_<yyyymmdd-hhmmss>.png`, each name with the characters a file name cannot
## hold replaced by `_`. `time` is a dictionary of `Time.get_datetime_dict_from_system()`.
static func file_name(project: String, variant: String, kind: String, time: Dictionary) -> String:
	var stamp := "%04d%02d%02d-%02d%02d%02d" % [
		int(time.get("year", 0)), int(time.get("month", 0)), int(time.get("day", 0)),
		int(time.get("hour", 0)), int(time.get("minute", 0)), int(time.get("second", 0)),
	]
	return "%s_%s_%s_%s.png" % [safe_name(project, "project"), safe_name(variant, "variant"), safe_name(kind, "output"), stamp]


## The path of a new output in `folder`: [method file_name], with `-2`, `-3` and so on after the time when a file of that name is there
## already (two outputs in the same second).
static func free_path(folder: String, project: String, variant: String, kind: String, time: Dictionary) -> String:
	var name := file_name(project, variant, kind, time)
	var path := folder.path_join(name)
	var count := 2
	while FileAccess.file_exists(path) or FileAccess.file_exists(RealtimeStill.part_path(path)):
		path = folder.path_join("%s-%d.png" % [name.get_basename(), count])
		count += 1
	return path


## `text` with every character other than a letter, a digit, `-` and `.` replaced by `_`, trimmed; `fallback` when nothing is left.
static func safe_name(text: String, fallback: String) -> String:
	var out := ""
	for character in text.strip_edges():
		var code := character.unicode_at(0)
		var keep := character == "-" or character == "." or (code >= 48 and code <= 57) or (code >= 65 and code <= 90) \
				or (code >= 97 and code <= 122) or code > 127
		out += character if keep else "_"
	out = out.strip_edges().trim_prefix(".")
	return out if not out.is_empty() else fallback
