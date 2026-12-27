extends GdUnitTestSuite
## Unmet section targets in the Issues panel (T-262, contract 5; acceptance criterion 7). The backend's `earthworks.target_missing`
## issues, one per range, as `checks.issues` sends them: the panel lists each with its sentence, the design and the range, and going
## to one asks for its issue, whose first station the controller goes to.

const DESIGN := "design-t"
const HASH := "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"

var _saved_alignments: Array[Dictionary] = []


func before_test() -> void:
	_saved_alignments = Session._alignments.duplicate()
	var alignments: Array[Dictionary] = [{"alignment_id": DESIGN, "name": "Tango", "mode": "heavy_rail"}]
	Session._alignments = alignments


func after_test() -> void:
	Session._alignments = _saved_alignments


static func _issue(id: String, s_from: float, s_to: float, region: int) -> Dictionary:
	return {"id": id, "check": "earthworks.target_missing", "family": "earthworks", "severity": "warning",
		"key": "check.earthworks.target_missing", "objects": [DESIGN], "unit": "m",
		"args": {"design": DESIGN, "target": "edge", "region": region}, "message": "english", "s_from": s_from, "s_to": s_to,
		"value": s_to - s_from, "limit": null, "note": "", "accepted": false}


func test_each_unmet_range_is_a_row_with_its_target_region_and_range_and_going_to_it_asks_for_it() -> void:
	var checks := ChecksSession.new()
	checks.set_auto_run_delay(-1.0)
	checks.set_request_override(func(_method: String, _params: Dictionary) -> IpcEnvelope: return ChecksFakes.envelope("res", {}))
	add_child(checks)
	auto_free(checks)
	checks._active = [{"mode": "heavy_rail", "hash": HASH, "name": "Example heavy rail"}]
	var list := IssueList.new()
	list.size = Vector2(320.0, 600.0)
	add_child(list)
	auto_free(list)
	list.setup(checks)
	checks.apply_issues({"issues": [_issue("a", 1205.0, 1395.0, 1), _issue("b", 1400.0, 1595.0, 2)], "not_checked": [],
		"revision": 3, "stale": false, "packs": [{"mode": "heavy_rail", "hash": HASH, "name": "Example heavy rail"}]})
	assert_int(list.shown().size()).is_equal(2)
	assert_str(list.row_text(0)).is_equal("The section line misses the target edge of region 1 here")
	assert_str(list.row_text(0, IssueList.COLUMN_PLACE)).is_equal("km 1.205")
	assert_str(IssueList.row_line(list.shown()[0], ChecksSession.object_names())).is_equal(
		"The section line misses the target edge of region 1 here\nTango · km 1.205 – km 1.395 · 190.0 m")
	assert_str(list.row_text(1)).is_equal("The section line misses the target edge of region 2 here")
	assert_str(ChecksSession.check_title("earthworks.target_missing")).is_equal("Unmet section targets")
	var gone: Array = []
	checks.go_requested.connect(func(item: Dictionary) -> void: gone.append(item))
	list.select_row(0)
	list.go_to_selected()
	assert_int(gone.size()).is_equal(1)
	assert_float(float(gone[0]["s_from"])).is_equal(1205.0)
