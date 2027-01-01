extends GdUnitTestSuite
## BaseMapLayer unit tests (T-183, Part C): the decoding of a `basemap.get` page into tiles, the layer masking, the label choice (the
## nearest 2,000 within 300 m) and the progressive loading over the pages. Synthetic pages only; no backend.


class FakeSession:
	extends RefCounted
	## Serves the pages of one base map, as `Session.fetch_basemap_page` does, from a list built in the test.
	var pages: Array[IpcEnvelope] = []
	var requested: Array[int] = []

	func fetch_basemap_page(_source_id: String, offset: int, _max_bytes: int) -> IpcEnvelope:
		requested.append(offset)
		return pages[requested.size() - 1]


static func _layer_info(name: String) -> Dictionary:
	return {"name": name, "colour": [255, 255, 255], "count": 0, "hidden": false}


## One tile of `count` segments in a row, starting at `vertex_start` in the page, on `layer`.
static func _tile(tx: int, ty: int, vertex_start: int, segment_start: int, point_start: int, text_start: int,
		vertices: int, texts: Array) -> Dictionary:
	return {
		"tx": tx, "ty": ty, "origin": [512.0 * tx, 0.0, 512.0 * ty],
		"vertex_start": vertex_start, "vertex_count": vertices,
		"segment_start": segment_start, "segment_count": vertices - 1,
		"point_start": point_start, "point_count": 0,
		"text_start": text_start, "text_count": texts.size(), "texts": texts,
	}


## A page of two tiles: tile (0, 0) has a three-vertex line on layer 0 and a point; tile (1, 0) has a two-vertex line on layer 1
## and a text. The indices of the segments are page-level, as the server joins them.
static func _page(next_offset: Variant) -> Array:
	var tile_a := _tile(0, 0, 0, 0, 0, 0, 3, [])
	tile_a["point_count"] = 1
	var tile_b := _tile(1, 0, 3, 2, 1, 0, 2, ["Parcel 7"])
	tile_b["point_start"] = 1
	tile_b["point_count"] = 1
	var result := {
		"source_id": "s", "height_mode": "file", "layers": [_layer_info("ROADS"), _layer_info("NAMES")],
		"tiles": [tile_a, tile_b], "warnings": [], "total_tiles": 2, "next_offset": next_offset,
	}
	var blobs := {
		"line_xyz": PackedVector3Array([Vector3(0, 0, 0), Vector3(1, 0, 0), Vector3(2, 0, 0), Vector3(3, 0, 0), Vector3(4, 0, 0)]),
		"line_rgba": PackedByteArray([255, 0, 0, 255, 255, 0, 0, 255, 255, 0, 0, 255, 0, 0, 255, 255, 0, 0, 255, 255]),
		"segments": PackedInt32Array([0, 1, 1, 2, 3, 4]),
		"segment_layer": PackedByteArray([0, 0, 0, 0, 1, 0]),
		"point_xyz": PackedVector3Array([Vector3(5, 0, 5), Vector3(6, 0, 6)]),
		"point_rgba": PackedByteArray([0, 255, 0, 255, 0, 0, 255, 255]),
		"point_layer": PackedByteArray([0, 0, 1, 0]),
		"text_xyz": PackedVector3Array([Vector3(7, 0, 7)]),
		"text_rgba": PackedByteArray([9, 9, 9, 255]),
		"text_layer": PackedByteArray([1, 0]),
		"text_height": PackedFloat32Array([2.5]),
		"text_rotation": PackedFloat32Array([30.0]),
	}
	return [result, blobs]


static func _envelope(next_offset: Variant) -> IpcEnvelope:
	var pair := _page(next_offset)
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = pair[0]
	envelope.blobs = pair[1]
	return envelope


func test_u16_reads_two_bytes_little_endian() -> void:
	assert_array(Array(BaseMapLayer.u16_array(PackedByteArray([1, 0, 2, 1])))).is_equal([1, 258])


func test_a_page_splits_into_tiles_with_tile_local_segments_and_lifted_lines() -> void:
	var pair := _page(null)
	var tiles := BaseMapLayer.page_tiles(pair[0], pair[1])
	assert_int(tiles.size()).is_equal(2)
	var first: Dictionary = tiles[0]
	assert_bool(first["origin"] == Vector3.ZERO).is_true()
	assert_int((first["line_xyz"] as PackedVector3Array).size()).is_equal(3)
	assert_float((first["line_xyz"] as PackedVector3Array)[0].y).is_equal_approx(BaseMapLayer.LINE_LIFT_M, 0.0001)
	assert_array(Array(first["segments"])).is_equal([0, 1, 1, 2])
	assert_array(Array(first["segment_layer"])).is_equal([0, 0])
	var second: Dictionary = tiles[1]
	assert_array(Array(second["segments"])).is_equal([0, 1])
	assert_array(Array(second["segment_layer"])).is_equal([1])
	assert_array(Array(second["text_layer"])).is_equal([1])
	assert_array(Array(second["texts"])).is_equal(["Parcel 7"])


func test_the_colours_of_the_vertices_come_from_the_rgba_bytes() -> void:
	var pair := _page(null)
	var second: Dictionary = BaseMapLayer.page_tiles(pair[0], pair[1])[1]
	var colour: Color = (second["line_colour"] as PackedColorArray)[0]  # page vertex 3, which is blue in the bytes
	assert_float(colour.r).is_equal_approx(0.0, 0.0001)
	assert_float(colour.b).is_equal_approx(1.0, 0.0001)


func test_a_hidden_layer_leaves_its_segments_out_of_the_index_buffer() -> void:
	var segments := PackedInt32Array([0, 1, 1, 2, 2, 3])
	var layers := PackedInt32Array([0, 1, 0])
	assert_array(Array(BaseMapLayer.visible_segments(segments, layers, {}))).is_equal([0, 1, 1, 2, 2, 3])
	assert_array(Array(BaseMapLayer.visible_segments(segments, layers, {1: true}))).is_equal([0, 1, 2, 3])


func test_the_labels_are_the_nearest_within_the_radius_and_at_most_the_limit() -> void:
	var anchors := PackedVector3Array()
	for index: int in range(2500):
		anchors.append(Vector3(float(index % 50) * 4.0, 0.0, float(index / 50) * 4.0))
	var shown := BaseMapLayer.nearest_labels(anchors, Vector3.ZERO, BaseMapLayer.LABEL_LIMIT, BaseMapLayer.LABEL_RADIUS_M)
	assert_int(shown.size()).is_less_equal(BaseMapLayer.LABEL_LIMIT)
	for index: int in shown:
		assert_float(anchors[index].distance_to(Vector3.ZERO)).is_less_equal(BaseMapLayer.LABEL_RADIUS_M)
	assert_int(shown[0]).is_equal(0)
	var far := BaseMapLayer.nearest_labels(PackedVector3Array([Vector3(301.0, 0.0, 0.0)]), Vector3.ZERO,
			BaseMapLayer.LABEL_LIMIT, BaseMapLayer.LABEL_RADIUS_M)
	assert_int(far.size()).is_equal(0)


func test_a_page_builds_its_tiles_and_a_hidden_layer_drops_its_lines_and_points() -> void:
	var layer := BaseMapLayer.new()
	add_child(layer)
	var pair := _page(null)
	assert_int(layer.set_page(pair[0], pair[1])).is_equal(2)
	assert_int(layer.tile_count()).is_equal(2)
	assert_int(layer.label_count()).is_equal(1)
	assert_int(layer.drawn_index_count()).is_equal(6)
	assert_int(layer.drawn_point_count()).is_equal(2)
	layer.set_hidden_layers(PackedStringArray(["ROADS"]))
	assert_int(layer.drawn_index_count()).is_equal(2)
	assert_int(layer.drawn_point_count()).is_equal(1)
	layer.free()


func test_update_labels_shows_the_text_within_reach_only() -> void:
	var layer := BaseMapLayer.new()
	add_child(layer)
	var pair := _page(null)
	layer.set_page(pair[0], pair[1])
	assert_int(layer.update_labels(Vector3(600.0, 0.0, 0.0))).is_equal(1)
	assert_int(layer.visible_label_count()).is_equal(1)
	layer.set_hidden_layers(PackedStringArray(["NAMES"]))
	assert_int(layer.update_labels(Vector3(600.0, 0.0, 0.0))).is_equal(0)
	layer.free()


func test_load_source_fetches_every_page_in_order_until_the_last() -> void:
	var session := FakeSession.new()
	session.pages = [_envelope(2), _envelope(null)]
	var layer := BaseMapLayer.new()
	add_child(layer)
	var loaded: int = await layer.load_source(session, "s", 1024)
	assert_int(loaded).is_equal(4)
	assert_array(session.requested).is_equal([0, 2])
	assert_int(layer.tile_count()).is_equal(4)
	layer.free()


func test_a_label_sits_its_lift_above_its_ground_anchor() -> void:
	var layer := BaseMapLayer.new()
	add_child(layer)
	var pair := _page(null)
	layer.set_page(pair[0], pair[1])
	var entry: Dictionary = layer._labels[0]
	var label := entry["label"] as Label3D
	var node := label.get_parent() as Node3D
	var anchor_local: Vector3 = layer.label_anchor(0) - node.position
	var height_m := label.pixel_size * float(BaseMapLayer.LABEL_FONT_SIZE)
	var lift := label.position - anchor_local
	var expected := Vector3(0.0, BaseMapLayer.LABEL_LIFT_FRACTION * height_m, 0.0).rotated(Vector3.BACK, label.rotation.z)
	assert_bool(lift.is_equal_approx(expected)).is_true()
	layer.free()


func test_the_line_material_fades_on_elevation_and_writes_no_depth() -> void:
	var layer := BaseMapLayer.new()
	add_child(layer)
	var pair := _page(null)
	layer.set_page(pair[0], pair[1])
	var lines := layer._tiles[0]["lines"] as MeshInstance3D
	var material := lines.material_override as ShaderMaterial
	assert_object(material).is_not_null()
	assert_object(material.shader).is_equal(BaseMapLayer.LINE_SHADER)
	assert_float(material.get_shader_parameter("fade_low")).is_equal(BaseMapLayer.LINE_FADE_LOW)
	assert_float(material.get_shader_parameter("fade_high")).is_equal(BaseMapLayer.LINE_FADE_HIGH)
	assert_float(material.get_shader_parameter("cutoff_m")).is_equal(BaseMapLayer.LINE_CUTOFF_M)
	assert_float(material.get_shader_parameter("camera_pull")).is_equal(BaseMapLayer.LINE_CAMERA_PULL)
	assert_bool(BaseMapLayer.LINE_SHADER.code.contains("depth_draw_never")).is_true()
	assert_bool(BaseMapLayer.LINE_SHADER.code.contains("smoothstep(fade_low, fade_high, sine)")).is_true()
	layer.free()


## T-183 round 3: a label's outline is white over a dark fill and black over a light one, and the fill itself is the DXF colour.
func test_a_label_outline_is_white_over_dark_fill_and_black_over_light() -> void:
	assert_object(BaseMapLayer.outline_colour(Color(0.1, 0.1, 0.1))).is_equal(Color.WHITE)
	assert_object(BaseMapLayer.outline_colour(Color(0.9, 0.9, 0.9))).is_equal(Color.BLACK)
	# Pure red has luminance 0.2126, pure yellow 0.9278: the threshold is 0.5 on the Rec. 709 weights.
	assert_object(BaseMapLayer.outline_colour(Color(1.0, 0.0, 0.0))).is_equal(Color.WHITE)
	assert_object(BaseMapLayer.outline_colour(Color(1.0, 1.0, 0.0))).is_equal(Color.BLACK)
	var layer := BaseMapLayer.new()
	add_child(layer)
	var pair := _page(null)
	layer.set_page(pair[0], pair[1])
	var label := layer._labels[0]["label"] as Label3D
	# The text colour in `_page` is (9, 9, 9): a dark fill, so a white outline of the stated width.
	assert_int(label.outline_size).is_equal(BaseMapLayer.LABEL_OUTLINE_SIZE)
	assert_object(label.outline_modulate).is_equal(Color.WHITE)
	assert_object(label.modulate).is_equal(Color(9.0 / 255.0, 9.0 / 255.0, 9.0 / 255.0, 1.0))
	layer.free()


## T-183 round 4: the outline of a label the real layer creates is sized to a fixed screen width at its distance, so the halo does
## not shrink to a sub-pixel ring, and it keeps the colour rule. The label is inspected as `set_page` and `update_labels` leave it.
func test_a_label_outline_keeps_a_fixed_halo_width_on_the_screen_at_any_distance() -> void:
	var viewport := SubViewport.new()
	viewport.size = Vector2i(640, 360)
	add_child(viewport)
	auto_free(viewport)
	var layer := BaseMapLayer.new()
	viewport.add_child(layer)
	var pair := _page(null)
	layer.set_page(pair[0], pair[1])
	var label := layer._labels[0]["label"] as Label3D
	var anchor := layer.to_global(layer.label_anchor(0))
	var camera := Camera3D.new()
	viewport.add_child(camera)
	camera.current = true
	var pixels_per_metre_at := func(distance: float) -> float:
		return 360.0 / (2.0 * distance * tan(deg_to_rad(camera.fov) * 0.5))
	for distance: float in [250.0, 120.0, 60.0, 20.0, 5.0]:
		camera.global_position = anchor + Vector3(0.0, 0.0, distance)
		camera.look_at(anchor, Vector3.UP)
		assert_int(layer.update_labels(camera.global_position, camera)).is_equal(1)
		var wanted: int = roundi(BaseMapLayer.LABEL_HALO_PX / (label.pixel_size * pixels_per_metre_at.call(distance)))
		var size: int = clampi(wanted, BaseMapLayer.LABEL_OUTLINE_SIZE, BaseMapLayer.LABEL_OUTLINE_MAX)
		assert_int(label.outline_size).is_equal(size)
		assert_object(label.outline_modulate).is_equal(BaseMapLayer.outline_colour(label.modulate))
		if size < BaseMapLayer.LABEL_OUTLINE_MAX and size > BaseMapLayer.LABEL_OUTLINE_SIZE:
			# An unclamped outline is within half an outline step of the wanted screen width.
			var halo_px: float = float(label.outline_size) * label.pixel_size * pixels_per_metre_at.call(distance)
			assert_float(halo_px).is_between(
				BaseMapLayer.LABEL_HALO_PX - label.pixel_size * pixels_per_metre_at.call(distance) * 0.5,
				BaseMapLayer.LABEL_HALO_PX + label.pixel_size * pixels_per_metre_at.call(distance) * 0.5)
	# Far away the halo grows in font pixels and stays a readable ring; near, it never drops below the fixed minimum.
	# The text is one that stays small there even at its largest (F417): a larger one needs no wider outline.
	layer._labels[0]["height_m"] = 0.5
	camera.global_position = anchor + Vector3(0.0, 0.0, 250.0)
	camera.look_at(anchor, Vector3.UP)
	layer.update_labels(camera.global_position, camera)
	assert_int(label.outline_size).is_greater(BaseMapLayer.LABEL_OUTLINE_SIZE)
	camera.global_position = anchor + Vector3(0.0, 0.0, 5.0)
	camera.look_at(anchor, Vector3.UP)
	layer.update_labels(camera.global_position, camera)
	assert_int(label.outline_size).is_equal(BaseMapLayer.LABEL_OUTLINE_SIZE)
	layer.free()


## F417: a small text of a drawing is drawn readable from afar, no more than a few times its own height, and at its own height from near.
func test_a_far_text_is_drawn_larger_within_a_limit() -> void:
	assert_float(BaseMapLayer.drawn_height(2.5, 100.0)).is_equal(2.5)
	assert_float(BaseMapLayer.drawn_height(2.5, 2.0)).is_equal_approx(5.5, 1e-6)
	assert_float(BaseMapLayer.drawn_height(0.5, 2.0)).is_equal(0.5 * BaseMapLayer.LABEL_MAX_GROWTH)
	var viewport := SubViewport.new()
	viewport.size = Vector2i(640, 360)
	add_child(viewport)
	auto_free(viewport)
	var layer := BaseMapLayer.new()
	viewport.add_child(layer)
	var pair := _page(null)
	layer.set_page(pair[0], pair[1])
	var label := layer._labels[0]["label"] as Label3D
	var anchor := layer.to_global(layer.label_anchor(0))
	var camera := Camera3D.new()
	viewport.add_child(camera)
	for case: Array in [[250.0, true], [10.0, false]]:
		var distance: float = case[0]
		camera.global_position = anchor + Vector3(0.0, 0.0, distance)
		camera.look_at(anchor, Vector3.UP)
		layer.update_labels(camera.global_position, camera)
		var height := label.pixel_size * BaseMapLayer.LABEL_FONT_SIZE
		var on_screen := height * 360.0 / (2.0 * distance * tan(deg_to_rad(camera.fov) * 0.5))
		assert_bool(height > 2.5 + 1e-4).append_failure_message("%.2f m at %.0f m" % [height, distance]).is_equal(case[1])
		assert_float(on_screen).is_greater_equal(minf(BaseMapLayer.LABEL_LEAST_PX, 2.5 * 4.0 * on_screen / height) - 1e-3)
		# The text still stands above its place, not in the ground.
		assert_float((label.global_position - anchor).length()).is_equal_approx(BaseMapLayer.LABEL_LIFT_FRACTION * height, 1e-3)


## T-183 round 3: a label whose anchor projects inside a panel's rectangle is hidden, and the others stay shown.
func test_a_label_whose_anchor_projects_under_a_panel_is_hidden() -> void:
	var viewport := SubViewport.new()
	viewport.size = Vector2i(640, 360)
	add_child(viewport)
	auto_free(viewport)
	var camera := Camera3D.new()
	viewport.add_child(camera)
	var layer := BaseMapLayer.new()
	viewport.add_child(layer)
	var pair := _page(null)
	layer.set_page(pair[0], pair[1])
	var anchor: Vector3 = layer.label_anchor(0)
	camera.position = anchor + Vector3(0.0, 10.0, 20.0)
	camera.look_at(anchor, Vector3.UP)
	camera.current = true
	var label := layer._labels[0]["label"] as Label3D
	var pixel := camera.unproject_position(anchor)
	assert_int(layer.update_labels(camera.global_position, camera)).is_equal(1)
	assert_bool(label.visible).is_true()
	layer.set_screen_exclusions([Rect2(pixel - Vector2(30.0, 30.0), Vector2(60.0, 60.0))] as Array[Rect2])
	assert_int(layer.update_labels(camera.global_position, camera)).is_equal(0)
	assert_bool(label.visible).is_false()
	# A panel elsewhere on the view leaves the label shown.
	layer.set_screen_exclusions([Rect2(pixel + Vector2(100.0, 100.0), Vector2(10.0, 10.0))] as Array[Rect2])
	assert_int(layer.update_labels(camera.global_position, camera)).is_equal(1)
	assert_bool(label.visible).is_true()
	layer.free()


## T-183 round 3: the shell reports the part of each visible panel that lies over the 3D view, in the view's own pixels. A docked
## panel beside the view covers nothing and is left out; in Sandbox the panels float over the view, so they are reported.
func test_the_shell_reports_the_panel_parts_over_the_view() -> void:
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1600.0, 900.0)
	add_child(host)
	auto_free(host)
	var shell := (load("res://addons/coypu_shell/ui/shell/ui_shell.tscn") as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	await get_tree().process_frame
	shell.apply_preset(&"engineering")
	await get_tree().process_frame
	await get_tree().process_frame
	_check_view_exclusions(shell, "engineering")
	shell.apply_preset(&"sandbox")
	await get_tree().process_frame
	await get_tree().process_frame
	assert_int(_check_view_exclusions(shell, "sandbox")).append_failure_message(
		"no panel covers the view in Sandbox, so no label can be hidden under one"
	).is_greater(0)


func _check_view_exclusions(shell: UiShell, preset: String) -> int:
	var view := shell.view_container().get_global_rect()
	var overlapping := 0
	for id: StringName in [&"layers", &"inspector", &"timeline"]:
		var panel := shell.panel(id)
		if panel.is_visible_in_tree() and panel.get_global_rect().intersection(view).has_area():
			overlapping += 1
	# The ribbon, the status bar and the cameras float over a full-bleed view (Sandbox), so they cover it too (T-199 item 1, T-347).
	for chrome: Control in [shell.ribbon(), shell.status_bar(), shell.ribbon().view_bar()]:
		if chrome.is_visible_in_tree() and chrome.get_global_rect().intersection(view).has_area():
			overlapping += 1
	var rects := shell.view_exclusions()
	assert_int(rects.size()).append_failure_message("%s: rect count" % preset).is_equal(overlapping)
	var local := Rect2(Vector2.ZERO, view.size)
	for rect: Rect2 in rects:
		assert_bool(local.encloses(rect)).append_failure_message(
			"%s: panel rect %s lies outside the view %s" % [preset, str(rect), str(local)]
		).is_true()
	return rects.size()


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)


## A tile node is placed through `Origin`, and its labels are kept tile-local: a shift moves the node and the label anchor by the same
## delta, and neither keeps the world anchor the tile was built at (T-233).
func test_a_basemap_tile_and_its_labels_follow_a_shift_of_the_render_origin() -> void:
	var layer := BaseMapLayer.new()
	add_child(layer)
	var pair := _page(null)
	layer.set_page(pair[0], pair[1])
	var tile_node := layer.get_child(0) as Node3D
	var node_before := tile_node.position
	var label_before := layer.label_anchor(0)
	var delta := Vector3(100.0, 0.0, -50.0)
	Origin.shift_to(delta.x, delta.y, delta.z)
	assert_vector(tile_node.position).is_equal_approx(node_before - delta, Vector3(1e-4, 1e-4, 1e-4))
	assert_vector(layer.label_anchor(0)).is_equal_approx(label_before - delta, Vector3(1e-4, 1e-4, 1e-4))
	assert_bool(Origin.is_placed(tile_node)).is_true()
