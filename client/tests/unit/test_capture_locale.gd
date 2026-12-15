extends GdUnitTestSuite
## T-184 B: the pseudolocale of a capture holds the keyed sentences the capture shows, and a keyed sentence shows through it,
## pseudolocalised and filled through Fmt.

var _installed: Translation = null


func after_test() -> void:
	if _installed != null:
		TranslationServer.remove_translation(_installed)
		_installed = null
	TranslationServer.set_locale("en")


func test_the_catalogue_holds_the_import_warning_and_the_refused_vertical_edit() -> void:
	assert_bool(CaptureLocale.CATALOGUE.has("import.no_crs")).is_true()
	assert_bool(CaptureLocale.CATALOGUE.has("design.vpi_not_after")).is_true()


## T-184 Part C: the capture's two sentences are the keyed warning of two files in different CRSs and the keyed parts of a
## refused edit with several errors, each a reference of its own.
func test_the_catalogue_holds_the_differing_crs_warning_and_the_refused_edit_references() -> void:
	assert_bool(CaptureLocale.CATALOGUE.has("import.crs_differs")).is_true()
	for key in ["design.overlap_start", "design.overlap_end", "design.overlap_between"]:
		assert_bool(CaptureLocale.CATALOGUE.has(key)).append_failure_message(key).is_true()


func test_each_pseudo_template_keeps_its_named_fields_and_no_format_spec() -> void:
	for key: String in CaptureLocale.CATALOGUE:
		var template := String(CaptureLocale.CATALOGUE[key])
		assert_bool(template.begins_with("[")).append_failure_message(key).is_true()
		assert_bool(template.contains(":")).append_failure_message("%s keeps a format spec" % key).is_false()
	assert_bool(String(CaptureLocale.CATALOGUE["design.vpi_not_after"]).contains("{station}")).is_true()


func test_install_sets_the_locale_and_a_keyed_sentence_shows_pseudolocalised_and_filled() -> void:
	var before := TranslationServer.get_locale()
	_installed = CaptureLocale.install()
	assert_str(TranslationServer.get_locale()).is_equal(CaptureLocale.LOCALE)
	var shown := Messages.text("design.vpi_not_after", {"index": 2, "station": 900.0, "previous": 1},
		"VPI 2 at station 900.000 m is not after VPI 1")
	TranslationServer.set_locale(before)
	assert_bool(shown.begins_with("[")).is_true()
	assert_bool(shown.contains("{")).append_failure_message("a field is not filled: %s" % shown).is_false()
	assert_bool(shown.contains("VPI 2")).is_false()
	assert_bool(shown.contains("900")).append_failure_message("the station is not shown: %s" % shown).is_true()


func test_a_key_the_catalogue_does_not_hold_shows_its_backend_english() -> void:
	_installed = CaptureLocale.install()
	var english := "the file is not a survey"
	assert_str(Messages.text("osm.bad_gateway", {"status": 502}, english)).is_equal(english)
