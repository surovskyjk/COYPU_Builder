extends TourLiveSuite
## An assistant connected to the app opens the user's own project in the moment the tutorial does a step (T-323): the tutorial's command
## was meant for its practice project, so the backend refuses it and the own project stays as it was.

const FOLDER := "user://t323b"

var _link: IpcWebSocketClient
var _inbox: Array = []


func after_test() -> void:
	if _link != null:
		_link.close()
		_link.queue_free()
		_link = null


func _path(name: String) -> String:
	DirAccess.make_dir_recursive_absolute(FOLDER)
	var path := ProjectSettings.globalize_path(FOLDER.path_join(name))
	if FileAccess.file_exists(path):
		DirAccess.remove_absolute(path)
	return path


## The reply to `method` over the second connection.
func _ask(method: String, params: Dictionary) -> IpcEnvelope:
	var id := _link.send_request(method, params)
	var of_it := func(envelope: IpcEnvelope) -> bool: return envelope.type != "evt" and envelope.id == id
	await until(func() -> bool: return _inbox.any(of_it))
	return _inbox.filter(of_it)[0]


func _join() -> void:
	_link = IpcWebSocketClient.new()
	add_child(_link)
	_link.envelope_received.connect(func(envelope: IpcEnvelope) -> void: _inbox.append(envelope))
	_link.connect_to_url(Backend._client._peer.get_requested_url())
	await until(_link.is_open)
	var hello := await _ask("session.hello", {"client": "gdunit-second", "client_version": "0", "token": Backend._debug_session_token(), "join": "app"})
	assert_str(hello.type).append_failure_message(str(hello.error)).is_equal("res")


func test_a_step_on_its_way_never_lands_in_a_project_opened_by_another_connection(timeout := 400000) -> void:
	var own := _path("own.coypub")
	var made := await Backend.request("project.new", {"template": "tram", "base_point": {"easting": -740000.0, "northing": -1040000.0, "height": 0.0}})
	var own_id := String(made.result["project_id"])
	assert_str((await Backend.request("project.save", {"path": own})).type).is_equal("res")
	await open_scene()
	await _join()
	await make_practice("section_and_volumes")
	if is_failure():
		return
	# Another connection may not discard unsaved work, so the practice project is saved first.
	assert_str((await Backend.request("project.save", {"path": _path("practice.coypub")})).type).is_equal("res")
	assert_bool(await until(func() -> bool: return not bool(Session.project_state().get("dirty", true)))).is_true()

	var show := tour().card().button(TourCard.SHOW_ME)
	var opening := _link.send_request("project.open", {"path": own})
	show.pressed.emit()  # in the same frame: the app does not know yet
	assert_bool(tour().is_busy()).is_true()
	var opened := func(envelope: IpcEnvelope) -> bool: return envelope.type != "evt" and envelope.id == opening
	assert_bool(await until(func() -> bool: return _inbox.any(opened))).is_true()
	assert_str(_inbox.filter(opened)[0].type).append_failure_message(str(_inbox.filter(opened)[0].error)).is_equal("res")
	await get_tree().create_timer(5.0).timeout
	await until(func() -> bool: return Session.project_id() == own_id)

	var now := await _ask("project.get", {})
	assert_str(String(now.result["project_id"])).is_equal(own_id)
	assert_bool(bool(now.result["dirty"])).append_failure_message("the tour wrote into the user's own project").is_false()
	assert_array((await _ask("source.list", {})).result.get("sources", [])).is_empty()
