class_name FullRibbon
extends RefCounted
## The shell with everything the addons bring to its ribbon (T-347), for the tests of what stands where and of what fits.

const SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"


## A shell in a host of `size`, both added to `suite` and freed with it.
static func shell(suite: Node, size: Vector2, locale := "en", project_open := true) -> UiShell:
	TranslationServer.set_locale(locale)
	suite.get_window().size = Vector2i(size)
	var host := Control.new()
	host.size = size
	suite.add_child(host)
	suite.call(&"auto_free", host)
	var made := (load(SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(made)
	await settle(suite)
	fill(made.ribbon())
	made.ribbon().set_project_open(project_open)
	await settle(suite)
	return made


## Adds every group of the addons, each in its widest state.
static func fill(ribbon: Ribbon) -> void:
	var systems := SystemsGroup.new()
	systems.set_rules(SystemsText.KINDS.map(func(kind: String) -> Dictionary:
		return {"kind": kind, "name": kind, "ref": kind.sha256_text(), "sha256": kind.sha256_text(), "available": true}))
	systems.set_outdated([{"name": "Signals", "outdated": ["track"]}])
	ribbon.add_group(Ribbon.SYSTEMS_GROUP, systems)
	ribbon.add_group(Ribbon.CABLES_GROUP, CablesGroup.new())
	ribbon.add_group(Ribbon.DRAINAGE_GROUP, DrainageGroup.new())
	var topics := ReviewGroup.new()
	topics.set_open_count(1234)
	ribbon.add_group(Ribbon.REVIEW_TOPICS_GROUP, topics)
	ribbon.add_group(Ribbon.QUANTITIES_GROUP, QuantitiesGroup.new())
	ribbon.add_group(Ribbon.RUNS_GROUP, LiveryMenu.new())
	ribbon.add_group(Ribbon.XR_GROUP, XrRibbonGroup.new())
	var families := FamilyPicker.new()
	families.set_families([
		{"name": "heavy_rail_turnout_r190_1in7_5", "kind": "turnout", "mode": "heavy_rail", "sha256": "e".repeat(64), "radius_m": 190.0, "crossing_ratio": 7.5},
		{"name": "heavy_rail_double_slip_1in9_r190", "kind": "double_slip", "mode": "heavy_rail", "sha256": "d".repeat(64), "radius_m": 190.0,
			"crossing_ratio": 9.0},
	])
	ribbon.add_group(Ribbon.JUNCTION_FAMILY_GROUP, families)


static func settle(suite: Node) -> void:
	for _i in 3:
		await suite.get_tree().process_frame


## The names in a menu, as the user reads them when it opens. A line without a heading is "-".
static func names(menu: RibbonMenu) -> Array[String]:
	menu.fill()
	var popup := menu.get_popup()
	var out: Array[String] = []
	for index in popup.item_count:
		out.append(popup.get_item_text(index) if not popup.get_item_text(index).is_empty() else "-")
	return out


## Chooses the item of `menu` that reads `text`; false when there is none.
static func choose(menu: RibbonMenu, text: String) -> bool:
	var index := names(menu).find(text)
	if index < 0 or menu.get_popup().is_item_disabled(index):
		return false
	menu.get_popup().index_pressed.emit(index)
	return true
