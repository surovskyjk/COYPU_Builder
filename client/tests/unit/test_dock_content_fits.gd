extends GdUnitTestSuite
## T-207 A: the Inspector and the Library dock content fit their docks at 1280 x 800, so no sideways scrollbar appears. The docks
## are ui_shell's DOCK_LEFT_W (280 px) and DOCK_RIGHT_W (320 px); the panels keep 20 px of padding and a scrollbar's room.

const _DOCK_PADDING_PX := 20.0
const _LEFT_DOCK_W := 280.0
const _RIGHT_DOCK_W := 320.0
const _LONG_STAGE := "Stage 2: construction of the new station platform, canopy and the footbridge over the tracks"


## The Stage row's minimum width stays within the Inspector's width whatever the stage names are: the stage list clips a long name.
func test_the_stage_row_does_not_grow_with_the_longest_stage_name() -> void:
	var sections := DesignSections.new()
	add_child(sections)
	auto_free(sections)
	await get_tree().process_frame
	sections.stage_picker().add_item(_LONG_STAGE)
	await get_tree().process_frame
	assert_float(sections.stage_picker().get_combined_minimum_size().x).is_less_equal(_RIGHT_DOCK_W - _DOCK_PADDING_PX)
	assert_bool(sections.stage_picker().fit_to_longest_item).is_false()
	assert_bool(sections.stage_picker().clip_text).is_true()


## The Library panel's minimum width fits the left dock: its filters and assembly buttons clip their text rather than widen the panel.
func test_the_library_panel_fits_the_left_dock_at_its_default_width() -> void:
	var panel := LibraryPanel.new()
	add_child(panel)
	auto_free(panel)
	await get_tree().process_frame
	assert_float(panel.get_combined_minimum_size().x).is_less_equal(_LEFT_DOCK_W - _DOCK_PADDING_PX)
