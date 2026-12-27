extends GdUnitTestSuite
## Editing an alignment design against the real backend (T-174, acceptance criteria 3, 4 and 5). The Kralupy LandXML is imported into
## a new project; its longest alignment is derived into a design. The checks compare the span-patched frame table with a full refetch,
## time the commit path, and confirm that undo and redo restore the tables bit for bit and that a refused edit leaves the revision.
##
## Every test derives its own design in the shared project. `after()` shuts the backend down.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _XML_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.xml"
const _SPACING_M := 1.0
const _COMMIT_LIMIT_MS := 300.0
const _COMMITS := 10

var _alignment_id := ""


func before() -> void:
	Backend.start()
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and elapsed < _READY_TIMEOUT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	if Backend.state() != Backend.State.READY:
		return
	var created := await Backend.request("project.new", {})
	if created.type != "res":
		return
	var xml := ProjectSettings.globalize_path("res://").path_join(_XML_RELATIVE_PATH).simplify_path()
	var imported := await Backend.request("import.landxml", {"path": xml})
	if imported.type != "res":
		return
	var longest := 0.0
	for entry: Variant in imported.result.get("alignments", []):
		if bool(entry.get("design", false)):
			continue
		var length := float(entry.get("length", 0.0))
		if length > longest:
			longest = length
			_alignment_id = String(entry.get("alignment_id", ""))


func after() -> void:
	Backend.shutdown()


func _require_ready() -> bool:
	if _alignment_id.is_empty():
		fail("the Kralupy alignment could not be imported")
		return false
	return true


## Coroutine: a new design derived from the imported alignment, or "" when the backend stores none.
func _derive() -> String:
	var derived := await Backend.request("design.derive", {"alignment_id": _alignment_id})
	if derived.type != "res" or not bool(derived.result.get("stored", false)):
		return ""
	return String(derived.result.get("design_id", ""))


## Coroutine: the whole frame table of `id` at the design's spacing.
func _full(id: String) -> IpcEnvelope:
	return await Backend.request("alignment.frame_table", {"alignment_id": id, "spacing_m": _SPACING_M})


## Coroutine: the frame table of `id` over the stations [low, high], or to the end when `high` is INF.
func _range(id: String, low: float, high: float) -> IpcEnvelope:
	var params := {"alignment_id": id, "spacing_m": _SPACING_M, "station_from": low}
	if is_finite(high):
		params["station_to"] = high
	return await Backend.request("alignment.frame_table", params)


## The first blob or row count that differs between two frame tables, or "" when they are bit-identical.
func _difference(a: IpcEnvelope, b: IpcEnvelope) -> String:
	if a.type != "res":
		return "a reply of type %s: %s" % [a.type, str(a.error)]
	if b.type != "res":
		return "b reply of type %s: %s" % [b.type, str(b.error)]
	if int(a.result.get("row_count", -1)) != int(b.result.get("row_count", -2)):
		return "row_count %d against %d (stations %s .. %s against %s .. %s)" % [
			int(a.result.get("row_count", -1)), int(b.result.get("row_count", -2)),
			str(a.result.get("station_start")), str(a.result.get("station_end")),
			str(b.result.get("station_start")), str(b.result.get("station_end")),
		]
	if a.blobs.size() != b.blobs.size():
		return "the blob set"
	for key in a.blobs.keys():
		if not b.blobs.has(key):
			return String(key)
		if a.blobs[key] != b.blobs[key]:
			var xs: Array = Array(a.blobs[key])
			var ys: Array = Array(b.blobs[key])
			var at := _first_bit_mismatch(a.blobs[key], b.blobs[key])
			if at < 0:
				at = _first_mismatch(xs, ys)
			var station := str(a.blobs["station"][at]) if at < a.blobs["station"].size() else "?"
			var kinds := "%s against %s, bytes equal %s" % [type_string(typeof(a.blobs[key])), type_string(typeof(b.blobs[key])), str(_bytes(a.blobs[key]) == _bytes(b.blobs[key]))]
			return "%s, sizes %d against %d, %s, first at index %d (station %s): %s (1/x %s) against %s (1/x %s)" % [String(key), xs.size(), ys.size(), kinds, at, station, str(xs[at]), str(1.0 / float(xs[at])), str(ys[at]), str(1.0 / float(ys[at]))]
	return ""


static func _bytes(blob: Variant) -> PackedByteArray:
	return blob.to_byte_array()


## The first element whose four bytes differ, or -1: values that compare equal (0.0 and -0.0) still differ here.
static func _first_bit_mismatch(xs: Variant, ys: Variant) -> int:
	var bx := _bytes(xs)
	var by := _bytes(ys)
	for i in mini(bx.size(), by.size()) / 4:
		if bx.decode_u32(i * 4) != by.decode_u32(i * 4):
			return i
	return -1


static func _first_mismatch(xs: Array, ys: Array) -> int:
	for i in mini(xs.size(), ys.size()):
		if xs[i] != ys[i]:
			return i
	return mini(xs.size(), ys.size())


func _pis(id: String) -> Array:
	var state := await Backend.request("design.get", {"design_id": id})
	return state.result.get("pis", [])


## The PI moves [constant _COMMITS] times, each to a place of its own, so that no commit reads what an earlier one kept. Every commit is
## timed, and every patched table is compared with a full refetch.
func test_moving_a_pi_patches_the_span_to_the_same_table_as_a_full_refetch_within_the_commit_limit() -> void:
	if not _require_ready():
		return
	var id := await _derive()
	assert_str(id).is_not_empty()
	var table := await _full(id)
	var pi: Dictionary = (await _pis(id))[1]
	var commits: Array[float] = []
	var span_m := 0.0
	for attempt in _COMMITS:
		var out := 1.0 + 0.1 * float(attempt)
		var edit := {"kind": "move_pi", "index": 1, "e": float(pi["e"]) + 2.0 * out, "n": float(pi["n"]) - 1.0 * out}

		var started := Time.get_ticks_usec()
		var reply := await Backend.request("design.edit", {"design_id": id, "edit": edit, "keep_chainage": true})
		assert_str(reply.type).is_equal("res")
		var span: Dictionary = reply.result["span"]
		var low := float(span["after_start"])
		var changed := DesignPatch.changes_length(float(span["delta"]))
		var high := INF if changed else float(span["after_end"])
		var fresh := await _range(id, low, high)
		var patched := DesignPatch.splice(table, fresh, low, float(span["before_end"]), not changed)
		commits.append(float(Time.get_ticks_usec() - started) / 1000.0)

		var full := await _full(id)
		assert_str(_difference(patched, full)).append_failure_message("the patched table differs from a full refetch").is_empty()
		span_m = float(span["after_end"]) - low
		table = patched
	print("T-174 live: move_pi on %.0f m of span, commit paths %s ms" % [span_m, str(commits)])
	TimingBudget.assert_within_budget(self, commits, _COMMIT_LIMIT_MS, "the commit path of a moved PI")


func test_changing_a_radius_changes_the_length_and_the_patched_table_still_matches_a_full_refetch() -> void:
	if not _require_ready():
		return
	var id := await _derive()
	assert_str(id).is_not_empty()
	var before_table := await _full(id)
	var pi: Dictionary = (await _pis(id))[1]
	var radius := 0.8 * float(pi["radius"]) if pi.get("radius") != null else 500.0
	var reply := await Backend.request("design.edit", {"design_id": id, "edit": {"kind": "set_radius", "index": 1, "radius": radius}, "keep_chainage": false})
	assert_str(reply.type).is_equal("res")
	var span: Dictionary = reply.result["span"]
	var low := float(span["after_start"])
	var fresh := await _range(id, low, INF)
	var patched := DesignPatch.splice(before_table, fresh, low, float(span["before_end"]), not DesignPatch.changes_length(float(span["delta"])))
	var full := await _full(id)
	assert_bool(DesignPatch.changes_length(float(span["delta"]))).append_failure_message("the radius change kept the length").is_true()
	assert_str(_difference(patched, full)).append_failure_message("the patched table differs from a full refetch").is_empty()


func test_undo_and_redo_restore_the_tables_bit_for_bit() -> void:
	if not _require_ready():
		return
	var id := await _derive()
	assert_str(id).is_not_empty()
	var before_table := await _full(id)
	var pi: Dictionary = (await _pis(id))[1]
	var edit := {"kind": "move_pi", "index": 1, "e": float(pi["e"]) + 2.0, "n": float(pi["n"]) - 1.0}
	var moved := await Backend.request("design.edit", {"design_id": id, "edit": edit, "keep_chainage": true})
	assert_str(moved.type).append_failure_message("move refused: %s" % str(moved.error)).is_equal("res")
	var after_table := await _full(id)

	var undone := await Backend.request("history.undo", {})
	assert_str(undone.type).append_failure_message("undo reply %s %s" % [str(undone.error), str(undone.result)]).is_equal("res")
	assert_str(_difference(await _full(id), before_table)).append_failure_message("undo did not restore the table").is_empty()

	var redone := await Backend.request("history.redo", {})
	assert_str(redone.type).is_equal("res")
	assert_str(_difference(await _full(id), after_table)).append_failure_message("redo did not restore the table").is_empty()


func test_a_refused_edit_leaves_the_revision_unchanged() -> void:
	if not _require_ready():
		return
	var id := await _derive()
	assert_str(id).is_not_empty()
	var before_state := await Backend.request("design.get", {"design_id": id})
	var revision := int(before_state.result["revision"])
	var refused := await Backend.request("design.edit", {"design_id": id, "edit": {"kind": "delete_pi", "index": 0}, "keep_chainage": true})
	assert_str(refused.type).is_equal("err")
	assert_str(String(refused.error.get("message", ""))).is_not_empty()
	var after_state := await Backend.request("design.get", {"design_id": id})
	assert_int(int(after_state.result["revision"])).is_equal(revision)


func test_a_cant_edit_keeps_the_length_and_the_span_patch_equals_a_full_fetch() -> void:
	if not _require_ready():
		return
	var id := await _derive()
	assert_str(id).is_not_empty()
	var before_table := await _full(id)
	var edit := {"kind": "set_cant", "pi_index": 1, "cant_mm": 60.0, "ramp_in": null, "ramp_out": null}
	var reply := await Backend.request("design.edit", {"design_id": id, "edit": edit, "keep_chainage": true})
	assert_str(reply.type).append_failure_message("the cant edit was refused: %s" % str(reply.error)).is_equal("res")
	var span: Dictionary = reply.result["span"]
	assert_bool(DesignPatch.changes_length(float(span["delta"]))).append_failure_message("a cant edit changed the length").is_false()
	var low := float(span["after_start"])
	var high := float(span["after_end"])
	var fresh := await _range(id, low, high)
	var before_rows := int(before_table.result.get("row_count", 0))
	assert_int(int(fresh.result.get("row_count", -1))).append_failure_message("the span refetch was not limited to the span").is_less(before_rows)
	var patched := DesignPatch.splice(before_table, fresh, low, float(span["before_end"]), true)
	var full := await _full(id)
	print("T-174 live: cant edit, delta %.6f m, span %.1f m, span rows %d of %d" % [float(span["delta"]), high - low, int(fresh.result.get("row_count", 0)), int(full.result.get("row_count", 0))])
	assert_str(_difference(patched, full)).append_failure_message("the patched table differs from a full refetch").is_empty()
