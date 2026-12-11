extends GdUnitTestSuite
## The readout card of a drag (T-174, contract item 4): the text is what the preview returned, formatted with Fmt, and a refusal or a
## warning shows its sentence.


func before() -> void:
	Fmt.set_decimal_separator(".")


func after() -> void:
	Fmt.set_decimal_separator("")


func _card() -> ReadoutCard:
	var card := (load("res://addons/coypu_alignment/readout_card.tscn") as PackedScene).instantiate() as ReadoutCard
	add_child(card)
	auto_free(card)
	return card


func test_a_pi_preview_shows_its_length_change_radius_and_deflection_with_their_units() -> void:
	var card := _card()
	card.show_preview({
		"length_m": 1234.5678, "delta_m": -12.0, "radius_m": 400.0, "clothoid_a_m": 120.0,
		"deflection_rad": 0.4, "feasible": true, "issues": [],
	}, &"pi", 3)
	assert_str(card.title_text()).is_equal("Dragging PI 3")
	assert_str(card.readout_text()).contains("Length 1234.57 m")
	assert_str(card.readout_text()).contains("Change -12.00 m")
	assert_str(card.readout_text()).contains("R 400.00 m")
	assert_str(card.readout_text()).contains("A 120.00 m")
	assert_str(card.readout_text()).contains("Deflection 22.92°")
	assert_bool(card.visible).is_true()


func test_a_vpi_preview_shows_the_grades_and_the_vertical_curve() -> void:
	var card := _card()
	card.show_preview({
		"length_m": 500.0, "delta_m": 0.0, "grade_in": 0.025, "grade_out": -0.01, "vertical_curve_m": 600.0,
		"feasible": true, "issues": [],
	}, &"vpi", 2)
	assert_str(card.readout_text()).contains("Grade in 2.50 %")
	assert_str(card.readout_text()).contains("Grade out -1.00 %")
	assert_str(card.readout_text()).contains("Vertical curve 600.00 m")


func test_a_warning_shows_its_sentence_and_the_warning_colour() -> void:
	var card := _card()
	card.show_preview({
		"length_m": 500.0, "delta_m": 0.0, "feasible": true,
		"issues": [{"element": "PI", "index": 1, "severity": "warning", "sentence": "the cubic parabola at PI 1 passes 24.09 degrees"}],
	}, &"pi", 1)
	assert_str(card.issue_text()).is_equal("the cubic parabola at PI 1 passes 24.09 degrees")
	assert_bool(card.get_node("Column/IssueRow/Mark").visible).is_true()
	assert_bool(card.get_node("Column/IssueRow/Mark").color.is_equal_approx(ReadoutCard.WARNING_MARK_COLOUR)).is_true()


func test_a_refusal_shows_its_sentence_in_the_refusal_colour() -> void:
	var card := _card()
	card.show_refusal("the curves at PI 1 and PI 2 overlap by 23.4 m")
	assert_str(card.issue_text()).is_equal("the curves at PI 1 and PI 2 overlap by 23.4 m")
	assert_bool(card.get_node("Column/IssueRow/Mark").color.is_equal_approx(ReadoutCard.REFUSAL_COLOUR)).is_true()


func test_the_card_follows_the_pointer_and_stays_inside_the_view() -> void:
	var card := _card()
	card.follow(Vector2(100.0, 100.0), Vector2(800.0, 600.0))
	assert_vector(card.position).is_equal(Vector2(100.0, 100.0) + ReadoutCard.OFFSET_PX)
	card.follow(Vector2(790.0, 590.0), Vector2(800.0, 600.0))
	assert_float(card.position.x).is_less_equal(800.0 - card.size.x)
