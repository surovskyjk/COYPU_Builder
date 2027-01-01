extends GdUnitTestSuite
## The library browser (T-193, acceptance criterion 4): search, the kind and mode filters, favourites that persist across a restart,
## thumbnails rendered once per mesh key and cached under `user://`, and the licence on each entry. The settings and the thumbnails go
## to test-only paths under `user://`, removed afterwards.

const MAST := "a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1"
const TREE := "b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2"
const BENCH := "c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3"
const IDENTITY_ROW := [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0]

var _paths: Array[String] = []
var _dirs: Array[String] = []


func after_test() -> void:
	for path in _paths:
		DirAccess.remove_absolute(ProjectSettings.globalize_path(path))
	for dir in _dirs:
		var absolute := ProjectSettings.globalize_path(dir)
		for file in DirAccess.get_files_at(absolute):
			DirAccess.remove_absolute(absolute.path_join(file))
		DirAccess.remove_absolute(absolute)
	_paths.clear()
	_dirs.clear()


func _settings_path() -> String:
	var path := "user://t193_unit_%d_%d.cfg" % [Time.get_ticks_usec(), _paths.size()]
	_paths.append(path)
	return path


func _thumb_dir() -> String:
	var dir := "user://t193_thumbs_%d_%d" % [Time.get_ticks_usec(), _dirs.size()]
	_dirs.append(dir)
	return dir


func _entries() -> Array:
	return [
		{
			"name": "catenary_mast_assembly", "kind": "structure_part", "sha256": MAST, "licence": "CC0-1.0",
			"attribution": "", "modes": ["heavy_rail"], "description": "A mast with its cantilever.",
			"mesh_keys": ["k1", "k2"], "instance_transforms": [IDENTITY_ROW, IDENTITY_ROW],
		},
		{
			"name": "tree_simple", "kind": "vegetation", "sha256": TREE, "licence": "CC-BY-4.0", "attribution": "The tree's author",
			"modes": ["heavy_rail", "light_rail_tram", "trolleybus", "road_service"], "mesh_keys": ["k3"],
			"instance_transforms": [IDENTITY_ROW],
		},
		{
			"name": "bench", "kind": "furniture", "sha256": BENCH, "licence": "CC0-1.0", "attribution": "",
			"modes": ["light_rail_tram", "road_service"], "mesh_keys": ["k4"], "instance_transforms": [IDENTITY_ROW],
		},
	]


func _panel(settings: UserSettings, thumbnails: LibraryThumbnails = null) -> LibraryPanel:
	var catalogue := LibraryCatalogue.new(settings)
	catalogue.set_entries(_entries())
	var panel: LibraryPanel = auto_free(LibraryPanel.new())
	add_child(panel)
	panel.bind(catalogue, thumbnails)
	return panel


func test_every_row_shows_its_title_and_licence() -> void:
	var panel := _panel(UserSettings.new())
	assert_array(panel.rows()).contains_exactly([BENCH, MAST, TREE])
	assert_str(panel.row(MAST).get_text(0)).is_equal("Catenary mast assembly\nCC0-1.0")
	assert_str(panel.licence_text(MAST)).is_equal("CC0-1.0")
	assert_str(panel.licence_text(TREE)).is_equal("CC-BY-4.0")
	assert_str(panel.row(TREE).get_tooltip_text(0)).contains("The tree's author")


func test_the_search_keeps_the_entries_whose_text_holds_every_word() -> void:
	var panel := _panel(UserSettings.new())
	panel.search_field().text = "MAST cantilever"
	panel.search_field().text_changed.emit(panel.search_field().text)
	assert_array(panel.rows()).contains_exactly([MAST])
	panel.search_field().text = "cc-by"
	panel.search_field().text_changed.emit(panel.search_field().text)
	assert_array(panel.rows()).contains_exactly([TREE])
	panel.search_field().text = "nothing like it"
	panel.search_field().text_changed.emit(panel.search_field().text)
	assert_array(panel.rows()).is_empty()


func test_the_kind_and_mode_filters_keep_their_entries() -> void:
	var panel := _panel(UserSettings.new())
	var kinds := panel.kind_option()
	assert_int(kinds.item_count).is_equal(4)
	for index in kinds.item_count:
		if String(kinds.get_item_metadata(index)) == "vegetation":
			kinds.select(index)
			kinds.item_selected.emit(index)
	assert_array(panel.rows()).contains_exactly([TREE])
	panel.catalogue().set_kind("")
	var modes := panel.mode_option()
	for index in modes.item_count:
		if String(modes.get_item_metadata(index)) == "road_service":
			modes.select(index)
			modes.item_selected.emit(index)
	assert_array(panel.rows()).contains_exactly([BENCH, TREE])


## Mutant "favourites not persisted": without the save in LibraryCatalogue.set_favourite, the reloaded settings hold none.
## T-286: the group filter lists the groups the entries name, in the library's order, and keeps their entries; the search finds an entry
## by its Czech and English words, with or without their diacritics.
func test_the_group_filter_and_the_search_words_find_an_item() -> void:
	var panel := _panel(UserSettings.new())
	assert_int(panel.group_option().item_count).is_equal(1)
	var entries := _entries()
	entries[1].merge({"group": "vegetation", "keywords": ["tree", "strom"]})
	entries[2].merge({"group": "platform", "keywords": ["seat", "lavička", "nástupiště"]})
	panel.catalogue().set_entries(entries)
	var option := panel.group_option()
	assert_int(option.item_count).is_equal(3)
	assert_str(option.get_item_text(1)).is_equal("Platform")
	option.select(1)
	option.item_selected.emit(1)
	assert_array(panel.rows()).contains_exactly([BENCH])
	option.select(0)
	option.item_selected.emit(0)
	assert_int(panel.rows().size()).is_equal(3)
	for words: String in ["lavička", "LAVICKA", "nastup seat", "platform"]:
		panel.catalogue().set_search(words)
		assert_array(panel.rows()).append_failure_message(words).contains_exactly([BENCH])
	panel.catalogue().set_search("strom")
	assert_array(panel.rows()).contains_exactly([TREE])


## T-286: a thumbnail is seen from the entry's `view`, azimuth from the item's x axis (Godot x) towards its y axis (Godot −z).
func test_a_thumbnail_looks_from_the_side_its_item_names() -> void:
	assert_vector(LibraryThumbnails.eye_direction({"view": [0.0, 0.0]})).is_equal_approx(Vector3.RIGHT, Vector3.ONE * 1e-5)
	assert_vector(LibraryThumbnails.eye_direction({"view": [90.0, 0.0]})).is_equal_approx(Vector3.FORWARD, Vector3.ONE * 1e-5)
	assert_vector(LibraryThumbnails.eye_direction({"view": [10.0, 90.0]})).is_equal_approx(Vector3.UP, Vector3.ONE * 1e-5)
	var usual := Vector3(1.0, 0.75, 1.2).normalized()
	assert_float(LibraryThumbnails.eye_direction({}).angle_to(usual)).is_less(deg_to_rad(2.0))


func test_a_favourite_comes_first_and_persists_across_a_restart() -> void:
	var path := _settings_path()
	var panel := _panel(UserSettings.new(path))
	panel.toggle_favourite(TREE)
	assert_array(panel.rows()).contains_exactly([TREE, BENCH, MAST])
	assert_bool(panel.is_star_on(TREE)).is_true()
	assert_bool(panel.is_star_on(MAST)).is_false()
	var restarted := _panel(UserSettings.new(path))
	assert_bool(restarted.catalogue().is_favourite(TREE)).is_true()
	assert_array(restarted.rows()).contains_exactly([TREE, BENCH, MAST])
	restarted.favourites_check().button_pressed = true
	assert_array(restarted.rows()).contains_exactly([TREE])
	restarted.toggle_favourite(TREE)
	assert_bool(UserSettings.new(path).is_library_favourite(TREE)).is_false()


func test_the_star_button_marks_a_favourite() -> void:
	var panel := _panel(UserSettings.new(_settings_path()))
	panel.tree().button_clicked.emit(panel.row(BENCH), 1, LibraryPanel.STAR_BUTTON, MOUSE_BUTTON_LEFT)
	assert_bool(panel.catalogue().is_favourite(BENCH)).is_true()
	assert_str(panel.rows()[0]).is_equal(BENCH)


func test_choosing_a_row_names_the_item_the_tools_place() -> void:
	var panel := _panel(UserSettings.new())
	var chosen: Array[String] = []
	panel.entry_chosen.connect(func(sha: String) -> void: chosen.append(sha))
	panel.row(TREE).select(0)
	assert_array(chosen).contains_exactly([TREE])
	assert_str(panel.chosen()).is_equal(TREE)


func test_a_thumbnail_is_rendered_once_per_key_and_read_from_its_file_after() -> void:
	var dir := _thumb_dir()
	var rendered: Array[String] = []
	var renderer := func(entry: Dictionary) -> Image:
		rendered.append(String(entry["name"]))
		var image := Image.create(8, 8, false, Image.FORMAT_RGBA8)
		image.fill(Color(0.2, 0.6, 0.3))
		return image
	var thumbnails: LibraryThumbnails = auto_free(LibraryThumbnails.new(null, dir))
	add_child(thumbnails)
	thumbnails.set_renderer(renderer)
	var tree: Dictionary = _entries()[1]
	var first := await thumbnails.thumbnail(tree)
	var again := await thumbnails.thumbnail(tree)
	assert_object(first).is_not_null()
	assert_object(again).is_same(first)
	assert_int(thumbnails.render_count()).is_equal(1)
	assert_bool(FileAccess.file_exists(thumbnails.path_of("k3"))).is_true()
	var restarted: LibraryThumbnails = auto_free(LibraryThumbnails.new(null, dir))
	add_child(restarted)
	restarted.set_renderer(renderer)
	var read := await restarted.thumbnail(tree)
	assert_object(read).is_not_null()
	assert_int(restarted.render_count()).is_equal(0)
	assert_array(rendered).contains_exactly(["tree_simple"])


func test_an_assembly_is_keyed_by_its_meshes_and_their_transforms() -> void:
	var mast: Dictionary = _entries()[0]
	var moved := mast.duplicate(true)
	var row: Array = (moved["instance_transforms"] as Array)[1].duplicate()
	row[11] = 6.5
	moved["instance_transforms"][1] = row
	assert_str(LibraryThumbnails.key_of(mast)).has_length(64)
	assert_str(LibraryThumbnails.key_of(moved)).is_not_equal(LibraryThumbnails.key_of(mast))
	assert_str(LibraryThumbnails.key_of(_entries()[1])).is_equal("k3")
	assert_str(LibraryThumbnails.key_of({"mesh_keys": []})).is_empty()


## F594: the pictures of the folder before may have been cut at VR's table, so they are not read back.
func test_the_thumbnails_of_the_folder_before_are_made_anew() -> void:
	assert_array(["user://library_thumbnails", "user://library_thumbnails_2"]).not_contains([LibraryThumbnails.DIRECTORY])
	assert_str((auto_free(LibraryThumbnails.new()) as LibraryThumbnails).directory()).is_equal(LibraryThumbnails.DIRECTORY)


func test_the_panel_shows_each_thumbnail_as_its_row_icon() -> void:
	var dir := _thumb_dir()
	var thumbnails: LibraryThumbnails = auto_free(LibraryThumbnails.new(null, dir))
	add_child(thumbnails)
	thumbnails.set_renderer(func(_entry: Dictionary) -> Image:
		var image := Image.create(8, 8, false, Image.FORMAT_RGBA8)
		image.fill(Color.WHITE)
		return image)
	var panel := _panel(UserSettings.new(), thumbnails)
	for frame in 5:
		await get_tree().process_frame
	assert_int(thumbnails.render_count()).is_equal(3)
	for sha in [MAST, TREE, BENCH]:
		assert_object(panel.row(sha).get_icon(0)).is_not_null()
	panel.rebuild()
	assert_int(thumbnails.render_count()).is_equal(3)


## The licence column reads at 4.5 to 1 or better on each row state of the engineering theme (T-199 item 4): a plain row on the dock's white,
## a hovered row and the selected row on their own fills. The fills are the theme's, so a theme change is measured too.
func test_the_licence_column_reads_at_4_5_to_1_or_better_on_the_light_surface() -> void:
	var catalogue := LibraryCatalogue.new(UserSettings.new())
	catalogue.set_entries(_entries())
	var theme := load("res://addons/coypu_shell/ui/theme/engineering_theme.tres") as Theme
	var panel: LibraryPanel = auto_free(LibraryPanel.new())
	panel.theme = theme
	add_child(panel)
	panel.bind(catalogue, null)
	var tree := panel.find_child("Entries", true, false) as Tree
	assert_object(tree).is_not_null()
	# T-301: a colour of the row's own would stay the default theme's when the row was made before the panel had its theme.
	assert_that(panel.row(MAST).get_custom_color(0)).is_equal(Color())
	var colour := tree.get_theme_color(&"font_color")
	var surfaces := {
		"plain": (theme.get_stylebox(&"panel", &"DockPanel") as StyleBoxFlat).bg_color,
		"hovered": (tree.get_theme_stylebox(&"hovered", &"Tree") as StyleBoxFlat).bg_color,
		"selected": (tree.get_theme_stylebox(&"selected", &"Tree") as StyleBoxFlat).bg_color,
	}
	for state: String in surfaces:
		var surface: Color = surfaces[state]
		assert_float(LibraryPanel.contrast_ratio(colour, surface)).append_failure_message(
			"the licence colour %s reads %.2f to 1 on the %s row %s" % [str(colour), LibraryPanel.contrast_ratio(colour, surface), state, str(surface)]
		).is_greater_equal(4.5)
	assert_float(LibraryPanel.contrast_ratio(Color.BLACK, Color.WHITE)).is_equal_approx(21.0, 0.01)
