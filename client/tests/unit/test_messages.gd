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
