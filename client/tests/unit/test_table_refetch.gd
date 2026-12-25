extends GdUnitTestSuite
## The session fetches a changed design's frame table again (F404): `section.assign` changes a design and not its summary, so no reader
## asked for the dropped table. One request goes out for a table, whoever waits for it, and an answer from before a change is not kept.

const _ID := "f404-design"

signal _released()

var _asked: Array[Dictionary] = []
var _held := false
var _failing := false
var _errors: Array[String] = []


func before_test() -> void:
	_asked = []
	_held = false
	_failing = false
	_errors = []
	EventBus.backend_error.connect(_on_error)
	Session.set_mirror_request_override(func(_method: String, _params: Dictionary) -> IpcEnvelope: return _refused())
	Session.set_table_request_override(_answer)


func after_test() -> void:
	EventBus.backend_error.disconnect(_on_error)
	Session.set_table_request_override(Callable())
	Session._drop_project_caches()
	await get_tree().process_frame
	await get_tree().process_frame
	Session.set_mirror_request_override(Callable())


func _on_error(code: String, _message: String) -> void:
	_errors.append(code)


static func _refused() -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "err"
	envelope.error = {"code": "E_BUSY", "message": "busy"}
	return envelope


func _answer(params: Dictionary) -> IpcEnvelope:
	_asked.append(params)
	var number := _asked.size()
	if _held:
		await _released
	if _failing:
		return _refused()
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = {"alignment_id": params["alignment_id"], "row_count": number}
	return envelope


func _changed(key := "changed") -> void:
	Session._on_document_changed({"revision": 1, key: [_ID], "own": true})


func test_a_changed_design_has_its_table_again_at_the_same_spacing() -> void:
	await Session.fetch_alignment_table(_ID, 2.0)
	_changed()
	assert_array(_asked).is_equal([{"alignment_id": _ID, "spacing_m": 2.0}, {"alignment_id": _ID, "spacing_m": 2.0}])
	assert_int(Session.alignment_table(_ID).row_count()).is_equal(2)


func test_a_removed_design_and_one_nobody_read_are_not_asked_for() -> void:
	_changed()
	assert_array(_asked).is_empty()
	await Session.fetch_alignment_table(_ID)
	_changed("removed")
	assert_int(_asked.size()).is_equal(1)
	assert_object(Session.alignment_table(_ID)).is_null()


func test_a_reader_shares_the_request_under_way() -> void:
	await Session.fetch_alignment_table(_ID)
	_held = true
	_changed()
	var got: Array[AlignmentTable] = []
	var read := func() -> void: got.append(await Session.fetch_alignment_table(_ID))
	read.call()
	read.call()
	assert_int(_asked.size()).is_equal(2)
	_released.emit()
	assert_array(got.map(func(table: AlignmentTable) -> int: return table.row_count())).is_equal([2, 2])


func test_an_answer_from_before_a_change_is_not_kept() -> void:
	await Session.fetch_alignment_table(_ID)
	_held = true
	_changed()
	Session._drop_project_caches()
	_released.emit()
	assert_object(Session.alignment_table(_ID)).is_null()


func test_a_failed_refetch_is_quiet_and_a_readers_own_is_not() -> void:
	await Session.fetch_alignment_table(_ID)
	_failing = true
	_changed()
	assert_array(_errors).is_empty()
	assert_object(await Session.fetch_alignment_table(_ID)).is_null()
	assert_array(_errors).is_equal(["E_BUSY"])
