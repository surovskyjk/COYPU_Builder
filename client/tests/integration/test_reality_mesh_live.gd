extends GdUnitTestSuite
## A photogrammetric mesh from the file to the picture card, against the real backend (T-319): a square of 20 m with a picture, red in its
## west half and blue in its east half, is imported with its offset file, drawn at its true place with the right colours, and picked.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _FOLDER := "user://t319_mesh"
const _BASE := {"easting": -745000.0, "northing": -1025000.0, "height": 200.0}
const _HEIGHT := 201.25

var _project_ready := false


func before() -> void:
	Backend.start()
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and elapsed < _READY_TIMEOUT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	if Backend.state() != Backend.State.READY:
		return
	var created := await Backend.request("project.new", {"crs": "EPSG:5514", "base_point": _BASE})
	_project_ready = created.type == "res"
	Origin.set_base_point(_BASE["easting"], _BASE["northing"], _BASE["height"])


func after() -> void:
	Session._drop_project_caches()
	Backend.shutdown()
	Origin.clear_base_point()
	for file in DirAccess.get_files_at(_FOLDER):
		DirAccess.remove_absolute(_FOLDER.path_join(file))
	DirAccess.remove_absolute(_FOLDER)


func _write(file: String, text: String) -> void:
	var out := FileAccess.open(_FOLDER.path_join(file), FileAccess.WRITE)
	out.store_string(text)
	out.close()


func _write_mesh() -> String:
	DirAccess.make_dir_recursive_absolute(_FOLDER)
	var picture := Image.create_empty(128, 128, false, Image.FORMAT_RGB8)
	picture.fill_rect(Rect2i(0, 0, 64, 128), Color.RED)
	picture.fill_rect(Rect2i(64, 0, 64, 128), Color.BLUE)
	picture.save_png(_FOLDER.path_join("yard.png"))
	_write("yard.mtl", "newmtl yard\nmap_Kd yard.png\n")
	_write("yard.obj", "mtllib yard.mtl\nv 0 0 1.25\nv 20 0 1.25\nv 20 20 1.25\nv 0 20 1.25\nvt 0 0\nvt 1 0\nvt 1 1\nvt 0 1\nusemtl yard\nf 1/1 2/2 3/3 4/4\n")
	_write("yard.xyz", "-744990 -1024990 200\n")
	return ProjectSettings.globalize_path(_FOLDER.path_join("yard.obj"))


func test_an_imported_mesh_is_drawn_and_picked_where_it_lies() -> void:
	if not _project_ready:
		fail("the backend did not start a project")
		return
	var imported := await Backend.request("import.run", {"path": _write_mesh(), "kind": "reality_mesh", "settings": {"horizontal_crs": "EPSG:5514"}}, 60.0)
	assert_str(imported.type).append_failure_message(str(imported.error)).is_equal("res")
	var viewport: SubViewport = auto_free(SubViewport.new())
	viewport.size = Vector2i(640, 640)
	add_child(viewport)
	var camera := Camera3D.new()
	viewport.add_child(camera)
	var field: RealityMeshField = auto_free(RealityMeshField.new())
	field.set_camera(camera)
	viewport.add_child(field)
	# over the middle of the east half, north up
	var over := Origin.local_of(PackedFloat64Array([25.0, 31.25, -20.0]))
	camera.look_at_from_position(over, over + Vector3.DOWN, Vector3.FORWARD)
	field.relist()
	var elapsed := 0.0
	while (not field.settled() or field.drawn_tiles() == 0) and elapsed < 60.0:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	assert_int(field.drawn_triangles()).is_equal(2)
	var node := field.tile_node(String(field.meshes()[0]["id"]), 0)
	var arrays := node.mesh.surface_get_arrays(0)
	var picture := ((node.material_override as ShaderMaterial).get_shader_parameter(&"picture") as Texture2D).get_image()
	picture.clear_mipmaps()
	var corners: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
	assert_int(corners.size()).is_greater_equal(4)
	for index in corners.size():
		var at := Origin.render_to_base(node.to_global(corners[index]))
		var east := at[0] > 20.0
		assert_float(at[0]).is_equal_approx(30.0 if east else 10.0, 1e-3)
		assert_float(at[1]).is_equal_approx(_HEIGHT - 200.0, 1e-3)
		assert_float(minf(absf(at[2] + 10.0), absf(at[2] + 30.0))).is_less(1e-3)
		var uv := (arrays[Mesh.ARRAY_TEX_UV] as PackedVector2Array)[index]
		var pixel := picture.get_pixel(clampi(int(uv.x * picture.get_width()), 0, picture.get_width() - 1), clampi(int(uv.y * picture.get_height()), 0, picture.get_height() - 1))
		assert_float(pixel.b if east else pixel.r).append_failure_message("%s at %s" % [pixel, uv]).is_greater(0.8)
		assert_float(pixel.r if east else pixel.b).is_less(0.2)
	var point: PackedFloat64Array = await field.pick(camera, Vector2(320.0, 320.0))
	assert_int(point.size()).is_equal(3)
	assert_float(point[0]).is_equal_approx(-744975.0, 0.05)
	assert_float(point[1]).is_equal_approx(-1024980.0, 0.05)
	assert_float(point[2]).is_equal_approx(_HEIGHT, 1e-3)
