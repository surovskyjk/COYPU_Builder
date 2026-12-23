extends GdUnitTestSuite
## Every count summary of the client gives its noun the form the count takes (T-272, F389): each one with 1 and with 2. The sentences go
## through `translate_plural`, so a language with more forms than English gets them from its catalogue.


## Each case: the text for 1, the text expected, the text for 2, the text expected.
func _check(one: String, one_expected: String, two: String, two_expected: String) -> void:
	assert_str(one).is_equal(one_expected)
	assert_str(two).is_equal(two_expected)


func test_the_checks_counts_and_the_pack_details() -> void:
	_check(ChecksSession.counts_text({"error": 1, "warning": 1, "info": 1}), "1 error, 1 warning, 1 info",
		ChecksSession.counts_text({"error": 2, "warning": 0, "info": 2}), "2 errors, 0 warnings, 2 info")
	_check(PackDetailsDialog.copied_text(1), "Copied 1 row of the pack", PackDetailsDialog.copied_text(2), "Copied 2 rows of the pack")
	var rows := PackDetailsDialog.rows({"gauges": [{"name": "a", "points": 1}, {"name": "b", "points": 2, "default": true}]})
	_check(String(rows[0]["value"]), "1 point", String(rows[1]["value"]), "2 points · default")


func test_the_corridors_build() -> void:
	_check(CorridorEditor.built_text(1, 1, 1), "Corridor built: 1 section, 1 computed, 1 surface chunk read.",
		CorridorEditor.built_text(2, 0, 2), "Corridor built: 2 sections, 0 computed, 2 surface chunks read.")
	_check(CorridorEditor.progress_text({"done": 0, "total": 1}), "Building the corridor: 0 of 1 section…",
		CorridorEditor.progress_text({"done": 1, "total": 2}), "Building the corridor: 1 of 2 sections…")


func test_a_design_from_csv() -> void:
	_check(CsvDesignDialog.summary_of("design.import_csv", {"created": true, "pi_count": 1, "vpi_count": 1}), "Imported a design with 1 PI and 1 VPI",
		CsvDesignDialog.summary_of("design.import_csv", {"created": true, "pi_count": 2, "vpi_count": 2}), "Imported a design with 2 PIs and 2 VPIs")


func test_the_quantities_and_the_reports_files() -> void:
	_check(QuantitiesSession.records_text(1), "1 record", QuantitiesSession.records_text(2), "2 records")
	_check(QuantitiesPanel.unpriced_text(1), "1 code no price item prices", QuantitiesPanel.unpriced_text(2), "2 codes no price item prices")
	_check(QuantitiesPanel.not_measured_text(1),
		"1 object or part was not measured: its kind declares no measure, or a pier has no ground under it",
		QuantitiesPanel.not_measured_text(2),
		"2 objects or parts were not measured: their kind declares no measure, or a pier has no ground under it")
	_check(ReportExportDialog.file_text("a.csv", 1), "a.csv (1 byte)", ReportExportDialog.file_text("a.csv", 2), "a.csv (2 bytes)")


func test_the_work_breakdown_editor() -> void:
	_check(WbsEditor.applied_text("Track", 1), "Template applied: Track, 1 new node",
		WbsEditor.applied_text("Track", 2), "Template applied: Track, 2 new nodes")
	_check(WbsEditor.node_objects_text(1), "1 object of the active variant is assigned to this node",
		WbsEditor.node_objects_text(2), "2 objects of the active variant are assigned to this node")
	_check(WbsEditor.assigned_text(1, false), "1 object assigned", WbsEditor.assigned_text(2, false), "2 objects assigned")
	_check(WbsEditor.assigned_text(1, true), "1 object is placed by the template's rules again",
		WbsEditor.assigned_text(2, true), "2 objects are placed by the template's rules again")
	_check(WbsEditor.assign_tip(1), "Assign the 1 selected object to the selected node",
		WbsEditor.assign_tip(2), "Assign the 2 selected objects to the selected node")


func test_the_review_topics() -> void:
	_check(ReviewEditor.import_summary({"topics_added": 1, "topics_updated": 0, "topics_unchanged": 0, "comments_added": 1, "viewpoints_added": 1,
			"unresolved_components": 1, "snapshots_dropped": 1}),
		"BCF imported: 1 topic added, 0 updated, 0 unchanged; 1 comment and 1 viewpoint added. 1 component names no object of this project. "
			+ "1 picture was not a PNG file of at most 15 MiB and was left out.",
		ReviewEditor.import_summary({"topics_added": 2, "topics_updated": 1, "topics_unchanged": 1, "comments_added": 2, "viewpoints_added": 2,
			"unresolved_components": 2, "snapshots_dropped": 2}),
		"BCF imported: 2 topics added, 1 updated, 1 unchanged; 2 comments and 2 viewpoints added. 2 components name no object of this project. "
			+ "2 pictures were not PNG files of at most 15 MiB and were left out.")
	_check(ReviewEditor.export_summary({"topics": 1, "issue_topics": 1, "snapshots": 1}, "a.bcf"),
		"BCF written: 1 topic and 1 check issue, 1 picture, to a.bcf",
		ReviewEditor.export_summary({"topics": 2, "issue_topics": 2, "snapshots": 2}, "a.bcf"),
		"BCF written: 2 topics and 2 check issues, 2 pictures, to a.bcf")


func test_the_export_dialogs() -> void:
	_check(EnvelopeExportDialog.summary_of({"files": ["out/a.shp", "out/a.dbf"], "area_m2": 1.0e6, "vertex_count": 1}),
		"Envelope written: a.shp and 1 more file (out) | 1.00 km² | 1 vertex",
		EnvelopeExportDialog.summary_of({"files": ["out/a.shp", "out/a.dbf", "out/a.prj"], "area_m2": 1.0e6, "vertex_count": 2}),
		"Envelope written: a.shp and 2 more files (out) | 1.00 km² | 2 vertices")
	_check(IfcExportDialog.products_text(1), "1 product", IfcExportDialog.products_text(2), "2 products")
	_check(IfcExportDialog.summary_of({"path": "out/a.ifc", "products": 1}, {"findings": [{}]}), "IFC written: a.ifc, 1 product | 1 finding",
		IfcExportDialog.summary_of({"path": "out/a.ifc", "products": 2}, {"findings": [{}, {}]}), "IFC written: a.ifc, 2 products | 2 findings")


func test_the_import_dialogs_and_the_change_report() -> void:
	_check(ChangeReportDialog.dropped_text(1, false), "1 of your changes was on a removed object and was dropped with it.",
		ChangeReportDialog.dropped_text(2, false), "2 of your changes were on removed objects and were dropped with them.")
	_check(ChangeReportDialog.dropped_text(1, true), "1 more of your changes was on a removed object and was dropped with it.",
		ChangeReportDialog.dropped_text(2, true), "2 more of your changes were on removed objects and were dropped with them.")
	_check(DxfPreview.layer_text("A", {"lines": 1, "points": 1, "texts": 1}), "A: 1 line, 1 point, 1 text",
		DxfPreview.layer_text("A", {"lines": 2, "points": 0, "texts": 2}), "A: 2 lines, 0 points, 2 texts")
	assert_str(DxfPreview.place_text({"lines_drawn": 1, "lines": 5})).contains("The picture shows the 1 longest line.")
	assert_str(DxfPreview.place_text({"lines_drawn": 2, "lines": 5})).contains("The picture shows the 2 longest lines.")
	_check(ImportDialog.raster_text({"width": 5, "height": 4, "bands": 1}), "5 × 4 pixels, 1 band",
		ImportDialog.raster_text({"width": 5, "height": 4, "bands": 2}), "5 × 4 pixels, 2 bands")
	_check(ImportDialog.held_text(1, "buildings"), "1 feature", ImportDialog.held_text(2, "buildings"), "2 features")
	_check(ImportDialog.held_text(1, "terrain"), "1 object", ImportDialog.held_text(2, "terrain"), "2 objects")
	_check(IfcAlignmentImport.status_line("a.ifc", {"alignments": [{}]}), "'a.ifc' imported: 1 alignment.",
		IfcAlignmentImport.status_line("a.ifc", {"alignments": [{}, {}]}), "'a.ifc' imported: 2 alignments.")
	var changes := [{"max_position_m": 0.5}]
	assert_str(IfcAlignmentImport.status_line("a.ifc", {"alignments": [{}], "changes": changes})).starts_with(
		"'a.ifc' re-imported: 1 alignment replaced, largest move ")
	assert_str(IfcAlignmentImport.status_line("a.ifc", {"alignments": [{}, {}], "changes": changes})).starts_with(
		"'a.ifc' re-imported: 2 alignments replaced, largest move ")


func test_the_shells_own_lines() -> void:
	_check(NewProjectDialog.tracks_text(1), "1 track", NewProjectDialog.tracks_text(2), "2 tracks")
	_check(HistoryPanel.earlier_text(1), "1 earlier change is not listed yet.", HistoryPanel.earlier_text(2), "2 earlier changes are not listed yet.")
	_check(IfcSection.objects_text(1), "1 object", IfcSection.objects_text(2), "2 objects")
	_check(UiShell.open_warnings_text(1), "Opened with 1 warning — see Data sources",
		UiShell.open_warnings_text(2), "Opened with 2 warnings — see Data sources")
	var info := {"height_m": 5.0, "height_rule": "surface", "inputs": {"valid_samples": 1, "samples": 1}}
	assert_str(InspectorPanel.height_text(info)).ends_with("measured from the surface model (1 of 1 sample)")
	info["inputs"] = {"valid_samples": 1, "samples": 2}
	assert_str(InspectorPanel.height_text(info)).ends_with("measured from the surface model (1 of 2 samples)")


## A catalogue's own plural forms are used, so the sentences do reach `translate_plural`: Czech has three.
func test_a_catalogue_with_three_forms_gives_each_count_its_own() -> void:
	var before := TranslationServer.get_locale()
	var catalogue := Translation.new()
	catalogue.locale = "cs"
	catalogue.add_plural_message("%s record", PackedStringArray(["%s záznam", "%s záznamy", "%s záznamů"]))
	TranslationServer.add_translation(catalogue)
	TranslationServer.set_locale("cs")
	var texts := [QuantitiesSession.records_text(1), QuantitiesSession.records_text(2), QuantitiesSession.records_text(5)]
	TranslationServer.set_locale(before)
	TranslationServer.remove_translation(catalogue)
	assert_array(texts).is_equal(["1 záznam", "2 záznamy", "5 záznamů"])
