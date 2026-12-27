extends GdUnitTestSuite
## The first hour (T-299): with nothing open the commands that need a project wait and say why; New project asks where the project lies; the
## pointer shows what the drawing makes and marks the PIs that do not fit; Build corridor offers the section it lacks; Compute runs offers
## the catalogue's vehicles. The backend is replaced through the seams.

const _DESIGN := "first_hour_design"
const _SIZE := Vector2i(800, 600)
const _CENTRE := Vector2(400.0, 300.0)

var _sent: Array[Dictionary] = []
var _replies := {}  # method -> IpcEnvelope


func before_test() -> void:
	_sent.clear()
	_replies.clear()
	Session.set_project_info({"project_id": "p-1", "alignments": [
		{"alignment_id": _DESIGN, "name": "Main street", "mode": "light_rail_tram", "station_start": 0.0, "station_end": 287.1234567, "design": true}]})


func after_test() -> void:
	Origin.clear_base_point()
	Session.selection().clear()
	Session.set_project_info({"project_id": "", "alignments": []})


func _request(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	return _replies.get(method, _refused({"message": "not canned"}))


func _ok(result: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	return envelope


func _refused(error: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "err"
	envelope.error = error
	return envelope


func _ribbon() -> Ribbon:
	var ribbon := Ribbon.new()
	add_child(ribbon)
	auto_free(ribbon)
	return ribbon


# --- nothing open --------------------------------------------------------------------------------------------

func test_without_a_project_only_the_commands_that_need_none_can_be_pressed() -> void:
	var ribbon := _ribbon()
	ribbon.set_project_open(false)
	for id in ribbon.command_ids():
		var free := Ribbon.WITHOUT_PROJECT.has(id)
		assert_bool(ribbon.is_command_enabled(id)).append_failure_message(String(id)).is_equal(free)
		assert_bool(ribbon.button(id).tooltip_text.contains(Ribbon.no_project_text())).append_failure_message(String(id)).is_equal(not free)
	for id: StringName in [Ribbon.CMD_FILE_NEW, Ribbon.CMD_FILE_OPEN, Ribbon.CMD_DRAW_DESIGN]:
		assert_bool(ribbon.is_command_enabled(id)).is_true()
	ribbon.set_project_open(true)
	for id in ribbon.command_ids():
		assert_bool(ribbon.is_command_enabled(id)).append_failure_message(String(id)).is_true()
		assert_bool(ribbon.button(id).tooltip_text.contains(Ribbon.no_project_text())).is_false()


func test_a_command_its_owner_switched_off_stays_off_when_a_project_opens() -> void:
	var ribbon := _ribbon()
	ribbon.set_project_open(false)
	ribbon.set_command_enabled(Ribbon.CMD_JUNCTION_TURNOUT, false)
	ribbon.set_command_enabled(Ribbon.CMD_JUNCTION_SLIP, true)
	assert_bool(ribbon.is_command_enabled(Ribbon.CMD_JUNCTION_SLIP)).append_failure_message("there is no project yet").is_false()
	ribbon.set_project_open(true)
	assert_bool(ribbon.is_command_enabled(Ribbon.CMD_JUNCTION_TURNOUT)).is_false()
	assert_bool(ribbon.is_command_enabled(Ribbon.CMD_JUNCTION_SLIP)).is_true()


func test_a_relabelled_command_still_says_that_it_needs_a_project() -> void:
	var ribbon := _ribbon()
	ribbon.set_project_open(false)
	ribbon.relabel(Ribbon.CMD_EDIT_DESIGN, "Derive design…", "Derive it.")
	assert_str(ribbon.button(Ribbon.CMD_EDIT_DESIGN).tooltip_text).is_equal("Derive design…\nDerive it.\n" + Ribbon.no_project_text())
	ribbon.set_project_open(true)
	assert_str(ribbon.button(Ribbon.CMD_EDIT_DESIGN).tooltip_text).is_equal("Derive design…\nDerive it.")


func test_a_group_of_controls_takes_no_press_without_a_project() -> void:
	var ribbon := _ribbon()
	var group := HBoxContainer.new()
	var press := Button.new()
	group.add_child(press)
	ribbon.set_project_open(false)
	ribbon.add_group(Ribbon.SYSTEMS_GROUP, Ribbon.TAB_MODEL, group)
	assert_int(group.mouse_behavior_recursive).is_equal(Control.MOUSE_BEHAVIOR_DISABLED)
	assert_str((group.get_parent() as Control).tooltip_text).is_equal(Ribbon.no_project_text())
	ribbon.set_project_open(true)
	assert_int(group.mouse_behavior_recursive).is_equal(Control.MOUSE_BEHAVIOR_INHERITED)
	assert_bool(press.disabled).is_false()


# --- where am I ----------------------------------------------------------------------------------------------

func test_a_place_is_two_numbers_and_positive_krovak_values_are_west_and_south() -> void:
	assert_dict(NewProjectDialog.place_of("", " ", "EPSG:5514")).is_empty()
	assert_array(NewProjectDialog.place_of("-740 000,5", "−1040000", "EPSG:5514")["place"]).is_equal([-740000.5, -1040000.0])
	assert_array(NewProjectDialog.place_of("740000", "1040000", "EPSG:5514")["place"]).is_equal([-740000.0, -1040000.0])
	assert_array(NewProjectDialog.place_of("460000", "5550000", "EPSG:32633")["place"]).is_equal([460000.0, 5550000.0])
	assert_bool(NewProjectDialog.place_of("740000", "", "EPSG:5514").has("error")).is_true()
	assert_bool(NewProjectDialog.place_of("here", "there", "EPSG:5514").has("error")).is_true()


func test_the_choice_of_a_blank_or_template_start_carries_the_place() -> void:
	var form := {"start": NewProjectDialog.START_BLANK, "crs": "EPSG:5514", "place_e": "-740000", "place_n": "-1040000"}
	assert_array(NewProjectDialog.choice_of(form)["place"]).is_equal([-740000.0, -1040000.0])
	form.merge({"start": NewProjectDialog.START_TEMPLATE, "template": "tram", "place_crs": "EPSG:5514"}, true)
	assert_array(NewProjectDialog.choice_of(form)["place"]).is_equal([-740000.0, -1040000.0])
	form.merge({"start": NewProjectDialog.START_COYPU, "path": "/projects/run.coypu"}, true)
	assert_bool(NewProjectDialog.choice_of(form).has("place")).is_false()
	form.merge({"start": NewProjectDialog.START_BLANK, "place_n": ""}, true)
	assert_bool(NewProjectDialog.choice_of(form).has("error")).is_true()


func test_a_place_from_a_file_is_the_middle_of_its_extent_in_its_crs() -> void:
	var dialog := NewProjectDialog.new()
	add_child(dialog)
	auto_free(dialog)
	dialog.requester = _request
	dialog.crs_picker().set_code("EPSG:5514")
	dialog.select_start(NewProjectDialog.START_BLANK)
	_replies["import.inspect"] = _ok({"extent": [460000.0, 5550000.0, 462000.0, 5551000.0], "declared_crs": "EPSG:32633"})
	await dialog.take_place_from("/projects/terrain.tif")
	assert_str(dialog.place_fields()[0].text).is_equal("461000")
	assert_str(dialog.place_fields()[1].text).is_equal("5550500")
	assert_str(dialog.crs_picker().code()).is_equal("EPSG:32633")
	_replies["import.inspect"] = _ok({"extent": null})
	await dialog.take_place_from("/projects/other.csv")
	assert_str(dialog.error_text()).is_equal("The file does not say where it lies.")


# --- drawing -------------------------------------------------------------------------------------------------

func _drawing() -> Dictionary:
	var world := SubViewport.new()
	world.size = _SIZE
	world.own_world_3d = true
	add_child(world)
	auto_free(world)
	var camera := Camera3D.new()
	world.add_child(camera)
	camera.position = Vector3(0.0, 100.0, 0.0)
	camera.rotation_degrees = Vector3(-90.0, 0.0, 0.0)
	camera.current = true
	var handles := PiHandles.new()
	handles.set_camera_source(func() -> Camera3D: return camera)
	world.add_child(handles)
	var tool := DrawDesignTool.new()
	world.add_child(tool)
	tool.setup(handles, _request)
	var readout := DrawReadout.new()
	readout.setup(tool, world, _request)
	add_child(readout)
	auto_free(readout)
	return {"tool": tool, "readout": readout}


func test_the_pointer_shows_the_length_and_the_radius_that_fits_and_marks_the_pi_that_does_not() -> void:
	Origin.set_base_point(-740000.0, -1040000.0, 0.0)
	var made := _drawing()
	var tool: DrawDesignTool = made["tool"]
	var readout: DrawReadout = made["readout"]
	tool.begin("Design 1")
	readout.begin()
	assert_str(readout.card().readout_text()).is_equal("Click the start point.")
	assert_str(readout.card().issue_text()).is_empty()
	tool.place_at(_CENTRE)
	tool.place_at(_CENTRE + Vector2(60.0, 0.0))
	_replies["design.fit_points"] = _ok({"radius_m": 1000.0, "length_m": 412.4, "feasible": false,
		"pis": [{"index": 1, "radius_m": 1000.0, "fits_m": 380.0, "ok": false}]})
	tool.pointer_moved.emit(_CENTRE + Vector2(60.0, 50.0))
	await await_idle_frame()
	await await_idle_frame()
	var asked: Array = _sent[-1]["params"]["points"]
	assert_int(asked.size()).append_failure_message("the two points and the pointer").is_equal(3)
	assert_str(readout.card().readout_text()).is_equal("Length 412 m\nPI 1: R %s, up to 380 m fits" % Fmt.length_m(1000.0, 0))
	assert_str(readout.card().issue_text()).is_equal("PI 1: R %s does not fit" % Fmt.length_m(1000.0, 0))
	assert_array(tool.bad()).is_equal([1])
	_replies["design.fit_points"] = _ok({"radius_m": 1000.0, "length_m": 2412.0, "feasible": true,
		"pis": [{"index": 1, "radius_m": 1000.0, "fits_m": 1200.0, "ok": true}]})
	tool.pointer_moved.emit(_CENTRE + Vector2(60.0, 250.0))
	await await_idle_frame()
	await await_idle_frame()
	assert_array(tool.bad()).is_empty()
	assert_str(readout.card().issue_text()).is_empty()


func test_the_first_drawing_of_a_project_with_no_place_warns_once() -> void:
	var made := _drawing()
	var tool: DrawDesignTool = made["tool"]
	var readout: DrawReadout = made["readout"]
	tool.begin("Design 1")
	readout.begin()
	assert_str(readout.card().issue_text()).is_equal(DrawReadout.no_place_text())
	tool.cancel()
	assert_bool(readout.card().visible).is_false()
	tool.begin("Design 1")
	readout.begin()
	assert_str(readout.card().issue_text()).is_empty()


func test_a_refusal_marks_every_pi_it_names_until_a_point_changes() -> void:
	var tool: DrawDesignTool = _drawing()["tool"]
	tool.begin("Design 1")
	for offset: Vector2 in [Vector2.ZERO, Vector2(60.0, 0.0), Vector2(60.0, 60.0), Vector2(120.0, 60.0)]:
		tool.place_at(_CENTRE + offset)
	_replies["design.create_from_points"] = _refused({"code": "E_BAD_PARAMS", "message": "both", "refs": [
		{"key": "design.draw_radius", "args": {"pi": 1, "radius": 1000.0, "fits": 25.0}, "message": "PI 1: no"},
		{"key": "design.draw_radius", "args": {"pi": 2, "radius": 1000.0, "fits": 25.0}, "message": "PI 2: no"}]})
	await tool.finish()
	assert_array(tool.bad()).is_equal([1, 2])
	tool.remove_last()
	assert_array(tool.bad()).is_empty()


# --- the section a corridor needs ----------------------------------------------------------------------------

func test_the_offer_adds_one_region_over_the_whole_design_and_the_build_follows() -> void:
	var offer := AddRegionOffer.new()
	add_child(offer)
	auto_free(offer)
	offer.setup(_request)
	var heard := {"design": ""}
	offer.added.connect(func(id: String) -> void: heard["design"] = id)
	_replies["section.list"] = _ok({"sections": [
		{"name": "Rail section", "mode": "heavy_rail", "section_ref": "a"}, {"name": "Tram section", "mode": "light_rail_tram", "section_ref": "b"},
		{"name": "Broken", "mode": "light_rail_tram", "section_ref": null}]})
	_replies["section.assign"] = _ok({"regions": []})
	await offer.offer(_DESIGN, "Main street has no section yet.")
	assert_str(offer.sentence_text()).is_equal("Main street has no section yet.")
	assert_int(offer.section_choice().item_count).is_equal(1)
	assert_str(offer.section_choice().get_item_text(0)).is_equal("Tram section")
	await offer.accept()
	var region: Dictionary = _sent[-1]["params"]["regions"][0]
	assert_str(String(region["section_ref"])).is_equal("b")
	assert_float(float(region["station_to"])).append_failure_message("rounded, it can lie past the end").is_equal_approx(287.1234567, 1e-9)
	assert_str(String(heard["design"])).is_equal(_DESIGN)
	assert_bool(offer.visible).is_false()


# --- a vehicle for the line ----------------------------------------------------------------------------------

func _vehicle(key: String, title: String, mode: String, runs := true) -> Dictionary:
	return {"key": key, "name": title, "mode": mode, "dynamics": {"mass_t": 20.0} if runs else null}


func test_the_compute_dialog_adds_a_vehicle_of_the_catalogue_and_chooses_it() -> void:
	var dialog := RunComputeDialog.new()
	add_child(dialog)
	auto_free(dialog)
	dialog.setup(RunCompute.new())
	var project: Array = []
	dialog.requester = func(id: String) -> Dictionary:
		return {"alignment_id": id, "tiers": ["I150"], "patterns": ["Os"], "active_pattern": "Os", "design_tier": "I150", "cells": [],
			"vehicles": project.duplicate()}
	dialog.catalogue_reader = func() -> Array: return [
		_vehicle("bus", "Bus", "road_service", false), _vehicle("unit", "Electric unit", "heavy_rail"), _vehicle("tram", "Small tram", "light_rail_tram")]
	dialog.vehicle_maker = func(key: String) -> Variant:
		var id := "t-%s" % key
		project.append({"trainset_id": id, "name": key, "source": "catalogue", "vehicle_index": null, "permitted_tiers": ["I150"]})
		return {"trainset_id": id}
	await dialog.open_for(_DESIGN)
	assert_str(dialog.count_line()).contains("Add vehicle…")
	var popup := dialog.add_vehicle_button().get_popup()
	assert_bool(dialog.add_vehicle_button().disabled).is_false()
	assert_int(popup.item_count).append_failure_message("a vehicle with no running data is not offered").is_equal(2)
	assert_str(popup.get_item_text(0)).append_failure_message("the design's mode comes first").is_equal("Small tram · Tram")
	assert_str(popup.get_item_text(1)).is_equal("Electric unit · Heavy rail")
	await dialog.add_vehicle("tram")
	assert_array(dialog.collect_form()["vehicle_ids"]).is_equal(["t-tram"])
	assert_bool(dialog.get_ok_button().disabled).is_false()
	dialog.choose_all_vehicles(false)
	await dialog.add_vehicle("unit")
	assert_array(dialog.collect_form()["vehicle_ids"]).append_failure_message("the choice made before stays").is_equal(["t-unit"])
	dialog.vehicle_maker = func(_key: String) -> Variant: return null
	await dialog.add_vehicle("tram")
	assert_str(dialog.error_text()).is_equal("The vehicle could not be added.")
