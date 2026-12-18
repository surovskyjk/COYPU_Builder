class_name MeshFaces
extends RefCounted
## The triangles of a built mesh, kept on the CPU for VR's pointing collision (T-238 A, contract 3).
##
## Reading a mesh's arrays back ([method Mesh.surface_get_arrays]) copies them from the graphics card on the Forward+ renderer: with
## the track's chunks read back, the pointing collision's p99 on the target PC was 11 ms a frame of the main thread. So a builder whose
## meshes VR points at keeps the vertex and index arrays it uploaded, as metadata of the mesh. A packed array is shared, not copied,
## so keeping it costs only the memory of the arrays that would otherwise be freed after the upload.

const META := &"cpu_faces"


## Keeps `vertices` and `indices` (a triangle list; empty for unindexed vertices) as one more set of `mesh`'s triangles.
static func keep(mesh: Mesh, vertices: PackedVector3Array, indices: PackedInt32Array) -> void:
	var kept: Array = (mesh.get_meta(META) as Array).duplicate() if mesh.has_meta(META) else []
	kept.append([vertices, indices])
	mesh.set_meta(META, kept)


## The kept sets of `mesh`'s triangles, `[[vertices, indices], ...]`, or an empty array when its builder kept none.
static func kept(mesh: Mesh) -> Array:
	if mesh == null or not mesh.has_meta(META):
		return []
	return mesh.get_meta(META) as Array
