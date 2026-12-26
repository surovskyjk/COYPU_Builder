extends GdUnitTestSuite
## Where the tour's card stands (T-325, acceptance 2): over a grid of head poses, seated and standing, walking, in the cab and at the table,
## it is within reach, legible by its angles and clear of what the step points out; and it follows without ever hanging on the head.

const _DT := 1.0 / 90.0
const _STANDING := 1.65
const _SEATED := 1.15


func _card(scale_of_text := 1.0) -> XrTourCard:
	var card: XrTourCard = auto_free(XrTourCard.new())
	add_child(card)
	card.set_text_scale(scale_of_text)
	return card


func _head(yaw_deg: float, pitch_deg: float, at: Vector3) -> Transform3D:
	return Transform3D(Basis.from_euler(Vector3(deg_to_rad(pitch_deg), deg_to_rad(yaw_deg), 0.0)), at)


## What a step points out where the user walks, rides and stands at the table, in the frame of the head's place and heading: the rings along
## the track, the marker over it, the two rails, a mast with its foot and top, the track before the cab, and the middle of the table.
func _places(height: float) -> Dictionary:
	return {
		"rings": [Vector3(0.0, -height, -5.0), Vector3(0.0, -height, -10.0), Vector3(0.0, -height, -20.0)],
		"spot": [Vector3(-3.5, 0.0, -2.0)],
		"rails": [Vector3(-2.75, 0.2 - height, 0.0), Vector3(-4.25, 0.2 - height, 0.0)],
		"rails on the other side": [Vector3(2.75, 0.2 - height, 0.0), Vector3(4.25, 0.2 - height, 0.0)],
		"mast": [Vector3(-6.0, 3.5 - height, -9.0), Vector3(-6.0, -height, -9.0), Vector3(-6.0, 7.0 - height, -9.0)],
		"mast ahead": [Vector3(-3.0, 3.5 - height, -9.0), Vector3(-3.0, -height, -9.0)],
		"cab": [Vector3(0.0, -2.0, -40.0)],
		"table": [Vector3(0.0, 0.9 - height, -0.6)],
		"nothing": [],
	}


func test_it_stands_in_reach_legible_and_clear_of_what_is_pointed_out() -> void:
	var looked := 0
	for scale_of_text: float in [1.0, 1.2, 1.4]:
		var card := _card(scale_of_text)
		for height: float in [_STANDING, _SEATED]:
			var places := _places(height)
			for what: String in places:
				for side: float in [-1.0, 1.0]:
					for yaw: float in [-170.0, -90.0, 0.0, 45.0, 180.0]:
						for pitch: float in [-60.0, -20.0, 0.0, 35.0]:
							var head := _head(yaw, pitch, Vector3(0.4, height, -0.3))
							var turn := Basis(Vector3.UP, deg_to_rad(yaw))
							var clear := PackedVector3Array()
							for point: Vector3 in places[what]:
								clear.append(head.origin + turn * point)
							card.open_at(head, clear, side)
							_check(card, head, clear, "%s, side %d, yaw %d, pitch %d, %.2f m, text %.1f" % [what, side, yaw, pitch, height,
									scale_of_text])
							looked += 1
	assert_int(looked).is_equal(3 * 2 * 9 * 2 * 5 * 4)


func _check(card: XrTourCard, head: Transform3D, clear: PackedVector3Array, where: String) -> void:
	var seen := XrTourCard.angles_of(head, card.position)
	var distance := card.position.distance_to(head.origin)
	var half := XrTourCard.half_deg(card.scale.x)
	assert_float(distance).override_failure_message("%s: %.2f m away" % [where, distance]).is_between(XrTourCard.NEAREST_M, XrTourCard.FARTHEST_M)
	assert_float(seen.y).override_failure_message("%s: %.1f° high" % [where, seen.y]).is_between(-15.0, -4.0)
	assert_float(absf(seen.x)).override_failure_message("%s: %.1f° aside" % [where, seen.x]).is_between(half.x + 5.0, 65.0)
	assert_bool(card.hides_any(head)).override_failure_message("%s: it hides what is pointed out" % where).is_false()
	# It faces the eyes, so its pixels cover the angles of the panel's.
	assert_float(card.transform.basis.z.normalized().dot((head.origin - card.position).normalized())).is_greater(0.999)
	var deg_per_px := 2.0 * half.x / XrTourCard.SIZE_PX.x
	assert_float(deg_per_px * XrPanelStyle.NOTE_PX).override_failure_message(where).is_greater_equal(XrPanelStyle.TEXT_DEG)
	assert_float(deg_per_px * XrPanelStyle.BUTTON_PX.y).override_failure_message(where).is_greater_equal(XrPanelStyle.TARGET_DEG)


## The free hand's side is taken unless something pointed out is there.
func test_it_stands_on_the_free_hands_side() -> void:
	var card := _card()
	var head := _head(0.0, 0.0, Vector3(0.0, _STANDING, 0.0))
	for side: float in [-1.0, 1.0]:
		card.open_at(head, PackedVector3Array(), side)
		assert_float(card.position.x * side).is_greater(0.4)
	card.open_at(head, PackedVector3Array([Vector3(-0.6, 1.4, -1.2), Vector3(-1.2, 1.4, -1.2), Vector3(-2.4, 1.4, -1.2)]), -1.0)
	assert_float(card.position.x).is_greater(0.4)


## The frame in which the ray leaves the card is drawn too: the button it was on loses its light.
func test_the_card_is_drawn_once_more_when_the_ray_leaves_it() -> void:
	var card := _card()
	var head := _head(0.0, 0.0, Vector3(0.0, _STANDING, 0.0))
	card.open_at(head, PackedVector3Array(), -1.0)
	for frame in 10:
		card.update(head, PackedVector3Array(), -1.0, false, _DT)
		await get_tree().process_frame
	assert_int(card.viewport().render_target_update_mode).is_equal(SubViewport.UPDATE_DISABLED)
	card.update(head, PackedVector3Array(), -1.0, true, _DT)
	assert_int(card.viewport().render_target_update_mode).is_equal(SubViewport.UPDATE_ALWAYS)
	await get_tree().process_frame
	card.update(head, PackedVector3Array(), -1.0, false, _DT)
	assert_int(card.viewport().render_target_update_mode).is_equal(SubViewport.UPDATE_ALWAYS)
	for frame in 10:
		await get_tree().process_frame
		card.update(head, PackedVector3Array(), -1.0, false, _DT)
	assert_int(card.viewport().render_target_update_mode).is_equal(SubViewport.UPDATE_DISABLED)


## A head that looks about, at the card and past it, nods, sways and leans by a hand's breadth: the card does not move by a hair.
func test_it_stands_still_while_the_user_looks_about() -> void:
	var card := _card()
	var head := _head(0.0, 0.0, Vector3(0.0, _STANDING, 0.0))
	card.open_at(head, PackedVector3Array(), -1.0)
	var stood := card.transform
	for frame in 1800:
		var t := frame * _DT
		var moved := _head(27.0 + 30.0 * sin(t * 1.3), -10.0 + 25.0 * sin(t * 2.1), Vector3(0.08 * sin(t), _STANDING + 0.03 * sin(t * 3.0), 0.05 * cos(t)))
		card.update(moved, PackedVector3Array(), -1.0, false, _DT)
		assert_bool(card.is_moving()).is_false()
	assert_bool(card.transform == stood).is_true()


## The user turns their back to it: it waits, comes slowly round, starts and stops softly, and then stands where it can be read.
func test_it_follows_slowly_when_it_is_far_out_of_view() -> void:
	for turned: float in [180.0, -120.0, 95.0]:
		var card := _card()
		card.open_at(_head(0.0, 0.0, Vector3(0.0, _STANDING, 0.0)), PackedVector3Array(), -1.0)
		var head := _head(turned, 0.0, Vector3(0.0, _STANDING, 0.0))
		var at := card.position
		var fastest := 0.0
		var waited := 0
		var moved := false
		var last_speed := 0.0
		var hardest := 0.0
		for frame in 1800:
			card.update(head, PackedVector3Array(), -1.0, false, _DT)
			var step := rad_to_deg((card.position - head.origin).angle_to(at - head.origin)) / _DT
			var aside := absf(XrTourCard.angles_of(head, card.position).x)
			hardest = maxf(hardest, step - last_speed)
			last_speed = step
			if step > 0.0:
				moved = true
			if aside < XrTourCard.UNSEEN_DEG - 2.0:
				fastest = maxf(fastest, step)
				# It never crosses the middle of the view.
				assert_float(aside).is_greater(XrTourCard.half_deg(1.0).x + 5.0)
			if not moved:
				waited += 1
			at = card.position
		assert_float(waited * _DT).is_between(XrTourCard.AWAY_S - 0.05, XrTourCard.AWAY_S + 0.1)
		assert_float(fastest).is_between(10.0, XrTourCard.SPEED_DEG_S + 1.0)
		assert_float(hardest).override_failure_message("it starts at %.1f°/s" % hardest).is_less(XrTourCard.SLOWEST_DEG_S)
		assert_bool(card.is_moving()).is_false()
		_check(card, head, PackedVector3Array(), "after a turn by %d°" % turned)


## It never moves away from under the ray, and stops as soon as the user looks at it.
func test_it_stops_for_the_ray_and_for_the_eyes() -> void:
	var card := _card()
	card.open_at(_head(0.0, 0.0, Vector3(0.0, _STANDING, 0.0)), PackedVector3Array(), -1.0)
	var head := _head(150.0, 0.0, Vector3(0.0, _STANDING, 0.0))
	var stood := card.position
	for frame in 300:
		card.update(head, PackedVector3Array(), -1.0, true, _DT)
	assert_vector(card.position).is_equal(stood)
	for frame in 100:
		card.update(head, PackedVector3Array(), -1.0, false, _DT)
	assert_bool(card.is_moving()).is_true()
	var at_it := Transform3D(Basis.looking_at(card.position - head.origin, Vector3.UP), head.origin)
	card.update(at_it, PackedVector3Array(), -1.0, false, _DT)
	assert_bool(card.is_moving()).is_false()


## The user walks into it: it fades before their eyes instead of cutting through them, and then stands before them again.
func test_it_fades_for_a_head_that_comes_through_it_and_gets_out_of_the_way() -> void:
	var card := _card()
	card.open_at(_head(0.0, 0.0, Vector3(0.0, _STANDING, 0.0)), PackedVector3Array(), -1.0)
	for frame in 60:
		card.update(_head(0.0, 0.0, Vector3(0.0, _STANDING, 0.0)), PackedVector3Array(), -1.0, false, _DT)
	var seen := func() -> float: return ((card.get_node("Quad") as MeshInstance3D).material_override as StandardMaterial3D).albedo_color.a
	assert_float(seen.call()).is_equal(1.0)
	var inside := Transform3D(Basis(), card.position + Vector3(0.0, 0.0, 0.1))
	card.update(inside, PackedVector3Array(), -1.0, false, _DT)
	assert_float(seen.call()).is_equal(0.0)
	for frame in 900:
		card.update(inside, PackedVector3Array(), -1.0, false, _DT)
	assert_float(card.position.distance_to(inside.origin)).is_between(XrTourCard.NEAREST_M, XrTourCard.FARTHEST_M)
	assert_float(seen.call()).is_equal(1.0)


## A thing that is pointed out behind the card makes it step aside, also while the user looks there.
func test_it_steps_aside_from_what_is_pointed_out_behind_it() -> void:
	var card := _card()
	var head := _head(0.0, 0.0, Vector3(0.0, _STANDING, 0.0))
	card.open_at(head, PackedVector3Array(), -1.0)
	var behind := PackedVector3Array([head.origin + (card.position - head.origin) * 5.0])
	assert_bool(card.hides_any(head)).is_false()
	var looking := Transform3D(Basis.looking_at(card.position - head.origin, Vector3.UP), head.origin)
	for frame in 900:
		card.update(looking, behind, -1.0, false, _DT)
	assert_bool(card.hides_any(looking)).is_false()


## The user sits down, or stands up again: the card comes to the new height of their eyes, once they no longer look at it.
func test_it_follows_a_user_who_sits_down_and_stands_up() -> void:
	var card := _card()
	card.open_at(_head(0.0, 0.0, Vector3(0.0, _STANDING, 0.0)), PackedVector3Array(), -1.0)
	for height: float in [_SEATED, _STANDING]:
		var head := _head(0.0, 0.0, Vector3(0.0, height, 0.0))
		for frame in 600:
			card.update(head, PackedVector3Array(), -1.0, false, _DT)
		_check(card, head, PackedVector3Array(), "at %.2f m" % height)


## The ray that is meant for something behind the card makes it step aside too, after a while; one that is on it otherwise holds it.
func test_it_makes_way_for_a_ray_meant_for_what_is_behind_it() -> void:
	var card := _card()
	var head := _head(0.0, 0.0, Vector3(0.0, _STANDING, 0.0))
	card.open_at(head, PackedVector3Array(), -1.0)
	var behind := PackedVector3Array([head.origin + (card.position - head.origin) * 5.0])
	var stood := card.position
	for frame in int(1.4 / _DT):
		card.update(head, behind, -1.0, true, _DT)
	assert_vector(card.position).is_equal(stood)
	for frame in 600:
		card.update(head, behind, -1.0, card.position == stood, _DT)
	_check(card, head, behind, "after making way")


## The arrow leads to what is out of the view, by the shorter way, and goes when it is in view.
func test_the_arrow_shows_the_way() -> void:
	var eye := Vector3(0.0, _STANDING, 0.0)
	for case: Array in [[Vector3(0.0, 1.0, -5.0), Vector2.ZERO], [Vector3(5.0, 1.0, -1.0), Vector2.RIGHT], [Vector3(-5.0, 1.0, -1.0), Vector2.LEFT],
			[Vector3(-1.0, 1.0, 5.0), Vector2.LEFT], [Vector3(1.0, 1.0, 5.0), Vector2.RIGHT], [Vector3(0.0, 0.2, -0.6), Vector2(0.0, -1.0)],
			[Vector3(0.0, 6.0, -3.0), Vector2(0.0, 1.0)]]:
		assert_vector(XrTourCard.way_to(_head(0.0, 0.0, eye), case[0])).override_failure_message(str(case)).is_equal(case[1])
	# Looked down at, it is in view.
	assert_vector(XrTourCard.way_to(_head(0.0, -60.0, eye), Vector3(0.0, 0.2, -0.6))).is_equal(Vector2.ZERO)


## A head that looks straight down or up still has a heading.
func test_a_head_that_looks_straight_down_keeps_its_heading() -> void:
	for pitch: float in [-90.0, -85.0, 0.0, 85.0, 90.0]:
		assert_float(rad_to_deg(XrTourCard.yaw_of(_head(40.0, pitch, Vector3.ZERO)))).is_equal_approx(40.0, 0.1)
