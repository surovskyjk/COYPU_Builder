extends GdUnitTestSuite
## The titles of the library's items (T-289, F428): the interface's language on the rows, the placement card, the Inspector's header and
## the name an issue gives an object; the name with spaces without one; a search in both languages; two lines at most on a tile.

const LAMP := "a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1"
const OWN := "b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2"
const PACKED := "c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3"

var _locale := ""


func before_test() -> void:
	_locale = TranslationServer.get_locale()
	TranslationServer.set_locale("en")


func after_test() -> void:
	TranslationServer.set_locale(_locale)


func _entries() -> Array:
	return [
		{
			"name": "platform_lamp_double", "kind": "equipment", "sha256": LAMP, "licence": "CC0-1.0", "modes": ["heavy_rail"], "source": "builtin",
			"title": {"en": "Platform lamp, two arms", "cs": "Osvětlovací stožár nástupiště, dvě ramena"}, "pack": "", "parameters": [],
		},
		{"name": "my_own_post", "kind": "equipment", "sha256": OWN, "licence": "CC0-1.0", "modes": [], "source": "project", "title": null, "pack": ""},
		{
			"name": "cz_whistle_post", "kind": "equipment", "sha256": PACKED, "licence": "CC0-1.0", "modes": [], "source": "project",
			"title": {"en": "Whistle post", "cs": "Výstražný kolík"}, "pack": "cz_rail",
		},
	]


func _panel(width: float) -> LibraryPanel:
	var catalogue := LibraryCatalogue.new(UserSettings.new())
	catalogue.set_entries(_entries())
	var panel: LibraryPanel = auto_free(LibraryPanel.new())
	add_child(panel)
	panel.size = Vector2(width, 600.0)
	panel.bind(catalogue)
	await get_tree().process_frame
	await get_tree().process_frame
	return panel


func test_a_row_shows_the_title_in_the_interface_s_language() -> void:
	var panel := await _panel(600.0)
	assert_str(panel.row(LAMP).get_text(0)).is_equal("Platform lamp, two arms\nCC0-1.0")
	assert_str(panel.row(OWN).get_text(0)).is_equal("My own post\nCC0-1.0")
	assert_array(panel.rows()).contains_exactly([OWN, LAMP, PACKED])
	TranslationServer.set_locale("cs")
	await get_tree().process_frame
	assert_str(panel.row(LAMP).get_text(0)).is_equal("Osvětlovací stožár nástupiště, dvě ramena\nCC0-1.0")
	assert_str(panel.row(OWN).get_text(0)).is_equal("My own post\nCC0-1.0")
	assert_array(panel.rows()).contains_exactly([OWN, LAMP, PACKED])


func test_the_tooltip_holds_the_full_title_the_name_and_the_pack() -> void:
	var panel := await _panel(180.0)
	TranslationServer.set_locale("cs")
	await get_tree().process_frame
	var tip := panel.row(LAMP).get_tooltip_text(0)
	assert_str(tip).contains("Osvětlovací stožár nástupiště, dvě ramena").contains("platform_lamp_double").contains("vestavěný katalog")
	assert_str(panel.row(PACKED).get_tooltip_text(0)).contains("Balíček: cz_rail").contains("cz_whistle_post")
	assert_str(panel.row(OWN).get_tooltip_text(0)).contains("vlastní položka projektu")


func test_the_search_finds_both_titles_and_the_name() -> void:
	var panel := await _panel(300.0)
	for words: String in ["osvetlovaci stozar", "TWO arms", "platform_lamp", "dvě lamp"]:
		panel.catalogue().set_search(words)
		assert_array(panel.rows()).append_failure_message(words).contains_exactly([LAMP])


## A narrow dock breaks a long title once and cuts the second line with an ellipsis; a wider one shows it whole again.
func test_a_tile_shows_two_lines_of_the_title_before_an_ellipsis() -> void:
	TranslationServer.set_locale("cs")
	var panel := await _panel(240.0)
	var lines := panel.row(LAMP).get_text(0).split("\n")
	assert_int(lines.size()).is_equal(3)
	assert_str(lines[0]).starts_with("Osvětlovací")
	assert_str(lines[1]).ends_with("…")
	assert_str(panel.licence_text(LAMP)).is_equal("CC0-1.0")
	panel.size.x = 700.0
	await get_tree().process_frame
	await get_tree().process_frame
	assert_str(panel.row(LAMP).get_text(0)).is_equal("Osvětlovací stožár nástupiště, dvě ramena\nCC0-1.0")
	var font := panel.tree().get_theme_font(&"font")
	assert_str(ItemTitle.two_lines("Nejneobhospodařovávatelnější", font, 14, 60.0)).ends_with("…").not_contains("\n")
	assert_str(ItemTitle.two_lines("Lípa", font, 14, 60.0)).is_equal("Lípa")


func test_an_object_is_called_by_its_own_name_or_its_item_s_title() -> void:
	var entry: Dictionary = _entries()[0]
	assert_str(ItemTitle.of_object({"name": "platform_lamp_double"}, entry)).is_equal("Platform lamp, two arms")
	assert_str(ItemTitle.of_object({"name": ""}, entry)).is_equal("Platform lamp, two arms")
	assert_str(ItemTitle.of_object({"name": "Lamp 7"}, entry)).is_equal("Lamp 7")
	assert_str(ItemTitle.of_object({"name": "gone_item"}, {})).is_equal("gone_item")
	TranslationServer.set_locale("cs")
	var section: ObjectInspectorSection = auto_free(ObjectInspectorSection.new())
	add_child(section)
	section.show_object({"id": "o1", "name": "platform_lamp_double", "ref": LAMP, "placement": {}, "parameters": {}}, entry)
	var heading := section.find_child("Heading", true, false) as Label
	assert_str(heading.text).is_equal("Osvětlovací stožár nástupiště, dvě ramena")
	assert_str(heading.tooltip_text).is_equal("platform_lamp_double")


func test_the_placement_card_names_the_item_by_its_title() -> void:
	TranslationServer.set_locale("cs")
	var entry: Dictionary = _entries()[2]
	assert_str(LibraryEditor.card_title(LibraryEditor.PLACE, entry)).is_equal("Umístit: Výstražný kolík")
	assert_str(LibraryEditor.card_title(LibraryEditor.ARRAY, entry)).is_equal("Řada: Výstražný kolík")
	assert_str(LibraryEditor.card_title(LibraryEditor.SCATTER, entry)).is_equal("Rozptýlit: Výstražný kolík")
