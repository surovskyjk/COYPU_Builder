extends GdUnitTestSuite
## The Import model dialog (T-193 Part B: contract item 5's `model_import_dialog.gd`, acceptance criterion 5, and the licence-check
## mutant). A fake backend records what it is sent and answers as T-192's `model.import` and `model.make_item` do: a licence or an
## attribution that is empty once trimmed is refused with its key before any reading. The import's reply can be held, so a test sees
## the job's progress and presses Cancel while it runs. The dialog sends the credit as typed and shows the backend's refusal: it never
## decides on its own.

const MODEL_SHA := "d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4"
const ITEM_SHA := "e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5"
const LICENCE := "CC-BY-4.0"
const ATTRIBUTION := "The bench's maker"
const MODEL_NAME := "bench"
const IDENTITY_ROW := [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0]

var _calls: Array = []
var _hold := false
var _cancelled := false
var _refusals := {}  # method -> IpcEnvelope
var _messages: Array = []
var _imported: Array = []
var _path := ""


func before_test() -> void:
	_calls.clear()
	_hold = false
	_cancelled = false
	_refusals.clear()
	_messages.clear()
	_imported.clear()
	_path = ProjectSettings.globalize_path("user://t193b_bench.glb")
	EventBus.status_message.connect(_on_status)


func after_test() -> void:
	EventBus.status_message.disconnect(_on_status)


func _on_status(text: String) -> void:
	_messages.append(text)


func _res(result: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.error = {}
	envelope.blobs = {}
	return envelope


func _err(code: String, message: String, key: String = "", args: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "err"
	envelope.result = {}
	envelope.error = {"code": code, "message": message}
	if not key.is_empty():
		envelope.error["key"] = key
		envelope.error["args"] = args
	envelope.blobs = {}
	return envelope


## The fake backend, a coroutine as `Backend.request` is.
func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	match method:
		"job.cancel":
			_cancelled = true
			return _res({"cancelled": true})
		"model.import":
			# T-192's `credit`: both are required, checked before the worker starts.
			if String(params.get("licence", "")).strip_edges().is_empty():
				return _err("E_BAD_PARAMS", "a model needs its licence", "model.licence_required")
			if String(params.get("attribution", "")).strip_edges().is_empty():
				return _err("E_BAD_PARAMS", "a model needs its attribution", "model.attribution_required")
			while _hold and not _cancelled:
				await get_tree().process_frame
			if _cancelled:
				return _err(Backend.CANCELLED_CODE, "the request was cancelled")
			if _refusals.has(method):
				return _refusals[method]
			return _res({"sha256": MODEL_SHA, "name": MODEL_NAME, "triangle_count": 12, "vertex_count": 24, "bounds_min": [-0.5, -0.5, -0.5],
				"bounds_max": [0.5, 0.5, 0.5], "materials": [], "stored": true, "revision": 3})
		"model.make_item":
			if _refusals.has(method):
				return _refusals[method]
			return _res({"name": String(params.get("name", "")), "definition": "item", "sha256": ITEM_SHA, "revision": 4, "added": [ITEM_SHA]})
	return _err("E_BAD_PARAMS", "unknown method")


func _calls_of(method: String) -> Array:
	return _calls.filter(func(call: Dictionary) -> bool: return call["method"] == method).map(
		func(call: Dictionary) -> Dictionary: return call["params"])


func _dialog() -> ModelImportDialog:
	var dialog: ModelImportDialog = auto_free(ModelImportDialog.new())
	add_child(dialog)
	dialog.requester = Callable(self, "_fake")
	dialog.imported.connect(func(sha: String, item_name: String) -> void: _imported.append([sha, item_name]))
	dialog.open()
	dialog.set_file(_path)
	return dialog


func _frames(count: int) -> void:
	for _index in count:
		await get_tree().process_frame


func _type(field: LineEdit, text: String) -> void:
	field.text = text
	field.text_changed.emit(text)


## The licence and the attribution are sent exactly as typed, with the file and a job id; nothing is trimmed or filled in. The up axis and
## the unit are sent only when chosen. Kills the mutant of the client sending a model without its licence.
func test_the_import_sends_the_licence_and_attribution_as_typed() -> void:
	var dialog := _dialog()
	_type(dialog.licence_field(), " " + LICENCE + " ")
	_type(dialog.attribution_field(), ATTRIBUTION)
	assert_bool(await dialog.submit()).is_true()
	var sent: Dictionary = _calls_of("model.import")[0]
	assert_str(String(sent["path"])).is_equal(_path)
	assert_str(String(sent["licence"])).is_equal(" " + LICENCE + " ")
	assert_str(String(sent["attribution"])).is_equal(ATTRIBUTION)
	assert_str(String(sent.get("job_id", ""))).starts_with("job-")
	assert_bool(sent.has("up_axis")).is_false()
	assert_bool(sent.has("unit")).is_false()
	# The item carries the same credit, and the model's own name when none was typed.
	var item: Dictionary = _calls_of("model.make_item")[0]
	assert_str(String(item["model"])).is_equal(MODEL_SHA)
	assert_str(String(item["name"])).is_equal(MODEL_NAME)
	assert_str(String(item["licence"])).is_equal(" " + LICENCE + " ")
	assert_str(String(item["attribution"])).is_equal(ATTRIBUTION)


func test_a_chosen_up_axis_unit_name_kind_anchoring_and_height_are_sent() -> void:
	var dialog := _dialog()
	_type(dialog.licence_field(), LICENCE)
	_type(dialog.attribution_field(), ATTRIBUTION)
	dialog.up_axis_choice().select(ModelImportDialog.UP_AXES.find("z"))
	dialog.unit_choice().select(ModelImportDialog.UNITS.find(0.001))
	_type(dialog.name_field(), "park_bench")
	dialog.kind_choice().select(ModelImportDialog.KINDS.find("furniture"))
	dialog.anchoring_choice().select(ModelImportDialog.ANCHORINGS.find("lrs"))
	dialog.height_choice().select(ModelImportDialog.HEIGHT_REFS.find("top_of_rail"))
	assert_bool(await dialog.submit()).is_true()
	var sent: Dictionary = _calls_of("model.import")[0]
	assert_str(String(sent["up_axis"])).is_equal("z")
	assert_float(float(sent["unit"])).is_equal(0.001)
	var item: Dictionary = _calls_of("model.make_item")[0]
	assert_str(String(item["name"])).is_equal("park_bench")
	assert_str(String(item["kind"])).is_equal("furniture")
	assert_str(String(item["anchoring"])).is_equal("lrs")
	assert_str(String(item["height_ref"])).is_equal("top_of_rail")


## Criterion 5, "the dialog refuses an empty licence": the request goes to the backend with the licence as it stands, empty, and the
## backend's refusal is shown from its key, beside the licence field. No item is made, the dialog stays open, and a typed licence
## clears the message. Kills the licence-check mutant on the client: a dialog that fills in a licence, or goes on past the refusal.
func test_an_empty_licence_is_refused_by_the_backend_and_shown_beside_its_field() -> void:
	var dialog := _dialog()
	_type(dialog.attribution_field(), ATTRIBUTION)
	assert_bool(await dialog.submit()).is_false()
	assert_array(_calls_of("model.import")).has_size(1)
	assert_str(String(_calls_of("model.import")[0]["licence"])).is_empty()
	assert_array(_calls_of("model.make_item")).is_empty()
	assert_array(_imported).is_empty()
	assert_bool(dialog.visible).is_true()
	assert_bool(dialog.is_running()).is_false()
	assert_str(dialog.error_text()).is_equal(ModelImportDialog.template_of(ModelImportDialog.KEY_LICENCE, {}))
	assert_str(dialog.error_text()).not_contains("a model needs its licence")
	assert_object(dialog.flagged_field()).is_same(dialog.licence_field())
	assert_bool(dialog.get_ok_button().disabled).is_false()
	_type(dialog.licence_field(), LICENCE)
	assert_str(dialog.error_text()).is_empty()
	assert_object(dialog.flagged_field()).is_null()
	# With the licence typed, the same dialog imports.
	assert_bool(await dialog.submit()).is_true()
	assert_array(_imported).is_equal([[ITEM_SHA, MODEL_NAME]])


func test_an_empty_attribution_is_refused_and_shown_beside_its_field() -> void:
	var dialog := _dialog()
	_type(dialog.licence_field(), LICENCE)
	_type(dialog.attribution_field(), "   ")
	assert_bool(await dialog.submit()).is_false()
	assert_str(String(_calls_of("model.import")[0]["attribution"])).is_equal("   ")
	assert_object(dialog.flagged_field()).is_same(dialog.attribution_field())
	assert_str(dialog.error_text()).is_equal(ModelImportDialog.template_of(ModelImportDialog.KEY_ATTRIBUTION, {}))
	assert_array(_calls_of("model.make_item")).is_empty()


## Without a file nothing is sent: the dialog asks for one.
func test_no_file_sends_nothing_and_asks_for_one() -> void:
	var dialog := _dialog()
	dialog.set_file("")
	_type(dialog.licence_field(), LICENCE)
	_type(dialog.attribution_field(), ATTRIBUTION)
	assert_bool(await dialog.submit()).is_false()
	assert_array(_calls).is_empty()
	assert_str(dialog.error_text()).is_not_empty()


## Criterion 5, progress: the job's `job.progress` events of this import move the bar and name the phase; an unknown total shows a
## moving bar; another job's events are ignored. The fields are locked while it runs, and a second Import sends nothing.
func test_the_jobs_progress_shows_its_phase_and_ignores_other_jobs() -> void:
	var dialog := _dialog()
	_type(dialog.licence_field(), LICENCE)
	_type(dialog.attribution_field(), ATTRIBUTION)
	_hold = true
	dialog.submit()
	await _frames(3)
	var job := dialog.job_id()
	assert_str(job).is_equal(String(_calls_of("model.import")[0]["job_id"]))
	assert_bool(dialog.is_running()).is_true()
	assert_bool(dialog.get_ok_button().disabled).is_true()
	assert_bool(dialog.licence_field().editable).is_false()
	assert_str(dialog.progress_text()).is_equal(ModelImportDialog.phase_text(ModelImportDialog.PHASE_READING))
	Backend.job_progress.emit(job, {"job_id": job, "phase": "reading", "done": 0, "total": null})
	assert_bool(dialog.progress_bar().indeterminate).is_true()
	Backend.job_progress.emit(job, {"job_id": job, "phase": "storing", "done": 1, "total": 2})
	assert_str(dialog.progress_text()).is_equal(ModelImportDialog.phase_text(ModelImportDialog.PHASE_STORING))
	assert_bool(dialog.progress_bar().indeterminate).is_false()
	assert_float(dialog.progress_bar().value).is_equal(50.0)
	Backend.job_progress.emit("job-other", {"job_id": "job-other", "phase": "reading", "done": 0, "total": 4})
	assert_float(dialog.progress_bar().value).is_equal(50.0)
	assert_str(dialog.progress_text()).is_equal(ModelImportDialog.phase_text(ModelImportDialog.PHASE_STORING))
	assert_bool(await dialog.submit()).is_false()
	assert_array(_calls_of("model.import")).has_size(1)
	_hold = false
	await _frames(6)
	assert_bool(dialog.is_running()).is_false()
	assert_str(dialog.progress_text()).is_empty()
	assert_array(_imported).is_equal([[ITEM_SHA, MODEL_NAME]])


## Criterion 5, cancel: Cancel while the import runs sends `job.cancel` with its job id once, keeps the dialog open with "Stopping…",
## and the cancelled reply closes it with nothing made and the status line saying so.
func test_cancel_stops_the_import_and_makes_nothing() -> void:
	var dialog := _dialog()
	_type(dialog.licence_field(), LICENCE)
	_type(dialog.attribution_field(), ATTRIBUTION)
	_hold = true
	var outcome := []
	var run := func() -> void: outcome.append(await dialog.submit())
	run.call()
	await _frames(3)
	var job := dialog.job_id()
	dialog.get_cancel_button().pressed.emit()
	await _frames(1)
	assert_array(_calls_of("job.cancel")).is_equal([{"job_id": job}])
	assert_bool(dialog.visible).is_true()
	assert_bool(dialog.is_stopping()).is_true()
	assert_str(dialog.progress_text()).is_equal(tr("Stopping…"))
	assert_bool(dialog.get_cancel_button().disabled).is_true()
	dialog.get_cancel_button().pressed.emit()
	# A progress event after the Cancel does not overwrite "Stopping…".
	Backend.job_progress.emit(job, {"job_id": job, "phase": "storing", "done": 0, "total": 1})
	assert_str(dialog.progress_text()).is_equal(tr("Stopping…"))
	await _frames(6)
	assert_array(_calls_of("job.cancel")).has_size(1)
	assert_array(outcome).is_equal([false])
	assert_bool(dialog.visible).is_false()
	assert_bool(dialog.is_running()).is_false()
	assert_bool(dialog.is_stopping()).is_false()
	assert_array(_calls_of("model.make_item")).is_empty()
	assert_array(_imported).is_empty()
	assert_array(_messages).contains([tr("The model import was stopped. Nothing was stored.")])


## Cancel with no import running only closes the dialog.
func test_cancel_without_an_import_sends_nothing() -> void:
	var dialog := _dialog()
	dialog.get_cancel_button().pressed.emit()
	await _frames(2)
	assert_array(_calls).is_empty()
	assert_bool(dialog.visible).is_false()


## Every refusal is shown from its key and its arguments, never from the backend's English, and a key the dialog does not know shows the
## backend's sentence. A refusal of the item keeps the dialog open.
func test_refusals_are_shown_from_their_keys_and_arguments() -> void:
	var extension := ModelImportDialog.refusal_text(
		{"code": "E_BAD_PARAMS", "message": "english", "key": "model.extension_unsupported", "args": {"extension": "KHR_draco_mesh_compression"}})
	assert_str(extension).contains("KHR_draco_mesh_compression").not_contains("english").not_contains("{extension}")
	var long := ModelImportDialog.refusal_text(
		{"code": "E_BAD_PARAMS", "message": "english", "key": "model.credit_too_long", "args": {"licence_limit": 80, "attribution_limit": 400}})
	assert_str(long).contains(Fmt.count(80)).contains(Fmt.count(400)).not_contains("english")
	var missing := ModelImportDialog.refusal_text(
		{"code": "E_NOT_FOUND", "message": "english", "key": "model.not_found", "args": {"name": "bench.glb"}})
	assert_str(missing).contains("bench.glb").not_contains("english")
	assert_str(ModelImportDialog.refusal_text({"code": "E_NO_PROJECT", "message": "english"})).not_contains("english").is_not_empty()
	assert_str(ModelImportDialog.refusal_text({"code": "E_BAD_PARAMS", "message": "the backend's own words", "key": "model.someday"})) \
		.is_equal("the backend's own words")
	var dialog := _dialog()
	_type(dialog.licence_field(), LICENCE)
	_type(dialog.attribution_field(), ATTRIBUTION)
	_refusals["model.import"] = _err("E_BAD_PARAMS", "english", "model.hierarchy_too_deep", {"limit": 64})
	assert_bool(await dialog.submit()).is_false()
	assert_str(dialog.error_text()).contains(Fmt.count(64)).not_contains("english")
	assert_object(dialog.flagged_field()).is_null()
	_refusals.erase("model.import")
	_refusals["model.make_item"] = _err("E_BAD_PARAMS", "english", "model.item_field", {"field": "kind", "value": "bridge"})
	assert_bool(await dialog.submit()).is_false()
	assert_str(dialog.error_text()).contains("bridge").not_contains("english")
	assert_bool(dialog.visible).is_true()
	assert_array(_imported).is_empty()


## Criterion 5, "the imported item appears in the library": on success the library is read again, it opens, and the new item is chosen
## in it, with its thumbnail as its row's icon. The fake renderer stands for the SubViewport render the headless run cannot make.
func test_the_imported_item_is_chosen_in_the_library_with_its_thumbnail() -> void:
	var listed := [
		{"name": "signal_post", "kind": "equipment", "sha256": MODEL_SHA.substr(0, 60) + "aaaa", "licence": "CC0-1.0", "attribution": "",
			"modes": ["heavy_rail"], "mesh_keys": ["k0"], "instance_transforms": [IDENTITY_ROW]},
	]
	var catalogue_reads := [0]
	var request := func(method: String, params: Dictionary) -> IpcEnvelope:
		if method == "catalogue.list":
			catalogue_reads[0] += 1
			var entries := listed.duplicate(true)
			if not _calls_of("model.make_item").is_empty():
				entries.append({"name": MODEL_NAME, "kind": "equipment", "sha256": ITEM_SHA, "licence": LICENCE, "attribution": ATTRIBUTION,
					"modes": ["heavy_rail"], "mesh_keys": ["k_model"], "instance_transforms": [IDENTITY_ROW]})
			await get_tree().process_frame
			return _res({"entries": entries})
		if method == "object.instances":
			await get_tree().process_frame
			return _res({"revision": 0, "objects": [], "groups": []})
		return await _fake(method, params)
	var world: SubViewport = auto_free(SubViewport.new())
	add_child(world)
	var editor: LibraryEditor = auto_free(LibraryEditor.new())
	add_child(editor)
	editor.setup(null, world, null)
	editor.set_request_override(request)
	var thumb_dir := "user://t193b_thumbs_%d" % Time.get_ticks_usec()
	var rendered: Array = []
	editor.thumbnails().set_renderer(func(entry: Dictionary) -> Image:
		rendered.append(String(entry.get("sha256", "")))
		var image := Image.create(8, 8, false, Image.FORMAT_RGBA8)
		image.fill(Color.WHITE)
		return image)
	editor.thumbnails()._directory = thumb_dir
	editor.on_command(Ribbon.CMD_IMPORT_MODEL)
	var dialog := editor.import_dialog()
	assert_bool(dialog.visible).is_true()
	dialog.set_file(_path)
	_type(dialog.licence_field(), LICENCE)
	_type(dialog.attribution_field(), ATTRIBUTION)
	assert_bool(await dialog.submit()).is_true()
	await _frames(10)
	assert_bool(dialog.visible).is_false()
	assert_int(catalogue_reads[0]).is_greater_equal(1)
	assert_bool(editor.is_panel_shown()).is_true()
	assert_str(editor.chosen()).is_equal(ITEM_SHA)
	assert_str(editor.panel().chosen()).is_equal(ITEM_SHA)
	var row := editor.panel().row(ITEM_SHA)
	assert_object(row).is_not_null()
	assert_bool(row.is_selected(0)).is_true()
	assert_str(editor.panel().licence_text(ITEM_SHA)).is_equal(LICENCE)
	assert_array(rendered).contains([ITEM_SHA])
	assert_object(row.get_icon(0)).is_not_null()
	var absolute := ProjectSettings.globalize_path(thumb_dir)
	for file in DirAccess.get_files_at(absolute):
		DirAccess.remove_absolute(absolute.path_join(file))
	DirAccess.remove_absolute(absolute)
