extends GdUnitTestSuite
## The Model tab split by task (T-289, F443): the library, the snapping and IFC stay on Model, the cables and the systems are on Equip. In
## the labelled ribbon at 1280 px no group of either folds into a menu, in English and in Czech. The client ships no Czech catalogue yet,
## so the test brings the Czech labels of these groups itself.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const CZECH := {
	"Home": "Domů", "Construct": "Konstrukce", "Review": "Kontrola", "Junctions": "Kolejová rozvětvení", "Model": "Model", "Equip": "Vybavení",
	"Animate": "Animace", "Drawings": "Výkresy", "Library": "Knihovna", "Place": "Umístit", "Array": "Řada", "Scatter": "Rozptýlit",
	"Import…": "Importovat…", "Import pack…": "Importovat balíček…", "Label": "Štítek", "Track": "Kolej", "Height": "Výška",
	"Attach": "Připojit", "Snap": "Přichycení", "Draw route": "Nakreslit trasu", "Connect…": "Propojit…", "Scheme": "Schéma",
	"Cable table": "Tabulka kabelů", "Cables": "Kabely", "Systems": "Systémy", "Catenary": "Trakční vedení", "Platform": "Nástupiště",
	"Trolleybus": "Trolejbus", "Signals": "Návěstidla", "Crossing": "Přejezd", "Posts": "Staničníky", "Signs": "Návěsti",
	"Platform furniture": "Vybavení nástupiště",
}

var _locale := ""
var _czech: Translation
var _window := Vector2i.ZERO


func before_test() -> void:
	_locale = TranslationServer.get_locale()
	_window = get_window().size
	_czech = Translation.new()
	_czech.locale = "cs"
	for text: String in CZECH:
		_czech.add_message(text, CZECH[text])
	TranslationServer.add_translation(_czech)


func after_test() -> void:
	TranslationServer.set_locale(_locale)
	TranslationServer.remove_translation(_czech)
	get_window().size = _window


func _rules() -> Array:
	var rules: Array = []
	for kind: String in SystemsText.KINDS:
		rules.append({"kind": kind, "name": kind, "ref": kind.sha256_text(), "sha256": kind.sha256_text(), "available": true})
	return rules


func _ribbon(width: int) -> Ribbon:
	get_window().size = Vector2i(width, 800)
	var host := Control.new()
	host.size = Vector2(width, 800.0)
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	# The addons' own editors place their groups, as in the app.
	var world := SubViewport.new()
	host.add_child(world)
	var library := LibraryEditor.new()
	host.add_child(library)
	library.setup(null, world, null)
	var systems := SystemsEditor.new()
	host.add_child(systems)
	systems.setup(null, world, shell, library)
	var cables := CableEditor.new()
	host.add_child(cables)
	cables.setup(null, world, shell)
	(shell.ribbon().added_group(Ribbon.SYSTEMS_GROUP) as SystemsGroup).set_rules(_rules())
	shell.apply_preset(&"engineering")
	await get_tree().process_frame
	await get_tree().process_frame
	return shell.ribbon()


func test_no_group_folds_into_a_menu_at_1280_px_in_english_and_in_czech() -> void:
	for language: String in ["en", "cs"]:
		TranslationServer.set_locale(language)
		var ribbon := await _ribbon(1280)
		assert_str(Ribbon.tab_title(Ribbon.TAB_EQUIP)).is_equal("Equip" if language == "en" else "Vybavení")
		assert_str(ribbon.button(Ribbon.CMD_PLACE).text).is_equal("Place" if language == "en" else "Umístit")
		assert_array(ribbon.groups_of(Ribbon.TAB_MODEL)).is_equal([Ribbon.LIBRARY_GROUP, Ribbon.SNAP_GROUP, Ribbon.IFC_GROUP])
		assert_array(ribbon.groups_of(Ribbon.TAB_EQUIP)).is_equal([Ribbon.CABLES_GROUP, Ribbon.SYSTEMS_GROUP])
		for tab: StringName in [Ribbon.TAB_MODEL, Ribbon.TAB_EQUIP]:
			ribbon.set_active_tab(tab)
			await get_tree().process_frame
			await get_tree().process_frame
			var width := ribbon.get_combined_minimum_size().x
			print("T-289 the %s tab in %s at 1280 px: %.0f px" % [tab, language, width])
			assert_float(width).append_failure_message("%s in %s" % [tab, language]).is_less_equal(1280.0 - Ribbon.FIT_SPARE_PX)
		for group: StringName in [Ribbon.CABLES_GROUP, Ribbon.SYSTEMS_GROUP]:
			assert_bool(bool(ribbon.added_group(group).call(&"is_compact"))).append_failure_message("%s folds in %s" % [group, language]).is_false()


## A ribbon without the addons has no empty Equip tab; the tab comes with its first group, in the tab strip and in the compact menu.
func test_the_equip_tab_shows_once_it_holds_a_group() -> void:
	TranslationServer.set_locale("en")
	var ribbon: Ribbon = auto_free(Ribbon.new())
	add_child(ribbon)
	assert_array(ribbon.tab_ids()).not_contains([Ribbon.TAB_EQUIP])
	assert_bool(ribbon.tab_button(Ribbon.TAB_EQUIP).visible).is_false()
	ribbon.add_group(Ribbon.CABLES_GROUP, Ribbon.TAB_EQUIP, CablesGroup.new())
	var ids := ribbon.tab_ids()
	assert_int(ids.find(Ribbon.TAB_EQUIP)).is_equal(ids.find(Ribbon.TAB_MODEL) + 1)
	assert_bool(ribbon.tab_button(Ribbon.TAB_EQUIP).visible).is_true()
	ribbon.set_compact(true)
	var popup := ribbon.tab_menu().get_popup()
	var titles: Array = range(popup.item_count).map(func(index: int) -> String: return popup.get_item_text(index))
	assert_array(titles).contains(["Equip"])
