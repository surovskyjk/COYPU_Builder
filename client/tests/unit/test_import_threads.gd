extends GdUnitTestSuite
## The engine imports one file after another (T-400). With several threads Godot 4.7.2 can crash when two fonts are imported at once for
## the first time (Godot issue 111039), which a fresh checkout does.


func test_files_are_imported_one_after_another() -> void:
	assert_bool(ProjectSettings.get_setting_with_override("editor/import/use_multiple_threads")).is_false()
