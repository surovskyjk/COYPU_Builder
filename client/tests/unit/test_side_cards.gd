extends GdUnitTestSuite
## The one placer of the side cards (T-214 B, contract 10, acceptance criterion 9): how it shares the room between the floating columns
## and down a column, and, with the real editors, that the quantities panel, the library dock and the review card open together have
## disjoint rectangles inside the window in both styles at 1280 × 800 and 1600 × 900, clear of the shell's own panels.

const SIZES: Array[Vector2] = [Vector2(1280.0, 800.0), Vector2(1600.0, 900.0)]


func _fake(_method: String, _params: Dictionary) -> IpcEnvelope:
	await get_tree().process_frame
	return ChecksFakes.envelope("res", {})


# --- the shares -----------------------------------------------------------------------------------------------------

func test_the_columns_keep_their_widths_when_both_fit_and_share_the_rest_beyond_their_least() -> void:
	assert_that(SideCards.column_widths(300.0, 240.0, 400.0, 300.0, 1000.0, 8.0)).is_equal(Vector2(300.0, 400.0))
	# 700 wanted in 592: each keeps its least (240, 300) and the 52 left go 60:100.
	var shared := SideCards.column_widths(300.0, 240.0, 400.0, 300.0, 600.0, 8.0)
	assert_float(shared.x).is_equal_approx(240.0 + 52.0 * 60.0 / 160.0, 1e-9)
	assert_float(shared.y).is_equal_approx(300.0 + 52.0 * 100.0 / 160.0, 1e-9)
	assert_float(shared.x + shared.y).is_equal_approx(592.0, 1e-9)
	# Below the least widths, in proportion to them.
	var tight := SideCards.column_widths(300.0, 240.0, 400.0, 360.0, 308.0, 8.0)
	assert_float(tight.x + tight.y).is_equal_approx(300.0, 1e-9)
	assert_float(tight.x / tight.y).is_equal_approx(240.0 / 360.0, 1e-9)
	# A lone column is as wide as it wants, up to the room; an empty one takes nothing.
	assert_that(SideCards.column_widths(530.0, 300.0, 0.0, 0.0, 400.0, 8.0)).is_equal(Vector2(400.0, 0.0))
	assert_that(SideCards.column_widths(0.0, 0.0, 380.0, 300.0, 900.0, 8.0)).is_equal(Vector2(0.0, 380.0))


func test_a_column_s_cards_share_its_height_and_a_lone_card_keeps_its_least() -> void:
	var wanted: Array[float] = [460.0, 560.0]
	var least: Array[float] = [160.0, 240.0]
	assert_array(SideCards.stack_heights(wanted, least, 1100.0, 8.0)).is_equal([460.0, 560.0])
	var shared := SideCards.stack_heights(wanted, least, 608.0, 8.0)
	assert_float(shared[0] + shared[1]).is_equal_approx(600.0, 1e-9)
	assert_float(shared[0]).is_greater_equal(160.0)
	assert_float(shared[1]).is_greater_equal(240.0)
	var lone: Array[float] = [560.0]
	var lone_least: Array[float] = [240.0]
	assert_array(SideCards.stack_heights(lone, lone_least, 100.0, 8.0)).is_equal([240.0])
	assert_array(SideCards.stack_heights([] as Array[float], [] as Array[float], 100.0, 8.0)).is_empty()


func test_a_card_shown_or_hidden_lays_the_shell_out_and_the_docked_column_widens_within_its_limit() -> void:
	var cards := SideCards.new()
	var dock := DockPanel.create(&"wide", "Wide", "")
	auto_free(dock)
	cards.add(&"wide", dock, SideCards.Column.LEFT, {"docked_width": 440.0})
	var layouts := [0]
	cards.changed.connect(func() -> void: layouts[0] += 1)
	assert_float(cards.docked_width(SideCards.Column.LEFT, 280.0, 1000.0)).is_equal(280.0)
	cards.set_shown(&"wide", true)
	assert_int(layouts[0]).is_equal(1)
	assert_float(cards.docked_width(SideCards.Column.LEFT, 280.0, 1000.0)).is_equal(440.0)
	assert_float(cards.docked_width(SideCards.Column.LEFT, 280.0, 400.0)).is_equal(400.0)
	assert_float(cards.docked_width(SideCards.Column.LEFT, 280.0, 100.0)).is_equal(280.0)
	assert_float(cards.docked_width(SideCards.Column.RIGHT, 320.0, 1000.0)).is_equal(320.0)
	cards.set_shown(&"wide", false)
	assert_int(layouts[0]).is_equal(2)
	assert_bool(cards.has(&"wide")).is_true()
	cards.remove(&"wide")
	assert_bool(cards.has(&"wide")).is_false()


# --- acceptance criterion 9 -----------------------------------------------------------------------------------------

func _shell_host(size: Vector2) -> Array:
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = size
	add_child(host)
	auto_free(host)
	var shell := (load("res://addons/coypu_shell/ui/shell/ui_shell.tscn") as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	return [host, shell]


## The quantities panel, the library dock and the review card open together: in each style and at each size, the three rectangles are
## disjoint, inside the window, and clear of the Layers, Inspector and timeline panels. The rectangles are printed.
func test_the_quantities_library_and_review_cards_never_overlap_in_either_style() -> void:
	var window_size := get_window().size
	for size: Vector2 in SIZES:
		get_window().size = Vector2i(size)
		var made := await _shell_host(size)
		var host: Control = made[0]
		var shell: UiShell = made[1]
		var quantities := QuantitiesEditor.new()
		add_child(quantities)
		auto_free(quantities)
		quantities.setup(null, null, shell)
		quantities.set_request_override(_fake)
		# The library draws its objects into a 3D world: an empty one serves.
		var world: SubViewport = auto_free(SubViewport.new())
		add_child(world)
		var library := LibraryEditor.new()
		add_child(library)
		auto_free(library)
		library.setup(null, world, shell)
		library.set_request_override(_fake)
		var review := ReviewEditor.new()
		add_child(review)
		auto_free(review)
		review.setup(null, null, shell)
		review.set_request_override(_fake)
		quantities.show_panel(true)
		library.show_panel(true)
		review.show_panel(true)
		for preset: StringName in [&"engineering", &"sandbox"]:
			shell.apply_preset(preset)
			for frame in 4:
				await get_tree().process_frame
			var cards := {"quantities": quantities.dock(), "library": library.dock(), "review": review.dock()}
			var window := Rect2(Vector2.ZERO, size)
			var own := {"layers": shell.panel(UiShell.PANEL_LAYERS), "inspector": shell.panel(UiShell.PANEL_INSPECTOR),
				"timeline": shell.panel(UiShell.PANEL_TIMELINE)}
			var names: Array = cards.keys()
			var report := PackedStringArray()
			for name: String in names:
				report.append("%s %s" % [name, (cards[name] as Control).get_global_rect()])
			print("T-214 B side cards %s at %dx%d: %s" % [preset, int(size.x), int(size.y), ", ".join(report)])
			for index in names.size():
				var card := cards[names[index]] as DockPanel
				var rect := card.get_global_rect()
				var where := "%s in %s at %s" % [names[index], preset, size]
				assert_bool(card.is_visible_in_tree()).append_failure_message(where).is_true()
				assert_float(rect.size.x).append_failure_message(where).is_greater(0.0)
				assert_float(rect.size.y).append_failure_message(where).is_greater(0.0)
				assert_bool(window.grow(0.5).encloses(rect)).append_failure_message("%s: %s outside %s" % [where, rect, window]).is_true()
				for other_index in range(index + 1, names.size()):
					var other := (cards[names[other_index]] as Control).get_global_rect()
					assert_bool(rect.grow(-0.5).intersects(other.grow(-0.5))).append_failure_message(
						"%s overlaps %s: %s and %s" % [where, names[other_index], rect, other]).is_false()
				for panel: String in own:
					var shell_rect := (own[panel] as Control).get_global_rect()
					assert_bool(rect.grow(-0.5).intersects(shell_rect.grow(-0.5))).append_failure_message(
						"%s overlaps the %s panel: %s and %s" % [where, panel, rect, shell_rect]).is_false()
		host.queue_free()
		await get_tree().process_frame
	get_window().size = window_size
