class_name MeasureRulesCapture
extends RefCounted
## The capture of the measuring rules (T-322, scenario key `measure_rules`): the design derived from the first import gets a copy of the
## built-in single-track section whose fill has two zones, its corridor is built, a slope in fill is picked, and the Inspector's Volumes
## is pictured, then the Quantities panel with the rules' line, then the dialog **Measuring rules…** by either answer. It checks the
## range, that the zones sum to the fill as shown, and that both volumes stand in the dialog.

const CHECK := "measure_rules"
const SECTION := "heavy_rail_ballasted_single"
const REGION_M := 400.0
const ZONES := "    zones:\n      - {code: capping, depth: 0.5 m, title: \"%s\", material: \"%s\"}\n      - {code: core, title: \"%s\", material: \"%s\"}\n"

var _driver: Node
var _main: Node
var _shell: UiShell
var _design := ""
var _table: AlignmentTable


func _init(driver: Node, main: Node, shell: UiShell) -> void:
	_driver = driver
	_main = main
	_shell = shell


## Coroutine. Runs the block `{distance_m}`.
func run(block: Dictionary) -> void:
	_design = await _driver._derive_first_import(_main.alignment_editor())
	_table = await Session.fetch_alignment_table(_design, 1.0) if not _design.is_empty() else null
	if _table == null:
		_fail("no imported alignment could be derived into a design")
		return
	var station := await _build()
	if is_nan(station):
		return
	_shell.apply_preset(UiPreset.ENGINEERING)
	_shell.set_chrome_visible(true)
	_shell.ribbon().set_active_tab(Ribbon.TAB_REVIEW)
	await _picture_volumes(station, float(block["distance_m"]))
	await _picture_rules()


## Coroutine. The section with its zones, over the regions of the design, and the corridor: a station whose left side is in fill, or NaN.
func _build() -> float:
	var section := ""
	for row: Dictionary in (await _ask("section.list", {})).get("sections", []):
		if String(row.get("name", "")) == SECTION:
			section = String(row.get("section_ref", ""))
	var text := String((await _ask("section.get_text", {"section_ref": section})).get("text", ""))
	var rule := "    berm_width: berm_width\n"
	if not text.contains(rule):
		_fail("the built-in section has no fill rule to give zones to")
		return NAN
	var czech := TranslationServer.get_locale().begins_with("cs")
	var words := ["Aktivní zóna", "štěrkodrť", "Jádro násypu", "vhodná zemina"] if czech else ["Capping layer", "crushed rock", "Core", "suitable soil"]
	var from := _table.station_start()
	var regions: Array = []
	while from < _table.station_end() - 1.0:
		var to := from + REGION_M if from + 2.0 * REGION_M < _table.station_end() else _table.station_end()
		regions.append({"station_from": from, "station_to": to, "section_ref": section, "bindings": {}})
		from = to
	await _ask("section.assign", {"design_id": _design, "regions": regions})
	var copy := String((await _ask("section.duplicate", {"section_ref": section, "design_id": _design})).get("section_ref", ""))
	await _ask("section.replace_text", {"section_ref": copy, "text": text.replace(rule, rule + ZONES % words)})
	var corridor: CorridorEditor = _main.corridor_editor()
	var built: IpcEnvelope = await corridor.build(_design)
	if built == null or built.type != "res":
		_fail("the corridor was not built")
		return NAN
	var probe := _table.station_start() + 150.0
	while probe < _table.station_end():
		var reply: IpcEnvelope = await Backend.request("corridor.section", {"design_id": _design, "station": probe})
		if reply.type == "res" and reply.result.get("daylight_kind", []) == ["fill", "fill"]:
			return probe
		probe += REGION_M / 4.0
	_fail("no station has both sides in fill")
	return NAN


## Coroutine. The left slope is picked from above, and the Inspector is scrolled to its Volumes.
func _picture_volumes(station: float, distance_m: float) -> void:
	var corridor: CorridorEditor = _main.corridor_editor()
	var reply: IpcEnvelope = await Backend.request("corridor.section", {"design_id": _design, "station": station})
	var link := CrossSectionView.link_for(reply.result, "slope", 1, NAN)
	var offset := float(CrossSectionView.link_of(reply.result, link)["offset"]) if link >= 0 else 0.0
	var along := _table.position_at(station + 1.0) - _table.position_at(station - 1.0)
	along = Vector3(along.x, 0.0, along.z).normalized()
	var left := Vector3(along.z, 0.0, -along.x)
	var manager: CameraManager = _main.camera_manager()
	manager.set_mode(CameraManager.Mode.ORBIT)
	manager.fly_to(_table.position64_at(station), _shell.framing_offset_px())
	var looking := (-left + along * 0.6).normalized()
	(manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera).set_view(atan2(looking.x, looking.z), 0.5, distance_m)
	if not await _driver._await_still_camera(manager.active_camera()):
		_fail("the camera did not come to rest")
	var above := Origin.local_of(_table.position64_at(station)) + left * offset + Vector3(0.0, 300.0, 0.0)
	var picked := corridor.pick(above, Vector3.DOWN)
	if picked.is_empty():
		_fail("the ray at %.1f m met no corridor surface" % station)
		return
	(picked["select"] as Callable).call()
	var editor: QuantitiesEditor = _main.quantities_editor()
	EventBus.station_hovered.emit(_design, station, &"view")
	var shown := func() -> bool: return editor.solids_section() != null and editor.solids_section().rows().get_child_count() > 0 \
			and corridor.corridor_section() != null and corridor.corridor_section().load_count() > 0
	# The Inspector is built again after the pick, so what it shows is asked twice.
	for _time in 2:
		if not await _driver._wait_until(shown, 20.0):
			_fail("the Inspector shows no volumes")
			return
		await _driver.get_tree().create_timer(2.0 * SolidsInspectorSection.QUIET_SEC).timeout
	var section := editor.solids_section()
	_scroll_to(section)
	await _driver._frames(10)
	var solids: Array = section.reply().get("solids", [])
	var fill := 0.0
	var zones := 0.0
	for solid: Dictionary in solids:
		var volume := float((solid["measure"] as Dictionary)["volume_m3"])
		fill += volume if String(solid["kind"]) == "fill" else 0.0
		zones += volume if String(solid["kind"]) == "fill_zone" else 0.0
	_driver._record_check(CHECK, "measure_rules_volumes", fill > 0.0 and is_equal_approx(fill, zones)
		and is_equal_approx(section.to_field().value() - section.from_field().value(), REGION_M),
		{"fill": fill, "zones": zones, "from": section.from_field().value(), "to": section.to_field().value(), "solids": solids.size()})
	await _driver._shot_png("measure_rules_volumes", CHECK)


## Coroutine. The panel with the rules' line, and the dialog by the project's answers and by the other ones.
func _picture_rules() -> void:
	var editor: QuantitiesEditor = _main.quantities_editor()
	var computed: IpcEnvelope = await editor.compute()
	if computed == null or computed.type != "res":
		_fail("the quantities were not computed")
		return
	await _driver._frames(20)
	_driver._record_check(CHECK, "measure_rules_panel", editor.panel().rules_label().is_visible_in_tree(), {"text": editor.panel().rules_label().text})
	await _driver._shot_png("measure_rules_panel", CHECK)
	var dialog := editor.rules_dialog()
	await editor.open_rules()
	await _driver._frames(20)
	var amounts := []
	for rule: String in MeasureRules.VALUES:
		for value: String in MeasureRules.VALUES[rule]:
			amounts.append(dialog.amount_label(value).text)
	_driver._record_check(CHECK, "measure_rules_dialog", dialog.visible and not amounts.has("–"), {"amounts": amounts, "size": [dialog.size.x, dialog.size.y]})
	await _driver._shot_png("measure_rules_dialog", CHECK)
	dialog.box(MeasureRules.STRIPPED).button_pressed = true
	dialog.box(MeasureRules.DEDUCTED).button_pressed = true
	await _driver._frames(10)
	await _driver._shot_png("measure_rules_dialog_other", CHECK)
	await dialog.apply()
	await _driver._wait_until(func() -> bool: return not editor.session().is_computing() and not editor.session().is_stale(), 60.0)
	await _driver._frames(20)
	_driver._record_check(CHECK, "measure_rules_applied", editor.panel().rules_label().tooltip_text.contains(MeasureRules.sentence(MeasureRules.STRIPPED)),
		{"text": editor.panel().rules_label().text})
	await _driver._shot_png("measure_rules_applied", CHECK)


func _scroll_to(control: Control) -> void:
	var parent := control.get_parent()
	while parent != null:
		if parent is ScrollContainer:
			(parent as ScrollContainer).scroll_vertical = int(control.global_position.y - (parent as ScrollContainer).global_position.y) + (parent as ScrollContainer).scroll_vertical
			return
		parent = parent.get_parent()


func _ask(method: String, params: Dictionary) -> Dictionary:
	var reply: IpcEnvelope = await Backend.request(method, params)
	if reply == null or reply.type != "res":
		_fail("%s was refused: %s" % [method, "" if reply == null else Messages.of_error(reply.error)])
		return {}
	return reply.result


func _fail(text: String) -> void:
	_driver._errors.append("%s: %s" % [CHECK, text])
