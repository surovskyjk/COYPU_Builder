extends GdUnitTestSuite
## The work a user in VR cannot do without, the ground's shape and the faces the ray meets, is done even while every place the engine
## has for ordinary background tasks is taken (F547): the engine compiles its shaders there, and runs only a few such tasks at a time.

const _WAIT_S := 20.0
const _BLOCKERS := 64

var _gate: Semaphore
var _blockers: Array[int] = []


func before_test() -> void:
	_gate = Semaphore.new()
	var gate := _gate
	for i in _BLOCKERS:
		_blockers.append(WorkerThreadPool.add_task(func() -> void: gate.wait()))
	var ordinary := WorkerThreadPool.add_task(func() -> void: pass)
	_blockers.append(ordinary)
	await get_tree().create_timer(0.3).timeout
	assert_bool(WorkerThreadPool.is_task_completed(ordinary)).append_failure_message("the places are not taken").is_false()


func after_test() -> void:
	for i in _BLOCKERS:
		_gate.post()
	for task in _blockers:
		WorkerThreadPool.wait_for_task_completion(task)
	_blockers.clear()


func test_the_ground_is_built_while_the_ordinary_places_are_taken() -> void:
	var field: TerrainField = auto_free(TerrainField.new())
	var heights := PackedFloat32Array()
	heights.resize(HeightfieldMesh.SIDE * HeightfieldMesh.SIDE)
	var sources := PackedByteArray()
	sources.resize(heights.size())
	var envelope := IpcEnvelope.new()
	envelope.result = {"edge_m": 128.0, "tile_origin": [0.0, 0.0, 0.0], "source_ids": ["a"]}
	envelope.blobs = {"heights": heights, "source_index": sources}
	field._start_job(Vector3i.ZERO, envelope, 0)
	var done := await _done(field._jobs.keys()[0])
	assert_bool(done).is_true()
	if not done:
		return
	field._poll_jobs()
	assert_dict(field._ready_queue[0]["arrays"]).is_not_empty()


func test_the_ray_gets_its_faces_while_the_ordinary_places_are_taken() -> void:
	var rail: MeshInstance3D = auto_free(MeshInstance3D.new())
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, BoxMesh.new().get_mesh_arrays())
	rail.mesh = mesh
	add_child(rail)
	var pointing: XrPointingCollision = auto_free(XrPointingCollision.new())
	add_child(pointing)
	pointing.add_source("track", func() -> Array: return [{"node": rail, "entity_id": "rail"}])
	var until := Time.get_ticks_msec() + int(_WAIT_S * 1000.0)
	while pointing.built_count() == 0 and Time.get_ticks_msec() < until:
		pointing.step(Vector3.ZERO)
		await get_tree().process_frame
	assert_int(pointing.built_count()).is_equal(1)


func _done(task: int) -> bool:
	var until := Time.get_ticks_msec() + int(_WAIT_S * 1000.0)
	while not WorkerThreadPool.is_task_completed(task) and Time.get_ticks_msec() < until:
		await get_tree().process_frame
	return WorkerThreadPool.is_task_completed(task)
