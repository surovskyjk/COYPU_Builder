extends GdUnitTestSuite
## The label tool (T-221 B, contract 12, acceptance criterion 12's third mutant), against the stub backend of [SheetEditingFixture]:
## a dragged label is sent as `viewport.set {label_overrides: {key: {offset_mm: drop − anchor}}}`, the drop being the text's origin
## moved by the drag, so the offset is measured from the backend's anchor and never from where the label was drawn. The viewport's
## other overrides are kept, Hide and Reset change only the label's own, and Show brings a hidden one back.

var _fixture: SheetEditingFixture


func before_test() -> void:
	_fixture = SheetEditingFixture.new(get_tree())


func _label() -> Dictionary:
	return {"key": "station:v1:k", "text": "km", "origin": Vector2(200.0, 420.0), "anchor": Vector2(195.0, 410.0), "rotation": 0.25,
		"em_mm": 3.5, "face": "regular", "viewport": "v1"}


func test_the_labels_of_a_composition_are_its_keyed_anchored_texts_but_the_dimensions() -> void:
	var labels := LabelTool.labels_of(SheetEditingFixture.compose_result())
	assert_int(labels.size()).is_equal(1)
	var label := labels[0]
	assert_str(String(label["key"])).is_equal(SheetEditingFixture.LABEL_KEY)
	assert_vector(label["origin"]).is_equal(SheetEditingFixture.LABEL_ORIGIN)
	assert_vector(label["anchor"]).is_equal(SheetEditingFixture.LABEL_ANCHOR)
	# The text's viewport is not on the wire: the key names it.
	assert_str(String(label["viewport"])).is_equal("v1")
	var frames := ViewportTool.frames_of(SheetEditingFixture.compose_result())
	# A key that names no frame: the topmost frame holding the anchor.
	assert_str(LabelTool.viewport_of_label("chainage:x:1", Vector2(150.0, 400.0), frames)).is_equal("v3")
	assert_str(LabelTool.viewport_of_label("chainage", Vector2(60.0, 400.0), frames)).is_equal("v1")
	assert_str(LabelTool.viewport_of_label("chainage", Vector2(460.0, 20.0), frames)).is_equal("")


func test_a_label_is_hit_inside_its_box_along_its_rotation() -> void:
	var label := _label()
	label["rotation"] = PI / 2.0
	var labels: Array[Dictionary] = [label]
	var widths := PackedFloat64Array([20.0])
	assert_int(LabelTool.label_at(labels, widths, Vector2(199.0, 430.0))).is_equal(0)
	assert_int(LabelTool.label_at(labels, widths, Vector2(210.0, 421.0))).is_equal(-1)
	assert_float(LabelTool.width_mm({"text": "abcd", "em_mm": 2.0}, null)).is_equal_approx(4.0 * 2.0 * LabelTool.FALLBACK_EM_PER_CHAR, 1e-9)


## Criterion 12, the third mutant: the offset is the drop less the anchor, not the drag alone.
func test_the_offset_sent_is_the_drop_less_the_anchor_with_the_rotation_kept() -> void:
	var label := _label()
	var delta := Vector2(10.0, -5.0)
	assert_vector(LabelTool.drop_offset(label, delta)).is_equal_approx(Vector2(15.0, 5.0), Vector2(1e-9, 1e-9))
	var overrides := {"other": {"offset_mm": [1.0, 2.0], "rotation_rad": null, "hidden": false}}
	var dropped := LabelTool.dropped(overrides, label, delta)
	assert_dict(dropped["station:v1:k"]).is_equal({"offset_mm": [15.0, 5.0], "rotation_rad": 0.25, "hidden": false})
	assert_dict(dropped["other"]).is_equal(overrides["other"])
	assert_bool(overrides.has("station:v1:k")).is_false()


func test_hide_reset_and_show_change_only_the_labels_own_override() -> void:
	var moved := {"k": {"offset_mm": [3.0, 4.0], "rotation_rad": null, "hidden": false}, "o": {"hidden": true, "offset_mm": null, "rotation_rad": null}}
	var hidden := LabelTool.hidden(moved, "k")
	assert_dict(hidden["k"]).is_equal({"offset_mm": [3.0, 4.0], "rotation_rad": null, "hidden": true})
	assert_array(Array(LabelTool.hidden_keys({"label_overrides": hidden}))).is_equal(["k", "o"])
	# Shown again, a moved label keeps its place; one only hidden loses its override.
	assert_dict(LabelTool.shown(hidden, "k")["k"]).is_equal({"offset_mm": [3.0, 4.0], "rotation_rad": null, "hidden": false})
	assert_bool(LabelTool.shown(hidden, "o").has("o")).is_false()
	assert_dict(LabelTool.hidden({}, "n")["n"]).is_equal({"hidden": true, "offset_mm": null, "rotation_rad": null})
	var reset := LabelTool.reset(moved, "k")
	assert_bool(reset.has("k")).is_false()
	assert_bool(reset.has("o")).is_true()
	assert_dict(LabelTool.params("s-1", "v1", reset)).is_equal({"sheet_id": "s-1", "viewport_id": "v1", "label_overrides": reset})


func test_a_dragged_label_sends_its_offset_from_the_anchor_at_the_release() -> void:
	var page := await _fixture.page(self)
	page.set_arranging(true)
	var tool := page.viewport_tool()
	var on := SheetEditingFixture.LABEL_ORIGIN + Vector2(3.0, 1.0)
	tool.handle_event(SheetEditingFixture.button(on, true))
	assert_str(String(tool.selection().get("kind", ""))).is_equal("label")
	for step in range(1, 9):
		tool.handle_event(SheetEditingFixture.motion(on + Vector2(12.0, -6.0) * (float(step) / 8.0)))
	await _fixture.frames(2)
	assert_int(_fixture.of("viewport.set").size()).is_equal(0)
	tool.handle_event(SheetEditingFixture.button(on + Vector2(12.0, -6.0), false))
	assert_bool(await _fixture.wait(func() -> bool: return _fixture.of("viewport.set").size() == 1)).is_true()
	var params: Dictionary = _fixture.of("viewport.set")[0]["params"]
	assert_str(String(params["viewport_id"])).is_equal("v1")
	var overrides: Dictionary = params["label_overrides"]
	var offset := SheetEditingFixture.LABEL_ORIGIN + Vector2(12.0, -6.0) - SheetEditingFixture.LABEL_ANCHOR
	var sent: Array = overrides[SheetEditingFixture.LABEL_KEY]["offset_mm"]
	assert_float(float(sent[0])).is_equal_approx(offset.x, 1e-9)
	assert_float(float(sent[1])).is_equal_approx(offset.y, 1e-9)
	assert_float(float(overrides[SheetEditingFixture.LABEL_KEY]["rotation_rad"])).is_equal(0.0)
	assert_dict(overrides["other:v1:x"]).is_equal({"offset_mm": [1.0, 2.0], "rotation_rad": null, "hidden": false})
	# A click on a label without a drag sends nothing; Reset removes its override.
	tool.handle_event(SheetEditingFixture.button(on, true))
	tool.handle_event(SheetEditingFixture.button(on, false))
	await _fixture.frames(3)
	assert_int(_fixture.of("viewport.set").size()).is_equal(1)
	await tool.reset_label("v1", SheetEditingFixture.LABEL_KEY)
	assert_bool((_fixture.of("viewport.set")[1]["params"]["label_overrides"] as Dictionary).has(SheetEditingFixture.LABEL_KEY)).is_false()
