extends GdUnitTestSuite
## The drawings under a plan viewport (T-283, contract 2): the block shows what the options choose, writes only what differs from the
## defaults, keeps a source the project does not list, and the viewport dialog sends it with the plan's other options.

const _SITE := {"id": "s-1", "kind": "basemap", "name": "Site", "layers": [{"name": "PLAN", "count": 12}, {"name": "NOTES", "count": 3}]}
const _OTHER := {"id": "t-1", "kind": "terrain", "name": "Ground"}


func after_test() -> void:
	Session.set_data_sources([] as Array[Dictionary])


func _block(options: Dictionary) -> UnderlayOptions:
	var block := UnderlayOptions.new()
	add_child(block)
	auto_free(block)
	block.show_options(options, [_SITE, _OTHER] as Array[Dictionary])
	return block


func test_an_untouched_block_writes_nothing() -> void:
	var block := _block({"show_rails": true})
	assert_object(block.source_check("t-1")).is_null()
	assert_bool(block.source_check("s-1").button_pressed).is_false()
	assert_dict(UnderlayOptions.merged({"show_rails": true}, block.form())).is_equal({"show_rails": true})


func test_the_choice_of_layers_colours_and_weight_round_trips() -> void:
	var block := _block({})
	block.source_check("s-1").button_pressed = true
	assert_dict(UnderlayOptions.merged({}, block.form())).is_equal({"basemap_records": "s-1"})
	block.layer_check("s-1", "NOTES").button_pressed = false
	block.colours_choice().select(1)
	block.weight_box().value = 2.0
	var options := UnderlayOptions.merged({}, block.form())
	assert_dict(options).is_equal({
		"basemap_records": "s-1", "basemap_layers": '{"s-1":["PLAN"]}', "basemap_colours": "own", "basemap_weight": 2.0,
	})
	var again := _block(options)
	assert_bool(again.layer_check("s-1", "PLAN").button_pressed).is_true()
	assert_bool(again.layer_check("s-1", "NOTES").button_pressed).is_false()
	assert_dict(UnderlayOptions.merged(options, again.form())).is_equal(options)
	again.source_check("s-1").button_pressed = false
	assert_dict(UnderlayOptions.merged(options, again.form())).is_empty()


func test_a_source_the_project_does_not_list_is_kept() -> void:
	var block := _block({"basemap_records": "gone, s-1"})
	assert_str(String(UnderlayOptions.merged({}, block.form())["basemap_records"])).is_equal("gone,s-1")


func test_unreadable_layers_text_ticks_every_layer() -> void:
	assert_dict(UnderlayOptions.chosen_layers({"basemap_layers": "{no json"})).is_empty()
	assert_bool(_block({"basemap_records": "s-1", "basemap_layers": "{no json"}).layer_check("s-1", "NOTES").button_pressed).is_true()


func test_the_viewport_dialog_merges_the_choice_into_a_plan_only() -> void:
	var form := {"sources": PackedStringArray(["s-1"]), "layers": {}, "colours": "grey", "weight": 1.0}
	var dialog := ViewportOptionsDialog.new()
	add_child(dialog)
	auto_free(dialog)
	assert_object(dialog.underlay_block()).is_not_null()
	assert_dict(UnderlayOptions.merged({"legend": true}, form)).is_equal({"legend": true, "basemap_records": "s-1"})
