extends GdUnitTestSuite
## T-168 Part B: Messages.text shows the backend's English when a key has no translation, and fills named arguments
## through Fmt, so a count is plain and a float follows the locale's decimal separator.


func after_test() -> void:
	Fmt.set_decimal_separator("")


func test_a_key_without_a_translation_shows_the_backend_english() -> void:
	assert_str(Messages.text("import.no_crs", {}, "The file names no coordinate system.")).is_equal(
		"The file names no coordinate system."
	)


func test_an_empty_key_shows_the_backend_english() -> void:
	assert_str(Messages.text("", {"count": 3}, "Three things.")).is_equal("Three things.")


func test_named_arguments_are_filled_through_fmt() -> void:
	assert_str(Messages.fill("{count} items at {scale} m", {"count": 2140, "scale": 2.5})).is_equal(
		"2140 items at 2.5 m"
	)


func test_a_float_argument_uses_the_locale_decimal_separator() -> void:
	Fmt.set_decimal_separator(",")
	assert_str(Messages.fill("{scale} m", {"scale": 2.5})).is_equal("2,5 m")


func test_a_text_argument_is_shown_as_it_is() -> void:
	assert_str(Messages.fill("The layer {name} is empty.", {"name": "Kralupy line"})).is_equal(
		"The layer Kralupy line is empty."
	)


func test_an_error_without_a_key_shows_its_backend_message() -> void:
	assert_str(Messages.of_error({"code": "E_X", "key": "", "message": "Three things."})).is_equal("Three things.")


func test_an_error_with_a_translated_key_shows_the_template_filled() -> void:
	var catalogue := Translation.new()
	catalogue.locale = "qq"
	catalogue.add_message("demo.count", "{count} pieces")
	TranslationServer.add_translation(catalogue)
	var before := TranslationServer.get_locale()
	TranslationServer.set_locale("qq")
	var shown := Messages.of_error({"code": "E_X", "key": "demo.count", "args": {"count": 3}, "message": "Three pieces."})
	TranslationServer.set_locale(before)
	TranslationServer.remove_translation(catalogue)
	assert_str(shown).is_equal("3 pieces")


func test_an_issue_without_a_key_shows_its_sentence() -> void:
	assert_str(Messages.sentence_of({"element": "VPI", "index": 2, "sentence": "VPI 2 is not after VPI 1"})).is_equal(
		"VPI 2 is not after VPI 1"
	)


## T-184 Part C: a refusal of several errors carries one keyed reference per error. Each reference's text is shown through
## its key, and the texts are joined with "; " in order, instead of the joined English.
func test_a_refusal_with_refs_shows_each_refs_text_through_its_key_joined_in_order() -> void:
	var catalogue := Translation.new()
	catalogue.locale = "qq"
	catalogue.add_message("demo.count", "{count} pieces")
	TranslationServer.add_translation(catalogue)
	var before := TranslationServer.get_locale()
	TranslationServer.set_locale("qq")
	var shown := Messages.of_error({
		"code": "E_BAD_PARAMS",
		"key": "",
		"args": {},
		"message": "Three pieces.; Another one.",
		"refs": [
			{"key": "demo.count", "args": {"count": 3}, "message": "Three pieces."},
			{"key": "", "args": {}, "message": "Another one."},
		],
	})
	TranslationServer.set_locale(before)
	TranslationServer.remove_translation(catalogue)
	assert_str(shown).is_equal("3 pieces; Another one.")


func test_a_refusal_with_refs_and_no_translation_shows_the_refs_english_joined() -> void:
	assert_str(Messages.of_error({
		"code": "E_BAD_PARAMS",
		"key": "",
		"args": {},
		"message": "first; second",
		"refs": [{"key": "demo.first", "args": {}, "message": "first"}, {"key": "", "args": {}, "message": "second"}],
	})).is_equal("first; second")


func test_an_error_without_refs_still_shows_its_own_text() -> void:
	assert_str(Messages.of_error({"code": "E_X", "key": "", "message": "one sentence", "refs": []})).is_equal("one sentence")


## T-315: the fields of the Czech templates. A number takes its format, the comma and the plural form of its noun; a station is
## written in km; a word of the backend is translated; a value is told in words.
func test_a_field_with_a_number_format_shows_the_number_so() -> void:
	Fmt.set_decimal_separator(",")
	var args := {"a": 12.3456, "b": 1500.0, "c": 0.000123456, "d": 2140000, "e": 3}
	assert_str(Messages.fill("{a:.2f} {a:g} {b:g} {c:g} {d:,} {e:.1f} {a}", args)).is_equal(
		"12,35 12,3456 1500 0,000123456 2 140 000 3,0 12,3456"
	)


func test_a_station_field_is_written_in_km_to_the_millimetre_it_has() -> void:
	Fmt.set_decimal_separator(",")
	assert_str(Messages.fill("{s:km}, {t:km}, {u:km}", {"s": 13450.0, "t": 13450.125, "u": "km 1,000"})).is_equal(
		"km 13,450, km 13,450125, km 1,000"
	)


func test_a_plural_field_gives_the_form_of_the_number() -> void:
	var shown := PackedStringArray()
	for count: int in [0, 1, 2, 4, 5, 21, 22]:
		shown.append(Messages.fill("{n} {n|zlom|zlomy|zlomů}", {"n": count}))
	assert_str(", ".join(shown)).is_equal("0 zlomů, 1 zlom, 2 zlomy, 4 zlomy, 5 zlomů, 21 zlomů, 22 zlomů")


func test_a_choice_field_gives_the_text_of_its_value() -> void:
	assert_str(Messages.fill("{end?start=začátek|end=konec}", {"end": "end"})).is_equal("konec")
	assert_str(Messages.fill("{end?start=začátek|end=konec}", {"end": "middle"})).is_equal("middle")


func test_braces_that_are_no_field_and_a_field_without_a_value_stay() -> void:
	assert_str(Messages.fill("[a-z]{1,64} {gone} {here}", {"here": "x"})).is_equal("[a-z]{1,64} {gone} x")


func test_a_message_takes_the_first_template_whose_fields_are_there() -> void:
	var locale := TranslationServer.get_locale()
	TranslationServer.set_locale("cs")
	var key := "placement.unknown_parameter"
	var with_owner := Messages.text(key, {"owner": "bench", "parameter": "w"}, "English")
	var alone := Messages.text(key, {"parameter": "w"}, "English")
	var neither := Messages.text(key, {}, "English")
	TranslationServer.set_locale(locale)
	assert_str(with_owner).is_equal("„bench“ nemá parametr „w“")
	assert_str(alone).is_equal("Parametr „w“ neexistuje")
	assert_str(neither).is_equal("English")


## The whole way in both languages: the backend's error with its key, raw arguments and English.
func test_an_error_reads_in_the_language_of_the_app() -> void:
	var error := {
		"key": "cable.near_track",
		"args": {"form": "trench", "value": 1.5, "limit": 2.0},
		"message": "the trench runs 1.50 m from the track's axis",
	}
	assert_str(Messages.of_error(error)).is_equal("the trench runs 1.50 m from the track's axis")
	var locale := TranslationServer.get_locale()
	TranslationServer.set_locale("cs")
	var czech := Messages.of_error(error)
	TranslationServer.set_locale(locale)
	assert_str(czech).is_equal("Kabelová trasa (výkop) vede 1,50 m od osy koleje, méně než mezních 2,00 m")


func test_a_step_of_the_history_is_named_by_its_key_and_an_older_one_by_its_text() -> void:
	var locale := TranslationServer.get_locale()
	var moved := {"key": "step.object.move", "args": {"count": 3}, "label": "Move 3 object(s)"}
	assert_str(Messages.step_text(moved)).is_equal("Move 3 object(s)")
	TranslationServer.set_locale("cs")
	var shown := Messages.step_text(moved)
	var older := Messages.step_text({"key": "", "args": {}, "label": "Move things"})
	var blocked := Messages.text("history.blocked", {"label": "Import a source", "seq": 4, "keyed": "step.import.run"}, "English")
	TranslationServer.set_locale(locale)
	assert_str(shown).is_equal("Posunout 3 objekty")
	assert_str(older).is_equal("Move things")
	assert_str(blocked).contains("„Importovat zdroj“")


## T-344: a project's warnings are read by their keys; one without a key or without a reference keeps its English.
func test_the_warnings_of_a_project_read_in_the_language_of_the_app() -> void:
	var state := {
		"warnings": ["'line.coypub' was opened for reading", "a plugin's own words", "one more"],
		"warning_refs": [
			{"key": "open.read_only_for_reading", "args": {"name": "line.coypub"}, "message": "'line.coypub' was opened for reading"},
			{"key": "", "args": {}, "message": "a plugin's own words"},
		],
	}
	var locale := TranslationServer.get_locale()
	TranslationServer.set_locale("cs")
	var czech := Messages.warnings_of(state)
	TranslationServer.set_locale(locale)
	assert_str(czech[0]).contains("„line.coypub“ byl otevřen jen pro čtení")
	assert_array(Array(czech.slice(1))).is_equal(["a plugin's own words", "one more"])
	assert_array(Array(Messages.warnings_of({"warnings": ["old backend"]}))).is_equal(["old backend"])
	assert_bool(Messages.warnings_of({}).is_empty()).is_true()
