extends GdUnitTestSuite
## The interface's language (T-307): the choice in the Settings dialog, its place in the user's file, the start that takes it, and the
## Czech catalogue as the engine reads it.

const _PATH := "user://t307_settings.cfg"


func after_test() -> void:
	DirAccess.remove_absolute(ProjectSettings.globalize_path(_PATH))
	UserSettings._language_applied = false
	UserSettings._started_language = UserSettings.LANGUAGE_SYSTEM
	TranslationServer.set_locale("en")


func test_the_language_is_the_systems_until_chosen_and_survives_a_reload() -> void:
	var settings := UserSettings.new(_PATH)
	assert_str(settings.language()).is_equal("system")
	settings.set_language("cs")
	settings.set_language("tlh")
	assert_str(settings.language()).is_equal("cs")
	assert_bool(settings.save()).is_true()
	assert_str(UserSettings.new(_PATH).language()).is_equal("cs")


func test_an_unknown_language_in_the_file_is_ignored() -> void:
	var file := FileAccess.open(_PATH, FileAccess.WRITE)
	file.store_string("[interface]\nlanguage=\"xx\"\n")
	file.close()
	assert_str(UserSettings.new(_PATH).language()).is_equal("system")


func test_the_start_takes_the_kept_language_once() -> void:
	var settings := UserSettings.new()
	settings.set_language("cs")
	settings.apply_language()
	assert_str(TranslationServer.get_locale()).is_equal("cs")
	settings.set_language("en")
	settings.apply_language()
	assert_str(TranslationServer.get_locale()).is_equal("cs")
	assert_str(UserSettings.started_language()).is_equal("cs")


func test_the_systems_language_leaves_the_engines_choice() -> void:
	TranslationServer.set_locale("cs")
	UserSettings.new().apply_language()
	assert_str(TranslationServer.get_locale()).is_equal("cs")


func _show_language(rows: LookRows, code: StringName) -> void:
	rows.show_values({LookRows.LANGUAGE: code, LookRows.THEME: &"light", LookRows.ACCENT: &"blue", LookRows.CHARTS: &"calm",
		LookRows.PANELS: UiPreset.ENGINEERING}, &"light", 1.0)


func test_the_rows_offer_each_language_and_say_when_it_needs_a_restart() -> void:
	var rows: LookRows = auto_free(LookRows.new())
	add_child(rows)
	var names := {&"system": "As the system", &"en": "English", &"cs": "Čeština", &"de": "Deutsch"}
	var sent: Array[StringName] = []
	rows.chosen.connect(func(what: StringName, id: StringName) -> void:
		assert_str(String(what)).is_equal("language")
		sent.append(id))
	for code: StringName in names:
		assert_str(rows.segment(LookRows.LANGUAGE, code).text).is_equal(names[code])
		rows.segment(LookRows.LANGUAGE, code).pressed.emit()
	assert_array(sent).is_equal(names.keys())
	_show_language(rows, &"system")
	assert_str(rows.language_note().text).is_equal("A change of the language shows after the next start.")
	_show_language(rows, &"cs")
	assert_str(rows.language_note().text).is_equal("Close COYPU Builder and start it again to change the language.")
	_show_language(rows, &"de")
	assert_str(rows.language_note().text).ends_with("\nIn German, the library's names, the reports, the drawings and the manual are in English.")


func test_the_catalogue_gives_czech_texts_contexts_and_three_plural_forms() -> void:
	TranslationServer.set_locale("cs_CZ")
	assert_str(tr("Save")).is_equal("Uložit")
	assert_str(tr("New", "variant")).is_equal("Nová")
	assert_str(tr("New")).is_equal("Nový")
	assert_str(tr("Cut", "earthworks")).is_equal("Zářez")
	var forms: Array[String] = []
	for count: int in [1, 2, 4, 5, 0, 22]:
		forms.append(tr_n("%s object", "%s objects", count) % count)
	assert_array(forms).is_equal(["1 objekt", "2 objekty", "4 objekty", "5 objektů", "0 objektů", "22 objektů"])


func test_the_engines_own_controls_are_czech() -> void:
	TranslationServer.set_locale("cs")
	# Asked through a callable: the engine's texts are no entries of the client's template.
	var translated := Callable(TranslationServer, "translate")
	assert_str(translated.call("Cut")).is_equal("Vyjmout")
	assert_str(translated.call("Create Folder")).is_equal("Vytvořit složku")


## T-356: "As the system" on a German system says it too.
func test_the_note_on_what_german_leaves_english_shows_for_a_german_system() -> void:
	TranslationServer.set_locale("de_DE")
	var rows: LookRows = auto_free(LookRows.new())
	add_child(rows)
	_show_language(rows, &"system")
	assert_str(rows.language_note().text).contains(tr("In German, the library's names, the reports, the drawings and the manual are in English."))


## T-356.
func test_german_has_contexts_two_plural_forms_and_the_engines_own_controls() -> void:
	TranslationServer.set_locale("de_AT")
	assert_str(tr("Save")).is_equal("Speichern")
	assert_str(tr("Open")).is_equal("Öffnen")
	assert_str(tr("Open", "review topic status")).is_equal("Offen")
	var forms: Array[String] = []
	for count: int in [1, 2, 0]:
		forms.append(tr_n("%s object", "%s objects", count) % count)
	assert_array(forms).is_equal(["1 Objekt", "2 Objekte", "0 Objekte"])
	assert_str(Callable(TranslationServer, "translate").call("Create Folder")).is_equal("Ordner erstellen")


func test_a_decimal_comma_is_read_where_a_number_is_typed() -> void:
	assert_str(ObjectHeightDialog.height_error("12,5")).is_empty()
	assert_float(NumberField.plain(" 12,5 ").to_float()).is_equal_approx(12.5, 1e-9)


## T-358: the backend's messages, with a count, a word of the backend and a value's own text.
func test_the_backends_messages_are_german() -> void:
	TranslationServer.set_locale("de")
	assert_str(Messages.text("step.object.move", {"count": 1}, "")).is_equal("1 Objekt verschieben")
	assert_str(Messages.text("step.object.move", {"count": 3}, "")).is_equal("3 Objekte verschieben")
	assert_str(Messages.text("step.generator.create", {"kind": "array", "ref": "item/bench"}, "")).is_equal("Reihe erstellen: item/bench")
	assert_str(Messages.text("vector.features_skipped", {"count": 2, "reason": "has no geometry"}, "")).is_equal("2 Objekte ausgelassen: ohne Geometrie")
