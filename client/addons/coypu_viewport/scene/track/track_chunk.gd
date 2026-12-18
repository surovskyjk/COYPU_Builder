class_name TrackChunk
extends Node3D
## One `(chunk_index, surface)` mesh from T-120's `alignment.track_mesh` blobs, wrapping a single child
## `MeshInstance3D` built from them (ADR 0001/0007: the client assembles geometry the backend already
## computed, it never derives it). Vertices/normals/uvs/indices arrive already tile-local and in Godot
## axes -- they go into the `ArrayMesh` unchanged.
##
## **ADR 0004**: the tile origin is placed through [Origin] (ADR 0026 §3, T-233) at its float64 anchor, and the
## arrays are never folded into the origin: the vertices stay tile-local, so nothing is double-applied.

var _station_start := 0.0
var _station_end := 0.0
var _surface := ""


## `info` is one `TrackMeshChunkInfo` dictionary, as decoded from the `alignment.track_mesh` envelope's
## `result.chunks` entries. `vertices`/`normals`/`uvs`/`indices` are the matching
## `vertices_<i>_<surface>`/`normals_<i>_<surface>`/`uvs_<i>_<surface>`/`indices_<i>_<surface>` blobs,
## already decoded to packed arrays by the caller (uvs need converting from the flat float blob to
## `PackedVector2Array` first -- see `TrackCorridor._decode_uvs`).
static func build(
	info: Dictionary,
	vertices: PackedVector3Array,
	normals: PackedVector3Array,
	uvs: PackedVector2Array,
	indices: PackedInt32Array,
	material: Material
) -> TrackChunk:
	var chunk := TrackChunk.new()
	var chunk_index := int(info.get("chunk_index", 0))
	chunk._surface = str(info.get("surface", ""))
	chunk._station_start = float(info.get("station_start", 0.0))
	chunk._station_end = float(info.get("station_end", 0.0))
	chunk.name = "Chunk%d_%s" % [chunk_index, chunk._surface]

	Origin.place(chunk, Origin.anchor_of(info.get("tile_origin", [0.0, 0.0, 0.0])))

	var arrays: Array = []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = vertices
	arrays[Mesh.ARRAY_NORMAL] = normals
	arrays[Mesh.ARRAY_TEX_UV] = uvs
	arrays[Mesh.ARRAY_INDEX] = indices

	var array_mesh := ArrayMesh.new()
	array_mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	array_mesh.surface_set_material(0, material)
	# T-238 A: VR's pointing collision reads the triangles from here, not back from the graphics card.
	MeshFaces.keep(array_mesh, vertices, indices)

	var mesh_instance := MeshInstance3D.new()
	mesh_instance.name = "Mesh"
	mesh_instance.mesh = array_mesh
	chunk.add_child(mesh_instance)

	return chunk


## Diagnostics (T-144 C): draws this surface with `material` (a [TrackDiagnostics] material), or with its own look when null. The
## diagnostics overlay casts no shadow, so the look and the shadow both go back to normal at null.
func set_diagnostics(material: Material) -> void:
	var mesh := get_node("Mesh") as MeshInstance3D
	mesh.material_override = material
	mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF if material != null else GeometryInstance3D.SHADOW_CASTING_SETTING_ON


func station_start() -> float:
	return _station_start


func station_end() -> float:
	return _station_end


## Moves the station range by `delta` (T-196): the chunk was re-keyed after a span patch moved the stations after the span.
func shift_stations(delta: float) -> void:
	_station_start += delta
	_station_end += delta


func surface() -> String:
	return _surface
