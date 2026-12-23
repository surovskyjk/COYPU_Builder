extends GdUnitTestSuite
## T-136 Part C2: the import dialog against the live backend, through the real `Backend` autoload. The synthetic samples are
## written by `tools/write_import_samples.py` into a temporary folder outside the repository, and `after()` shuts the backend
## down and removes that folder. The online step stops before an inspect, which would reach the network (Part C2
## clarification 2): the provider flow is covered by the unit tests and by the Kralupy capture.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _TERRAIN_5514 := "sample_terrain_5514.tif"
const _TERRAIN_NOCRS := "sample_terrain_nocrs.tif"
const _NOCRS_NOTICE := "No coordinate system declared — choose one in Settings"
const _SCRIPT_RELATIVE_PATH := "../tools/write_import_samples.py"
const _BACKEND_RELATIVE_PATH := "../backend"
const _FIXTURES_RELATIVE_PATH := "../backend/tests/fixtures/synthetic"
const _GPKG_NAME := "layers_two_tables.gpkg"
const _GPKG_SCRIPT_NAME := "write_layers_gpkg.py"
const _GPKG_SOURCE_NAME := "C150 layers"
const _GPKG_KIND := "vegetation"
const _WINDOW_SIZE := Vector2i(1280, 720)
## The script the test runs to write its GeoPackage: the backend's own fixture builder, with two feature tables.
const _GPKG_SCRIPT := """import sys
from pathlib import Path

import shapely

sys.path.insert(0, sys.argv[1])
from vector import write_gpkg

write_gpkg(
    Path(sys.argv[2]),
    {
        "roads": [
            (shapely.LineString([(14.20, 50.24), (14.21, 50.25)]), {"name": "first"}),
            (shapely.LineString([(14.21, 50.25), (14.22, 50.26)]), {"name": "second"}),
        ],
        "buildings": [
            (shapely.Polygon([(14.20, 50.24), (14.201, 50.24), (14.201, 50.241), (14.20, 50.241)]), {"name": "block"}),
        ],
    },
)
"""

var _temp_dir := ""
var _samples_written := false
var _window_before := Vector2i.ZERO


func before() -> void:
	_temp_dir = OS.get_temp_dir().path_join("coypu_t136c2_%d" % Time.get_ticks_usec())
	DirAccess.make_dir_recursive_absolute(_temp_dir)
	_samples_written = _write_samples()
	Backend.start()
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and elapsed < _READY_TIMEOUT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	if Backend.state() == Backend.State.READY:
		await Backend.request("project.new", {"crs": "EPSG:5514"})
		# The dialog reads the open project from Session, as the app does after a project change.
		var opened := await Backend.request("project.get", {})
		if opened.type == "res":
			Session.set_project_info(opened.result)


func before_test() -> void:
	_window_before = get_window().size


func after_test() -> void:
	get_window().size = _window_before


func after() -> void:
	Session.set_project_info({})
	Backend.shutdown()
	if not _temp_dir.is_empty():
		for file in DirAccess.get_files_at(_temp_dir):
			DirAccess.remove_absolute(_temp_dir.path_join(file))
		DirAccess.remove_absolute(_temp_dir)


## Runs the sample writer through the backend's environment (`uv run --directory backend`), so rasterio is there.
func _write_samples() -> bool:
	var uv := UvLocator.find_uv()
	if uv.is_empty():
		return false
	var root := ProjectSettings.globalize_path("res://")
	var script := root.path_join(_SCRIPT_RELATIVE_PATH).simplify_path()
	var backend_dir := root.path_join(_BACKEND_RELATIVE_PATH).simplify_path()
	var output: Array = []
	var code := OS.execute(uv, ["run", "--directory", backend_dir, "python", "-X", "utf8", script, _temp_dir], output, true)
	return code == 0


func _sample(file_name: String) -> String:
	return _temp_dir.path_join(file_name)


func _dialog() -> ImportDialog:
	var dialog := ImportDialog.new()
	add_child(dialog)
	return auto_free(dialog)


## Inspects the chosen files, sets the horizontal CRS, the clip and the name on Settings, and imports: the path a user takes.
func _import_as_5514(dialog: ImportDialog, source_name: String) -> void:
	await dialog.go_next()
	await dialog.go_next()
	dialog.horizontal_picker().set_code("EPSG:5514")
	dialog.choose_clip(ImportDialog.CLIP_NONE)
	dialog.name_field().text = source_name
	await dialog.go_next()


func _source_list() -> Array:
	var reply: IpcEnvelope = await Backend.request("source.list", {})
	if reply.type != "res":
		return []
	return reply.result.get("sources", [])


func _source_id_named(source_name: String) -> String:
	var sources: Array = await _source_list()
	for entry: Variant in sources:
		if entry is Dictionary and String((entry as Dictionary).get("name", "")) == source_name:
			return String((entry as Dictionary)["id"])
	return ""


## The object ids of a source, in the order the source holds them.
func _object_ids(source_id: String) -> Array:
	var reply: IpcEnvelope = await Backend.request("source.get", {"source_id": source_id})
	var ids: Array = []
	if reply.type == "res":
		for entry: Variant in reply.result.get("objects", []):
			ids.append(String((entry as Dictionary)["id"]))
	return ids


## The index of the re-import choice whose label starts with `source_name`, or -1.
func _reimport_index(dialog: ImportDialog, source_name: String) -> int:
	var choice := dialog.reimport_choice()
	for index in choice.item_count:
		if choice.get_item_text(index).begins_with(source_name):
			return index
	return -1


func test_files_inspect_set_the_crs_and_import_a_source() -> void:
	if not _samples_written:
		fail("the sample files could not be written by tools/write_import_samples.py")
		return
	var dialog := _dialog()
	dialog.prepare([])
	dialog.set_files(PackedStringArray([_sample(_TERRAIN_NOCRS)]))

	await dialog.go_next()
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_INSPECT)
	assert_array(Array(dialog.report_texts())).contains([_NOCRS_NOTICE])
	await dialog.go_next()
	assert_bool(dialog.primary_button().disabled).is_true()
	dialog.horizontal_picker().set_code("EPSG:5514")
	dialog.choose_clip(ImportDialog.CLIP_NONE)
	dialog.name_field().text = "C2 without a CRS"
	assert_bool(dialog.primary_button().disabled).is_false()
	var before := (await _source_list()).size()

	await dialog.go_next()
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_RESULT)
	var sources := await _source_list()
	assert_int(sources.size()).is_equal(before + 1)
	assert_str(await _source_id_named("C2 without a CRS")).is_not_empty()
	assert_array(Array(dialog.result_texts())).contains(["Imported \"C2 without a CRS\""])


## T-250 (F214): the result page shows each warning of the import through Messages. The raster's resolution warning comes
## keyed from the backend; with a catalogue that translates its key, the page shows the translated template filled with the
## import's own values, and not the English.
func test_the_result_page_shows_a_translated_warning_from_its_template() -> void:
	if not _samples_written:
		fail("the sample files could not be written by tools/write_import_samples.py")
		return
	var catalogue := Translation.new()
	catalogue.locale = "qq"
	catalogue.add_message("raster.resolution", "QQ cell {x} by {y}")
	TranslationServer.add_translation(catalogue)
	var locale_before := TranslationServer.get_locale()
	TranslationServer.set_locale("qq")
	var dialog := _dialog()
	dialog.prepare([])
	dialog.set_files(PackedStringArray([_sample(_TERRAIN_5514)]))
	await _import_as_5514(dialog, "T-250 translated warning")
	var texts := Array(dialog.result_texts())
	TranslationServer.set_locale(locale_before)
	TranslationServer.remove_translation(catalogue)
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_RESULT)
	var translated := texts.filter(func(text: Variant) -> bool: return String(text).begins_with("QQ cell "))
	assert_array(translated).append_failure_message(str(texts)).has_size(1)
	assert_str(String(translated[0]) if not translated.is_empty() else "").is_equal("QQ cell 2 by 2")
	var english := texts.filter(func(text: Variant) -> bool: return String(text).begins_with("resolution: cell size"))
	assert_array(english).is_empty()


func test_a_second_run_as_a_reimport_keeps_the_guids() -> void:
	if not _samples_written:
		fail("the sample files could not be written by tools/write_import_samples.py")
		return
	var first := _dialog()
	first.prepare([])
	first.set_files(PackedStringArray([_sample(_TERRAIN_5514)]))
	await _import_as_5514(first, "C2 terrain")
	assert_int(first.step()).is_equal(ImportDialog.STEP_RESULT)

	var source_id := await _source_id_named("C2 terrain")
	assert_str(source_id).is_not_empty()
	var before_ids := await _object_ids(source_id)
	assert_int(before_ids.size()).is_greater(0)
	var count_before := (await _source_list()).size()

	var second := _dialog()
	second.prepare([])
	second.set_files(PackedStringArray([_sample(_TERRAIN_5514)]))
	await second.go_next()
	var index := _reimport_index(second, "C2 terrain")
	assert_int(index).is_greater(0)
	second.choose_reimport(index)
	await second.go_next()
	await second.go_next()
	assert_int(second.step()).is_equal(ImportDialog.STEP_RESULT)

	var texts := second.result_texts()
	assert_int(texts.find("Unchanged")).is_greater_equal(0)
	assert_str(texts[texts.find("Unchanged") + 1]).is_equal(str(before_ids.size()))
	assert_str(texts[texts.find("Added") + 1]).is_equal("0")
	assert_array(await _object_ids(source_id)).is_equal(before_ids)
	assert_int((await _source_list()).size()).is_equal(count_before)


func test_the_online_step_lists_the_live_providers() -> void:
	var formats: IpcEnvelope = await Backend.request("import.formats", {})
	assert_str(formats.type).is_equal("res")
	var providers: Array = formats.result.get("providers", [])
	assert_int(providers.size()).is_greater(1)
	var dialog := _dialog()
	dialog.prepare([])
	dialog.show_online_sources()

	var first := providers[0] as Dictionary
	var deadline := Time.get_ticks_msec() + int(_READY_TIMEOUT_SEC * 1000.0)
	while dialog.provider_button(String(first["provider_id"])) == null and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	for entry: Variant in providers:
		var provider := entry as Dictionary
		assert_object(dialog.provider_button(String(provider["provider_id"]))) \
			.append_failure_message("the online step does not list %s" % provider["provider_id"]).is_not_null()

	var chosen := providers[0] as Dictionary
	dialog.choose_provider(String(chosen["provider_id"]))
	assert_str(dialog.provider_id()).is_equal(String(chosen["provider_id"]))
	assert_str(dialog.kind()).is_equal(String((chosen["kinds"] as Array)[0]))
	assert_dict(dialog.provider_query()).is_equal(chosen["default_query"])
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_SOURCE)


## An OpenStreetMap source with Water chosen from its kind row, and a bounding box clip, inspected by the live backend: the report
## and the Settings step say Water, not the kind the backend answers for when it is not told (T-154 C). The inspect makes no
## network request; the box is fetched only by Import.
func test_an_osm_source_inspected_live_says_the_water_the_user_chose() -> void:
	var dialog := _dialog()
	# An online source needs an alignment to be offered (the Source step); the box clip then bounds what is inspected.
	var alignments: Array[Dictionary] = [{"alignment_id": "al-1", "name": "Track", "station_start": 0.0, "station_end": 1000.0}]
	dialog.prepare(alignments)
	dialog.show_online_sources()
	var deadline := Time.get_ticks_msec() + int(_READY_TIMEOUT_SEC * 1000.0)
	while dialog.provider_button("osm-overpass") == null and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	assert_object(dialog.provider_button("osm-overpass")).is_not_null()
	dialog.choose_provider("osm-overpass")
	# The kind is set with select and item_selected, not by a click: in a headless run a click on the Kind drop-down does
	# not open its popup, even when it is sent through the root viewport (T-154 C fix 2 tried both). The ODbL dialog's
	# click and Escape are real input in test_overpass_client.gd.
	dialog.provider_kind_choice().select(2)
	dialog.provider_kind_choice().item_selected.emit(2)
	dialog.choose_clip(ImportDialog.CLIP_BBOX)
	var bounds := [-745000.0, -1040000.0, -744000.0, -1039000.0]
	var fields := dialog.bbox_fields()
	for index in bounds.size():
		fields[index].text = str(bounds[index])
		fields[index].text_changed.emit(fields[index].text)
	await dialog.go_next()
	assert_bool(await _wait_for_step(dialog, ImportDialog.STEP_INSPECT)).is_true()
	assert_str(dialog.error_text()).is_empty()
	assert_str(dialog.kind()).is_equal("water")
	assert_bool(dialog.report_texts().has("Water")).is_true()
	await dialog.go_next()
	assert_bool(await _wait_for_step(dialog, ImportDialog.STEP_SETTINGS)).is_true()
	assert_str(dialog.kind_text().text).is_equal("Water")


## Runs the GeoPackage writer through the backend's environment; the file lands in the temporary folder. "" when it fails.
func _write_gpkg() -> String:
	var uv := UvLocator.find_uv()
	if uv.is_empty():
		return ""
	var script_path := _temp_dir.path_join(_GPKG_SCRIPT_NAME)
	var file := FileAccess.open(script_path, FileAccess.WRITE)
	if file == null:
		return ""
	file.store_string(_GPKG_SCRIPT)
	file.close()
	var root := ProjectSettings.globalize_path("res://")
	var backend_dir := root.path_join(_BACKEND_RELATIVE_PATH).simplify_path()
	var fixtures := root.path_join(_FIXTURES_RELATIVE_PATH).simplify_path()
	var gpkg_path := _temp_dir.path_join(_GPKG_NAME)
	var output: Array = []
	var code := OS.execute(uv, ["run", "--directory", backend_dir, "python", "-X", "utf8", script_path, fixtures, gpkg_path], output, true)
	return gpkg_path if code == 0 and FileAccess.file_exists(gpkg_path) else ""


## One frame, then another: the Tree and the controls take the layout of a change.
func _settle() -> void:
	await get_tree().process_frame
	await get_tree().process_frame


## Presses and releases the left button at the centre of `control`, the way the OS delivers it: the pointer is warped there, then
## the motion, the press and the release go through Input.parse_input_event. The dialog is a window, so the centre is taken in
## screen coordinates, which is where the pointer is, and only once the window is fitted to its page (F449): a fit between the
## measure and the press moves the control from under the pointer. A disabled control does not react.
func _click(control: Control) -> void:
	await _wait_for_fit(control.get_window() as ImportDialog)
	await _click_point(control.get_screen_position() + control.size / 2.0)


## Presses and releases the left button at the screen point `at` (see [method _click]).
func _click_point(at: Vector2) -> void:
	Input.warp_mouse(at)
	await _settle()
	var motion := InputEventMouseMotion.new()
	motion.position = at
	motion.global_position = at
	Input.parse_input_event(motion)
	await get_tree().process_frame
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	press.position = at
	press.global_position = at
	Input.parse_input_event(press)
	await get_tree().process_frame
	var release := press.duplicate() as InputEventMouseButton
	release.pressed = false
	Input.parse_input_event(release)
	await _settle()


## Scrolls the page part that holds `control` until the control shows, so that a click lands on it.
func _show(control: Control) -> void:
	var node: Node = control.get_parent()
	while node != null and not node is ScrollContainer:
		node = node.get_parent()
	if node is ScrollContainer:
		(node as ScrollContainer).ensure_control_visible(control)
	await _settle()


## Waits until `dialog` is fitted to its page and that layout is taken.
func _wait_for_fit(dialog: ImportDialog) -> void:
	await _settle()
	var deadline := Time.get_ticks_msec() + int(_READY_TIMEOUT_SEC * 1000.0)
	while dialog.is_fitting() and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	assert_bool(dialog.is_fitting()).append_failure_message("the window is still being fitted").is_false()


## Waits until `dialog` shows `step_number` with no request in flight, then until its window is fitted to the new page, so
## that a click on the page lands where the button is. False when that takes longer than the live timeout.
func _wait_for_step(dialog: ImportDialog, step_number: int) -> bool:
	var deadline := Time.get_ticks_msec() + int(_READY_TIMEOUT_SEC * 1000.0)
	while Time.get_ticks_msec() < deadline:
		if dialog.step() == step_number and not dialog.is_busy():
			await _wait_for_fit(dialog)
			return true
		await get_tree().process_frame
	return false


## The layer checkbox whose text starts with `layer_name`, or null.
func _layer_check(dialog: ImportDialog, layer_name: String) -> CheckBox:
	for check: CheckBox in dialog.layer_checks():
		if check.text.begins_with(layer_name):
			return check
	return null


## The import the user makes with the mouse: a two-table GeoPackage, the kind chosen from Import as, one layer unticked, Import
## clicked. Only the ticked layer is imported, and the source has the kind chosen.
func test_a_two_table_geopackage_imports_only_the_layers_ticked_by_mouse() -> void:
	var gpkg := _write_gpkg()
	if gpkg.is_empty():
		fail("the GeoPackage could not be written by the backend's fixture builder")
		return
	get_window().size = _WINDOW_SIZE
	var dialog := _dialog()
	dialog.screen_rect = Rect2i(Vector2i.ZERO, _WINDOW_SIZE)
	dialog.open([])
	dialog.set_files(PackedStringArray([gpkg]))

	# The kind: a click opens the Import as list, and a click on its Vegetation item chooses it, as the user does.
	await _click(dialog.import_as_choice())
	var popup := dialog.import_as_choice().get_popup()
	assert_bool(popup.visible).append_failure_message("the Import as list did not open").is_true()
	var fraction := (4 + 0.5) / float(dialog.import_as_choice().item_count)
	await _click_point(Vector2(popup.position) + Vector2(popup.size) * Vector2(0.5, fraction))
	assert_bool(popup.visible).append_failure_message("the Import as list stayed open after the click on its item").is_false()
	assert_str(dialog.import_as_choice().get_item_text(dialog.import_as_choice().selected)).is_equal("Vegetation")

	await _click(dialog.primary_button())
	assert_bool(await _wait_for_step(dialog, ImportDialog.STEP_INSPECT)).is_true()
	assert_bool(dialog.layers_row().visible).is_true()

	await _click(dialog.primary_button())
	assert_bool(await _wait_for_step(dialog, ImportDialog.STEP_SETTINGS)).is_true()
	assert_int(dialog.layer_checks().size()).is_equal(2)
	var buildings := _layer_check(dialog, "buildings")
	var roads := _layer_check(dialog, "roads")
	assert_object(buildings).is_not_null()
	assert_object(roads).is_not_null()
	assert_str(roads.text).is_equal("roads (2)")
	assert_str(buildings.text).is_equal("buildings (1)")
	assert_bool(roads.button_pressed and buildings.button_pressed).is_true()

	await _show(buildings)
	await _click(buildings)
	assert_bool(buildings.button_pressed).is_false()
	assert_array(Array(dialog.settings_snapshot()["layers"])).contains_exactly(["roads"])
	assert_bool(dialog.primary_button().disabled).is_false()

	dialog.name_field().text = _GPKG_SOURCE_NAME
	await _click(dialog.primary_button())
	assert_bool(await _wait_for_step(dialog, ImportDialog.STEP_RESULT)).is_true()
	var texts := dialog.result_texts()
	assert_int(texts.find("Added")).is_greater_equal(0)
	assert_str(texts[texts.find("Added") + 1]).is_equal("2")

	var source_id := await _source_id_named(_GPKG_SOURCE_NAME)
	assert_str(source_id).is_not_empty()
	var sources := await _source_list()
	var imported := {}
	for entry: Variant in sources:
		if String((entry as Dictionary)["id"]) == source_id:
			imported = entry as Dictionary
	assert_str(String(imported.get("kind", ""))).is_equal(_GPKG_KIND)
	assert_int((await _object_ids(source_id)).size()).is_equal(2)
	dialog.hide()
