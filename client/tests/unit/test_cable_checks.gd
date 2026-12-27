extends GdUnitTestSuite
## T-317 (F459) in the client: each cable check of the check run has a name and a sentence with every place filled, and its value.

const _CHECKS: Array[String] = [
	"cable.shallow", "cable.too_close", "cable.near_track", "cable.near_foundation", "cable.missing_end", "cable.missing_track",
	"cable.across_structure",
]
const _ARGS := {"design": "d-1", "at": 250.0, "route": "Main", "cable": "W1", "other": "W2", "object": "Lamp 4", "piece": 2.0,
	"structure": "Bridge 1", "kind": "bridge", "form": "trench", "end": "to"}


func before_test() -> void:
	Fmt.set_decimal_separator("")


func _item(check: String, value: Variant, limit: Variant, unit: String) -> Dictionary:
	return {"check": check, "key": "check." + check, "args": _ARGS, "value": value, "limit": limit, "unit": unit, "message": "english"}


func test_every_check_has_a_name_and_a_sentence_with_every_place_filled() -> void:
	for check: String in _CHECKS:
		assert_str(ChecksSession.check_title(check)).append_failure_message(check).is_not_equal(check)
		var sentence := ChecksSession.sentence(_item(check, 1.0, 2.0, "m"))
		assert_str(sentence).append_failure_message(check).is_not_equal("english")
		assert_bool(sentence.contains("{") or sentence.is_empty()).append_failure_message(sentence).is_false()
	assert_str(ChecksSession.sentence(_item("cable.near_foundation", 0.2, 0.5, "m"))).is_equal(
		"Main passes too close to the foundation of Lamp 4 at %s" % Fmt.station(250.0))
	assert_str(ChecksSession.sentence(_item("cable.missing_track", null, null, ""))).is_equal(
		"Piece 2 of Main has lost its track or its stations")


func test_a_value_shows_in_millimetres_and_a_check_without_one_shows_none() -> void:
	assert_str(ChecksSession.value_text(_item("cable.near_track", 1.325, 2.0, "m"))).is_equal("1.325 m, limit 2 m")
	assert_str(ChecksSession.value_text(_item("cable.missing_end", null, null, ""))).is_empty()


func test_the_cables_are_a_family_of_the_issue_list() -> void:
	assert_array(ChecksSession.FAMILIES).contains(["cables"])
	assert_str(ChecksSession.family_title("cables")).is_equal("Cables")
