extends TourLiveSuite
## VR on the sample, which has no terrain (T-326, acceptance 4, 5 and 7), in the app's own scene on a real backend with a scripted headset:
## it begins beside the train, a jump lands, a remark is made on the ground, the tour's ground changes nothing in the project, and entering
## and leaving again and again leaves nothing behind.

const ROUNDS := 10


func after() -> void:
	if is_instance_valid(main) and main.xr_session().is_in_vr():
		main.xr_session().leave()
	MockXRInterface.unregister()
	await super.after()


func open_scene() -> void:
	await super.open_scene()
	main.library_editor().thumbnails().set_renderer(func(_entry: Dictionary) -> Image: return null)


func _rig() -> XrRig:
	return main.xr_session().rig()


func _state() -> Dictionary:
	return (await Backend.request("project.get", {})).result


func test_vr_begins_beside_the_train_and_jumps_and_remarks_land(timeout := 300000) -> void:
	MockXRInterface.register(true).set_head(Transform3D(Basis(), Vector3(0.0, 1.7, 0.0)))
	await open_scene()
	await until(func() -> bool: return shell().start_page().visible)
	await press(shell().start_page().sample_button())
	assert_bool(await until(func() -> bool: return tour().registry().holds("in_sample") and _rig().subject() != null)).is_true()
	assert_bool(Session.sources().any(func(source: Dictionary) -> bool: return source.get("kind") == "terrain")).is_false()
	var before := await _state()
	assert_bool(main.xr_session().enter()).is_true()
	await frames(10)
	await _still()  # what a ray can hit is built a few milliseconds a frame
	var rig := _rig()
	var head := rig.head_position64()
	assert_bool(XrWalkMode.is_in_train(rig, Origin.local(head[0], head[1] - 0.7, head[2]), 0.5)).is_false()
	var front := Origin.render_to_base(XrCabMode.eye_transform(rig.subject()).origin)
	assert_float(Origin.length64(Origin.diff64(front, head))).is_less(30.0)
	assert_float(absf(angle_difference(rig.head_yaw(), atan2(head[0] - front[0], head[2] - front[2])))).is_less(0.02)
	rig.set_mode(XrRig.Mode.WALK)
	var arc := TeleportArc.trace(rig.head_render(), Vector3(-0.8, 0.1, 0.6), rig.cast)
	assert_bool(arc["valid"]).is_true()
	rig.walk().teleport_to(rig, Origin.render_to_base(arc["hit"]["position"]))
	rig.tour().start(rig, XrTourChapters.Chapter.TRACK)
	await frames(5)
	assert_object(rig.tour().ground()).is_not_null()
	rig.tour().end(rig)
	await frames(5)
	assert_dict(await _state()).is_equal(before)
	main.xr_markup()._snapshot.use_seams(func(_layer: int) -> Image: return LiveMarkup.noise(64, 64), func() -> Image: return null)
	# A remark where the ray meets the ground, a good way beyond the track's body.
	var hit: Dictionary = main.pick_ray(rig.head_render(), Vector3(-0.8, -0.06, 0.6))
	assert_str(hit["kind"]).is_equal("level")
	rig.panel().ui().button("Markup").pressed.emit()
	assert_bool(main.xr_markup().press(hit)).is_true()
	var page := rig.panel().ui().markup_page()
	page.button_of(XrMarkupTool.CATEGORIES[0]).pressed.emit()
	page.button_of(XrMarkupTool.TEXTS[0]).pressed.emit()
	assert_str(await main.xr_markup().save()).is_not_empty()
	assert_array((await Backend.request("review.list", {})).result["topics"]).has_size(1)
	main.xr_markup().set_on(false)
	main.xr_session().leave()


## Waits until the scene has built what it streams in: the same number of nodes for three seconds, at most two minutes. Counted in time and not
## in frames, since frames pass quickly without a screen and the backend's answers do not.
func _still() -> void:
	var nodes := 0
	var since := Time.get_ticks_msec()
	var limit := since + 120000
	while Time.get_ticks_msec() < limit:
		await get_tree().process_frame
		var now := int(Performance.get_monitor(Performance.OBJECT_NODE_COUNT))
		if now != nodes:
			nodes = now
			since = Time.get_ticks_msec()
		elif Time.get_ticks_msec() - since >= 3000:
			return


func test_entering_and_leaving_leaves_nothing_behind(timeout := 300000) -> void:
	var session: XrSession = main.xr_session()
	var counts: Array[Vector3i] = []
	await _still()
	for round_ in ROUNDS + 2:
		assert_bool(session.enter()).is_true()
		await frames(6)
		_rig().set_mode([XrRig.Mode.CAB, XrRig.Mode.WALK, XrRig.Mode.TABLE][round_ % 3])
		_rig().tour().start(_rig(), XrTourChapters.Chapter.TRACK)
		await frames(6)
		if round_ < 3:  # the first round of each mode builds, a few milliseconds a frame, what the next ones find
			await _still()
		session.leave()
		await frames(6)
		counts.append(Vector3i(int(Performance.get_monitor(Performance.OBJECT_COUNT)), int(Performance.get_monitor(Performance.OBJECT_NODE_COUNT)),
				int(Performance.get_monitor(Performance.OBJECT_ORPHAN_NODE_COUNT))))
	# The first three rounds make what is kept for the next.
	print("T-326 live: objects, nodes and orphans after each round of VR: %s" % str(counts))
	assert_int(counts[-1].x - counts[2].x).is_less(ROUNDS * 3)
	assert_int(counts[-1].y).is_equal(counts[3].y)
	assert_int(counts[-1].z).is_equal(counts[2].z)
