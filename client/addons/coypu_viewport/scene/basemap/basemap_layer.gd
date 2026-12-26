class_name BaseMapLayer
extends Node3D
## The base map of a DXF source (T-183, Part C; Contract 5), drawn in the 3D view from the pages of `basemap.get`. Each tile is one
## node at the tile's origin with three parts: its lines, an `ArrayMesh` of `PRIMITIVE_LINES` with a vertex colour per vertex and lifted
## by [constant LINE_LIFT_M], so a draped line never flickers into the ground; its points, a `MultiMesh` of one marker each; and its
## texts, a `Label3D` each, billboarded.
##
## The layers the user hides are left out of the index buffer, the point instances and the labels: [method set_hidden_layers] rebuilds
## the tiles. Labels are chosen across all tiles: [method update_labels] shows the [constant LABEL_LIMIT] nearest to the camera within
## [constant LABEL_RADIUS_M]. The payload decoding is static, so the tests check it on synthetic pages.

const LABEL_LIMIT := 2000
const LABEL_RADIUS_M := 300.0
const LINE_LIFT_M := 0.05
## The line shader's constants (basemap_line.gdshader): the pull toward the camera, the sine of elevation at which a line starts to fade
## and is full, and the distance beyond which a line is gone.
const LINE_SHADER: Shader = preload("res://addons/coypu_viewport/scene/basemap/basemap_line.gdshader")
const LINE_CAMERA_PULL := 0.001
const LINE_FADE_LOW := 0.03
const LINE_FADE_HIGH := 0.05
const LINE_CUTOFF_M := 20000.0
## A label's centre sits this fraction of its height above its anchor, so its bottom edge clears the ground (T-183 round 2).
const LABEL_LIFT_FRACTION := 0.75
const POINT_RADIUS_M := 0.5
const LABEL_FONT_SIZE := 32
## The outline round each label keeps it readable over any ground colour. Its colour is white over a dark fill and black over a light one
## (see [method outline_colour]). Label3D measures the outline in font pixels, which the label's pixel size scales to the world, so at a
## distance a fixed outline is a sub-pixel ring. The outline is therefore sized each refresh to LABEL_HALO_PX on the screen, between
## LABEL_OUTLINE_SIZE and LABEL_OUTLINE_MAX font pixels.
const LABEL_OUTLINE_SIZE := 8
const LABEL_OUTLINE_MAX := 32
const LABEL_HALO_PX := 2.0
## A drawing's text has the height it has on the drawing, so a small one is a speck in the 3D view (F417). Each refresh it is drawn at least
## LABEL_LEAST_PX high on the screen, but never more than LABEL_MAX_GROWTH times its own height, so that a dense drawing stays apart.
const LABEL_LEAST_PX := 11.0
const LABEL_MAX_GROWTH := 4.0
## Under MSAA the terrain is a transparent surface drawn in the order of its render priority (0), then its distance, so the base map
## takes priority 1 to be drawn after it. The depth test stays on, so a line or label behind a hill is still hidden.
const BASEMAP_RENDER_PRIORITY := 1
const LABEL_OUTLINE_RENDER_PRIORITY := 1
const LABEL_RENDER_PRIORITY := 2
const DEFAULT_PAGE_BYTES := 8 * 1024 * 1024

var _layer_names: PackedStringArray = PackedStringArray()
var _hidden_names: PackedStringArray = PackedStringArray()  # the layers the user hides, by name
var _hidden: Dictionary = {}          # layer index -> true, for the layers the user hides, resolved from the names
var _tiles: Array[Dictionary] = []    # per tile: node, tile (its decoded arrays), lines, points, labels (Array of Label3D)
var _labels: Array[Dictionary] = []   # per text, across the tiles: label (Label3D), node (its tile), local (Vector3), layer (int)
## The rectangles, in the 3D view's pixels, that a panel covers: a label whose anchor projects inside one is hidden.
var _screen_exclusions: Array[Rect2] = []
var _loading := 0  # the pages in flight (T-235)


## Decodes one page of `basemap.get` into one dictionary of arrays per tile (origin, lines, points and texts). The indices of
## the segments are made tile-local, and the lines are lifted by [constant LINE_LIFT_M]. `blobs` are as the envelope decoded them;
## the `uint16` layer indices arrive as raw bytes and are read here.
static func page_tiles(result: Dictionary, blobs: Dictionary) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	var line_xyz: PackedVector3Array = blobs.get("line_xyz", PackedVector3Array())
	var line_rgba: PackedByteArray = blobs.get("line_rgba", PackedByteArray())
	var segments: PackedInt32Array = blobs.get("segments", PackedInt32Array())
	var segment_layer: PackedInt32Array = u16_array(blobs.get("segment_layer", PackedByteArray()))
	var point_xyz: PackedVector3Array = blobs.get("point_xyz", PackedVector3Array())
	var point_rgba: PackedByteArray = blobs.get("point_rgba", PackedByteArray())
	var point_layer: PackedInt32Array = u16_array(blobs.get("point_layer", PackedByteArray()))
	var text_xyz: PackedVector3Array = blobs.get("text_xyz", PackedVector3Array())
	var text_rgba: PackedByteArray = blobs.get("text_rgba", PackedByteArray())
	var text_layer: PackedInt32Array = u16_array(blobs.get("text_layer", PackedByteArray()))
	var text_height: PackedFloat32Array = blobs.get("text_height", PackedFloat32Array())
	var text_rotation: PackedFloat32Array = blobs.get("text_rotation", PackedFloat32Array())
	for info: Dictionary in result.get("tiles", []):
		var vertex_start: int = int(info["vertex_start"])
		var vertex_count: int = int(info["vertex_count"])
		var segment_start: int = int(info["segment_start"])
		var segment_count: int = int(info["segment_count"])
		var point_start: int = int(info["point_start"])
		var point_count: int = int(info["point_count"])
		var text_start: int = int(info["text_start"])
		var text_count: int = int(info["text_count"])
		var local_segments := PackedInt32Array()
		var local_segment_layer := PackedInt32Array()
		for index: int in range(2 * segment_count):
			local_segments.append(segments[2 * segment_start + index] - vertex_start)
		for index: int in range(segment_count):
			local_segment_layer.append(segment_layer[segment_start + index])
		var lines := PackedVector3Array()
		var line_colour := PackedColorArray()
		for index: int in range(vertex_count):
			lines.append(line_xyz[vertex_start + index] + Vector3(0.0, LINE_LIFT_M, 0.0))
			line_colour.append(colour_at(line_rgba, vertex_start + index))
		var points := PackedVector3Array()
		var point_colour := PackedColorArray()
		var point_layers := PackedInt32Array()
		for index: int in range(point_count):
			points.append(point_xyz[point_start + index])
			point_colour.append(colour_at(point_rgba, point_start + index))
			point_layers.append(point_layer[point_start + index])
		var anchors := PackedVector3Array()
		var text_colour := PackedColorArray()
		var text_layers := PackedInt32Array()
		var heights := PackedFloat32Array()
		var rotations := PackedFloat32Array()
		var strings: Array = info.get("texts", [])
		for index: int in range(text_count):
			anchors.append(text_xyz[text_start + index])
			text_colour.append(colour_at(text_rgba, text_start + index))
			text_layers.append(text_layer[text_start + index])
			heights.append(text_height[text_start + index])
			rotations.append(text_rotation[text_start + index])
		var origin: Array = info["origin"]
		out.append({
			"origin": Vector3(float(origin[0]), float(origin[1]), float(origin[2])),
			"anchor": Origin.anchor_of(origin),
			"line_xyz": lines,
			"line_colour": line_colour,
			"segments": local_segments,
			"segment_layer": local_segment_layer,
			"point_xyz": points,
			"point_colour": point_colour,
			"point_layer": point_layers,
			"text_xyz": anchors,
			"text_colour": text_colour,
			"text_layer": text_layers,
			"text_height": heights,
			"text_rotation": rotations,
			"texts": PackedStringArray(strings),
		})
	return out


## The index pairs of the segments whose layer is not hidden, flattened as the `ArrayMesh` index buffer wants them.
static func visible_segments(segments: PackedInt32Array, segment_layer: PackedInt32Array, hidden: Dictionary) -> PackedInt32Array:
	var out := PackedInt32Array()
	for index: int in range(segment_layer.size()):
		if hidden.has(segment_layer[index]):
			continue
		out.append(segments[2 * index])
		out.append(segments[2 * index + 1])
	return out


## The indices of the at most `limit` anchors nearest to `camera` within `radius` metres, nearest first.
static func nearest_labels(anchors: PackedVector3Array, camera: Vector3, limit: int, radius: float) -> PackedInt32Array:
	var found: Array = []
	for index: int in range(anchors.size()):
		var distance: float = anchors[index].distance_to(camera)
		if distance <= radius:
			found.append([distance, index])
	found.sort_custom(func(a: Array, b: Array) -> bool: return a[0] < b[0])
	var out := PackedInt32Array()
	for entry: Array in found.slice(0, limit):
		out.append(entry[1])
	return out


static func u16_array(raw: PackedByteArray) -> PackedInt32Array:
	var out := PackedInt32Array()
	out.resize(raw.size() / 2)
	for index: int in range(out.size()):
		out[index] = raw[2 * index] | (raw[2 * index + 1] << 8)
	return out


static func colour_at(rgba: PackedByteArray, index: int) -> Color:
	return Color(rgba[4 * index] / 255.0, rgba[4 * index + 1] / 255.0, rgba[4 * index + 2] / 255.0)


## The layer names of a page, in the index order its layer indices use.
func layer_names() -> PackedStringArray:
	return _layer_names


func tile_count() -> int:
	return _tiles.size()


func label_count() -> int:
	return _labels.size()


func visible_label_count() -> int:
	var count := 0
	for label: Dictionary in _labels:
		if (label["label"] as Label3D).visible:
			count += 1
	return count


## The line index count the tiles draw (the segments of every visible layer, two per segment).
func drawn_index_count() -> int:
	var count := 0
	for record: Dictionary in _tiles:
		var mesh_instance := record["lines"] as MeshInstance3D
		if mesh_instance.mesh != null and mesh_instance.mesh.get_surface_count() > 0:
			count += mesh_instance.mesh.surface_get_array_index_len(0)
	return count


func drawn_point_count() -> int:
	var count := 0
	for record: Dictionary in _tiles:
		count += (record["points"] as MultiMeshInstance3D).multimesh.visible_instance_count
	return count


## Adds the tiles of one page to the layer and draws them. Returns how many tiles the page added.
func set_page(result: Dictionary, blobs: Dictionary) -> int:
	var names := PackedStringArray()
	for layer: Dictionary in result.get("layers", []):
		names.append(String(layer["name"]))
	if not names.is_empty():
		_layer_names = names
		_resolve_hidden()
	var decoded := page_tiles(result, blobs)
	for tile: Dictionary in decoded:
		_tiles.append(_make_tile(tile))
	_update_hidden_layers()
	return decoded.size()


## Coroutine. Loads every page of a base map from the session (`basemap.get`), one page after the next, and draws each as it
## arrives. Returns the number of tiles loaded, or -1 when a page is refused (the layer keeps the pages it had).
func load_source(session: Object, source_id: String, max_bytes: int = DEFAULT_PAGE_BYTES) -> int:
	var offset := 0
	var loaded := 0
	while true:
		_loading += 1
		var envelope: IpcEnvelope = await session.fetch_basemap_page(source_id, offset, max_bytes)
		_loading -= 1
		if envelope.type != "res":
			return -1
		loaded += set_page(envelope.result, envelope.blobs)
		var next: Variant = envelope.result.get("next_offset")
		if next == null:
			break
		offset = int(next)
	return loaded


## True when no page is in flight (T-235, [ViewSettle]): a page is drawn as it arrives, so a page received is a page built.
func settled() -> bool:
	return _loading == 0


func settle_name() -> String:
	return "basemap"


## Hides the named layers (the DXF layers of the source) and shows the others. The names are kept, so a page that arrives later is
## drawn with them hidden too.
func set_hidden_layers(names: PackedStringArray) -> void:
	_hidden_names = names
	_resolve_hidden()
	_update_hidden_layers()


## Frees every tile and label of the layer; the next pages start from nothing.
func clear() -> void:
	for record: Dictionary in _tiles:
		(record["node"] as Node3D).queue_free()
	_tiles.clear()
	_labels.clear()


func _resolve_hidden() -> void:
	_hidden.clear()
	for index: int in range(_layer_names.size()):
		if _hidden_names.has(_layer_names[index]):
			_hidden[index] = true


## Shows the labels nearest to `camera` (in the layer's own space) and hides the rest.
func update_labels(camera: Vector3, projector: Camera3D = null) -> int:
	var eligible: Array[int] = []
	var anchors := PackedVector3Array()
	for index: int in range(_labels.size()):
		var entry: Dictionary = _labels[index]
		(entry["label"] as Label3D).visible = false
		if not _hidden.has(entry["layer"]):
			eligible.append(index)
			anchors.append(_label_anchor(entry))
	var shown := 0
	for chosen: int in nearest_labels(anchors, camera, LABEL_LIMIT, LABEL_RADIUS_M):
		var entry: Dictionary = _labels[eligible[chosen]]
		if projector != null and _under_exclusion(projector, anchors[chosen]):
			continue
		var label := entry["label"] as Label3D
		label.visible = true
		if projector != null:
			_size_text(entry, projector, to_global(anchors[chosen]))
			_size_outline(label, projector, to_global(anchors[chosen]))
		shown += 1
	return shown


## A label's anchor in the layer's space, now: its tile's position (which moves when the render origin shifts, T-233) plus the offset
## the tile gave it. Kept tile-local so that a shift cannot leave a stale world anchor behind.
func label_anchor(index: int) -> Vector3:
	return _label_anchor(_labels[index])


func _label_anchor(entry: Dictionary) -> Vector3:
	return (entry["node"] as Node3D).position + (entry["local"] as Vector3)


static func _pixels_per_metre(projector: Camera3D, distance: float) -> float:
	var view_height := projector.get_viewport().get_visible_rect().size.y
	if projector.projection == Camera3D.PROJECTION_ORTHOGONAL:
		return view_height / projector.size
	return view_height / (2.0 * distance * tan(deg_to_rad(projector.fov) * 0.5)) if distance > 0.0 else 0.0


## The height a text of `height_m` is drawn with where one metre is `pixels_per_metre` on the screen (F417).
static func drawn_height(height_m: float, pixels_per_metre: float) -> float:
	if pixels_per_metre <= 0.0:
		return height_m
	return clampf(LABEL_LEAST_PX / pixels_per_metre, height_m, height_m * LABEL_MAX_GROWTH)


## Draws a text at its readable height, its bottom edge as far above the ground as before.
func _size_text(entry: Dictionary, projector: Camera3D, anchor: Vector3) -> void:
	var label := entry["label"] as Label3D
	var height_m := drawn_height(float(entry["height_m"]), _pixels_per_metre(projector, projector.global_position.distance_to(anchor)))
	label.pixel_size = height_m / float(LABEL_FONT_SIZE)
	label.position = (entry["local"] as Vector3) + _lift(height_m, label.rotation.z)


static func _lift(height_m: float, angle: float) -> Vector3:
	return Vector3(0.0, LABEL_LIFT_FRACTION * height_m, 0.0).rotated(Vector3.BACK, angle)


## Sizes a label's outline so that its halo is [constant LABEL_HALO_PX] wide on the screen at the label's distance.
func _size_outline(label: Label3D, projector: Camera3D, anchor: Vector3) -> void:
	var distance := projector.global_position.distance_to(anchor)
	var pixels_per_metre := _pixels_per_metre(projector, distance)
	if pixels_per_metre <= 0.0:
		return
	var wanted := roundi(LABEL_HALO_PX / (label.pixel_size * pixels_per_metre))
	var size := clampi(wanted, LABEL_OUTLINE_SIZE, LABEL_OUTLINE_MAX)
	if label.outline_size != size:
		label.outline_size = size


## Gives the rectangles that the panels cover in the 3D view's pixels. The labels are chosen again on the next [method update_labels].
func set_screen_exclusions(rects: Array[Rect2]) -> void:
	_screen_exclusions = rects.duplicate()


func _under_exclusion(projector: Camera3D, anchor: Vector3) -> bool:
	if _screen_exclusions.is_empty() or projector.is_position_behind(to_global(anchor)):
		return false
	var pixel := projector.unproject_position(to_global(anchor))
	for rect: Rect2 in _screen_exclusions:
		if rect.has_point(pixel):
			return true
	return false


## The outline of a label: white over a dark fill, black over a light one, by the Rec. 709 luminance of the fill.
static func outline_colour(fill: Color) -> Color:
	var luminance := 0.2126 * fill.r + 0.7152 * fill.g + 0.0722 * fill.b
	return Color.WHITE if luminance < 0.5 else Color.BLACK


func _make_tile(tile: Dictionary) -> Dictionary:
	var node := Node3D.new()
	add_child(node)
	Origin.place(node, tile["anchor"])
	var lines := MeshInstance3D.new()
	lines.material_override = _line_material()
	node.add_child(lines)
	var points := MultiMeshInstance3D.new()
	points.multimesh = _point_multimesh(tile["point_xyz"], tile["point_colour"])
	points.material_override = _point_material()
	node.add_child(points)
	var labels: Array[Label3D] = []
	var texts: PackedStringArray = tile["texts"]
	for index: int in range(texts.size()):
		var label := Label3D.new()
		DataText.show_3d(label, texts[index])
		var anchor: Vector3 = tile["text_xyz"][index]
		var height_m := float(tile["text_height"][index])
		var angle := deg_to_rad(float(tile["text_rotation"][index]))
		label.position = anchor + _lift(height_m, angle)
		label.pixel_size = height_m / float(LABEL_FONT_SIZE)
		label.font_size = LABEL_FONT_SIZE
		label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		label.modulate = tile["text_colour"][index]
		label.outline_size = LABEL_OUTLINE_SIZE
		label.outline_modulate = outline_colour(label.modulate)
		label.outline_render_priority = LABEL_OUTLINE_RENDER_PRIORITY
		label.render_priority = LABEL_RENDER_PRIORITY
		label.rotation.z = deg_to_rad(float(tile["text_rotation"][index]))
		label.visible = false
		node.add_child(label)
		labels.append(label)
		_labels.append({"label": label, "node": node, "local": anchor, "height_m": height_m, "layer": int(tile["text_layer"][index])})
	return {"node": node, "tile": tile, "lines": lines, "points": points, "labels": labels}


func _update_hidden_layers() -> void:
	for record: Dictionary in _tiles:
		var tile: Dictionary = record["tile"]
		var lines := record["lines"] as MeshInstance3D
		var mesh := ArrayMesh.new()
		var indices := visible_segments(tile["segments"], tile["segment_layer"], _hidden)
		if not indices.is_empty():
			var arrays: Array = []
			arrays.resize(Mesh.ARRAY_MAX)
			arrays[Mesh.ARRAY_VERTEX] = tile["line_xyz"]
			arrays[Mesh.ARRAY_COLOR] = tile["line_colour"]
			arrays[Mesh.ARRAY_INDEX] = indices
			mesh.add_surface_from_arrays(Mesh.PRIMITIVE_LINES, arrays)
		lines.mesh = mesh
		var points := record["points"] as MultiMeshInstance3D
		var shown := _visible_point_indices(tile["point_layer"])
		points.multimesh.visible_instance_count = shown.size()
		for slot: int in range(shown.size()):
			var source: int = shown[slot]
			points.multimesh.set_instance_transform(slot, Transform3D(Basis(), tile["point_xyz"][source]))
			points.multimesh.set_instance_color(slot, tile["point_colour"][source])
	for entry: Dictionary in _labels:
		(entry["label"] as Label3D).visible = false


func _visible_point_indices(point_layer: PackedInt32Array) -> PackedInt32Array:
	var out := PackedInt32Array()
	for index: int in range(point_layer.size()):
		if not _hidden.has(point_layer[index]):
			out.append(index)
	return out


static func _point_multimesh(points: PackedVector3Array, colours: PackedColorArray) -> MultiMesh:
	var sphere := SphereMesh.new()
	sphere.radius = POINT_RADIUS_M
	sphere.height = 2.0 * POINT_RADIUS_M
	var multimesh := MultiMesh.new()
	multimesh.transform_format = MultiMesh.TRANSFORM_3D
	multimesh.use_colors = true
	multimesh.mesh = sphere
	multimesh.instance_count = points.size()
	for index: int in range(points.size()):
		multimesh.set_instance_transform(index, Transform3D(Basis(), points[index]))
		multimesh.set_instance_color(index, colours[index])
	return multimesh


static func _line_material() -> ShaderMaterial:
	var material := ShaderMaterial.new()
	material.shader = LINE_SHADER
	material.set_shader_parameter("camera_pull", LINE_CAMERA_PULL)
	material.set_shader_parameter("fade_low", LINE_FADE_LOW)
	material.set_shader_parameter("fade_high", LINE_FADE_HIGH)
	material.set_shader_parameter("cutoff_m", LINE_CUTOFF_M)
	material.render_priority = BASEMAP_RENDER_PRIORITY
	return material


static func _point_material() -> StandardMaterial3D:
	var material := StandardMaterial3D.new()
	material.vertex_color_use_as_albedo = true
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.render_priority = BASEMAP_RENDER_PRIORITY
	return material
