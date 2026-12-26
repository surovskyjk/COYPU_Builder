extends GdUnitTestSuite
## The words of the references (T-312): the state's word and colour, where a file lies, what others see, the sizes, the notice, and the
## places worked out from paths.

const FOLDERS := {"projectdata": "/shared/projectdata", "terrain": "/shared/projectdata/terrain"}


func _linked(state: String, root: String, path: String) -> Dictionary:
	return ReferenceFake.entry("s", "Base map", "basemap", "linked", state, 5, [ReferenceFake.file("a.dxf", root, path, state)])


func test_each_state_has_its_word_and_its_colour() -> void:
	var expected := {
		"ok": ["Up to date", ThemeText.SUCCESS], "changed": ["Changed on disk", ThemeText.WARNING], "missing": ["File missing", ThemeText.ERROR],
		"root_unmapped": ["Folder not set", ThemeText.ERROR], "unchecked": ["Not checked yet", ThemeText.MUTED],
	}
	for state: String in expected:
		var reference := _linked(state, "surveys", "a.dxf")
		assert_str(ReferenceText.state(reference)).is_equal(expected[state][0])
		assert_str(String(ReferenceText.state_colour(reference))).is_equal(String(expected[state][1]))
	# A link only another computer knows names no folder that could be set.
	for root: String in ["", "project"]:
		assert_str(ReferenceText.state(_linked("root_unmapped", root, ""))).is_equal("Place not known")
	var embedded := ReferenceFake.entry("s", "Base map", "basemap", "embedded", "embedded", 5, [ReferenceFake.file("a.dxf")])
	assert_str(String(ReferenceText.state_colour(embedded))).is_equal(String(ThemeText.MUTED))


func test_the_place_says_where_the_file_lies_and_who_else_sees_it() -> void:
	assert_str(ReferenceText.place(_linked("ok", "project", "demo_files/a.dxf"))).contains("in the project's folder: demo_files/a.dxf").contains("the whole folder")
	assert_str(ReferenceText.place(_linked("ok", "projectdata", "maps/a.dxf"))).contains("named folder “projectdata”: maps/a.dxf").contains("set that folder")
	assert_str(ReferenceText.place(_linked("ok", "project", "../maps/a.dxf"))).contains("outside the project's folder: ../maps/a.dxf").contains("with Locate.")
	assert_str(ReferenceText.place(_linked("ok", "", ""))).contains("Only this computer knows")
	assert_str(ReferenceText.place(ReferenceFake.entry("s", "", "imagery", "embedded", "embedded", 5, [ReferenceFake.file("a.tif")]))).contains("inside the project file")
	assert_str(ReferenceText.place(ReferenceFake.entry("s", "", "buildings", "online", "embedded", 0, []))).contains("online service")


func test_the_advice_names_the_action_for_each_state() -> void:
	assert_str(ReferenceText.advice(_linked("ok", "project", "a.dxf"), true)).is_empty()
	assert_str(ReferenceText.advice(_linked("changed", "project", "a.dxf"), true)).contains("Reload")
	assert_str(ReferenceText.advice(_linked("changed", "project", "a.dxf"), true)).contains("still shows the earlier content")
	assert_str(ReferenceText.advice(_linked("changed", "project", "a.dxf"), false)).contains("nothing is shown").contains("Reload") \
		.not_contains("still shows")
	assert_str(ReferenceText.advice(_linked("missing", "project", "a.dxf"), true)).contains("Locate…").contains("still shows")
	assert_str(ReferenceText.advice(_linked("missing", "project", "a.dxf"), false)).contains("cannot be shown")
	assert_str(ReferenceText.advice(_linked("root_unmapped", "surveys", "a.dxf"), true)).contains("no folder for “surveys”").contains("Named folders,")
	assert_str(ReferenceText.advice(_linked("root_unmapped", "", ""), true)).contains("another computer")
	assert_str(ReferenceText.advice(_linked("unchecked", "project", "a.dxf"), true)).contains("Check now")
	var held := _linked("unchecked", "project", "a.dxf")
	held["files"][0]["reason_key"] = "reference.unreadable"
	assert_str(ReferenceText.advice(held, true)).contains("Another program").contains("Check now")
	held["files"][0]["reason_key"] = "reference.root_unreachable"
	assert_str(ReferenceText.advice(held, true)).contains("cannot be reached").contains("Check now")
	var outside := _linked("root_unmapped", "project", "../common/a.dxf")
	outside["files"][0]["reason_key"] = "reference.link_outside"
	assert_str(ReferenceText.advice(outside, true)).contains("outside the project's folder").contains("still shows")
	outside["files"][0]["reason_key"] = null  # what the backend sends for a file without a reason
	assert_str(ReferenceText.advice(outside, true)).contains("another computer")
	assert_str(ReferenceText.reason("reference.unheard_of", "said the backend")).is_equal("said the backend")


func test_sizes_the_summary_and_the_notice() -> void:
	assert_str(ReferenceText.size(0)).is_equal("0 kB")
	assert_str(ReferenceText.size(12)).is_equal("1 kB")
	assert_str(ReferenceText.size(18_400_000)).is_equal("18.4 MB")
	assert_str(ReferenceText.size(640_000_000)).is_equal("640 MB")
	assert_str(ReferenceText.size(3_850_000_000)).is_equal("3.9 GB")
	assert_str(ReferenceText.summary(226_000_000, 212_000_000, 0)).is_equal("The project file has 226\u00a0MB. Embedded data: 212\u00a0MB.")
	assert_str(ReferenceText.summary(0, 0, 5_000_000)).is_equal("The project has not been saved yet. Linked files outside it: 5.0\u00a0MB.")
	assert_str(ReferenceText.notice(0, 0)).is_empty()
	assert_str(ReferenceText.notice(1, 0)).is_equal("1 reference changed")
	assert_str(ReferenceText.notice(0, 2)).is_equal("2 references not found")
	assert_str(ReferenceText.notice(1, 2)).is_equal("3 references need attention")


func test_a_file_is_seen_from_the_project_then_from_the_nearest_named_folder() -> void:
	var project := "/work/line/plan.coypub"
	assert_dict(ReferencePlaces.seen_from("/work/line/plan_files/a.dxf", project, FOLDERS)).is_equal({"root": "project", "path": "plan_files/a.dxf"})
	assert_dict(ReferencePlaces.seen_from("/shared/projectdata/terrain/t.tif", project, FOLDERS)).is_equal({"root": "terrain", "path": "t.tif"})
	assert_dict(ReferencePlaces.seen_from("/shared/projectdata/b.tif", project, FOLDERS)).is_equal({"root": "projectdata", "path": "b.tif"})
	# A folder whose name only begins like the project's is not inside it.
	assert_dict(ReferencePlaces.seen_from("/work/line2/a.dxf", project, FOLDERS)).is_equal({"root": "", "path": ""})
	assert_dict(ReferencePlaces.seen_from("/work/line/a.dxf", "", {})).is_equal({"root": "", "path": ""})
	assert_str(ReferencePlaces.copies_folder(project)).is_equal("/work/line/plan_files")
	assert_str(ReferencePlaces.copies_folder("")).is_empty()


func test_a_link_becomes_a_path_only_where_its_folder_is_known() -> void:
	var project := "/work/line/plan.coypub"
	assert_str(ReferencePlaces.on_disk({"root": "project", "path": "../maps/a.dxf"}, project, {})).is_equal("/work/maps/a.dxf")
	assert_str(ReferencePlaces.on_disk({"root": "projectdata", "path": "b.tif"}, project, FOLDERS)).is_equal("/shared/projectdata/b.tif")
	assert_str(ReferencePlaces.on_disk({"root": "surveys", "path": "b.tif"}, project, FOLDERS)).is_empty()
	assert_str(ReferencePlaces.on_disk({"root": "", "path": ""}, project, FOLDERS)).is_empty()


func test_the_names_a_folder_may_have() -> void:
	for good: String in ["projectdata", "p", "survey-2026_b"]:
		assert_bool(ReferencePlaces.is_root_name(good)).append_failure_message(good).is_true()
	for bad: String in ["", "project", "Data", "2data", "data disk", "ž", "a".repeat(41)]:
		assert_bool(ReferencePlaces.is_root_name(bad)).append_failure_message(bad).is_false()
