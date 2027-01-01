extends GdUnitTestSuite
## T-354: the note a panel shows for a state, and the sign that stands beside every error, warning and success.

const _KINDS: Array[StringName] = [StateNote.EMPTY, StateNote.WORKING, StateNote.OUTDATED, StateNote.WARNING, StateNote.FAILED]


func _themed(look: StringName) -> PanelContainer:
	var root := PanelContainer.new()
	var theme := ShellTheme.new()
	theme.look = look
	root.theme = theme
	root.size = Vector2(300, 200)
	add_child(auto_free(root))
	return root


func test_every_state_but_empty_has_a_sign_of_its_own() -> void:
	var seen: Array[Texture2D] = []
	for kind in _KINDS:
		var note: StateNote = auto_free(StateNote.new(kind, "Words"))
		if kind == StateNote.EMPTY:
			assert_object(note.sign_texture()).is_null()
			continue
		assert_object(note.sign_texture()).append_failure_message(kind).is_not_null()
		assert_bool(seen.has(note.sign_texture())).append_failure_message(kind).is_false()
		seen.append(note.sign_texture())


func test_a_note_without_words_is_hidden() -> void:
	var note: StateNote = auto_free(StateNote.new())
	note.say(StateNote.FAILED, "It did not work.")
	assert_bool(note.visible).is_true()
	note.say(StateNote.FAILED, "")
	assert_bool(note.visible).is_false()


func test_words_and_sign_are_readable_on_the_note_in_every_look() -> void:
	for look in CoypuLook.THEMES:
		var root := _themed(look)
		for kind in _KINDS:
			var note := StateNote.new(kind, "Words")
			root.add_child(note)
			var ground := CoypuLook.of(note, &"surface")
			var box := note.get_theme_stylebox(&"panel")
			if box is StyleBoxFlat and (box as StyleBoxFlat).bg_color.a > 0.0:
				ground = (box as StyleBoxFlat).bg_color
			var words := note.find_child("Words", true, false) as Label
			assert_float(LibraryPanel.contrast_ratio(words.get_theme_color(&"font_color"), ground)) \
				.append_failure_message("%s, %s" % [look, kind]).is_greater_equal(4.5)
			var mark := note.find_child("Sign", true, false) as TextureRect
			assert_float(LibraryPanel.contrast_ratio(mark.modulate, ground)).append_failure_message("%s, %s" % [look, kind]).is_greater_equal(3.0)
			note.free()


func test_the_note_follows_a_change_of_the_look() -> void:
	var root := _themed(&"light")
	var note := StateNote.new(StateNote.FAILED, "Words")
	root.add_child(note)
	var light := (note.get_theme_stylebox(&"panel") as StyleBoxFlat).bg_color
	(root.theme as ShellTheme).look = &"dark"
	await get_tree().process_frame
	assert_bool((note.get_theme_stylebox(&"panel") as StyleBoxFlat).bg_color.is_equal_approx(light)).is_false()


func test_a_long_sentence_wraps_and_the_way_on_stands_under_it_in_a_narrow_panel() -> void:
	var root := _themed(&"light")
	var note := StateNote.new(StateNote.OUTDATED, "A sentence that is too long for one line of a narrow panel, in any language.")
	var button := Button.new()
	button.text = "Compute again"
	note.add_action(button)
	root.add_child(note)
	await get_tree().process_frame
	var words := note.find_child("Words", true, false) as Label
	assert_int(words.get_line_count()).is_greater(1)
	assert_float(root.size.x).is_equal(300.0)
	assert_float(button.global_position.y).is_greater_equal(words.get_global_rect().end.y)
	root.size.x = 600.0
	await get_tree().process_frame
	await get_tree().process_frame
	assert_float(button.global_position.x).is_greater_equal(words.get_global_rect().end.x)
	assert_float(note.get_combined_minimum_size().y).is_less(80.0)


## The colour of an error never stands alone: the theme leaves room for its sign before the words.
func test_error_warning_and_success_labels_carry_a_sign() -> void:
	var theme := ShellTheme.new()
	for kind: StringName in [ThemeText.ERROR, ThemeText.WARNING, ThemeText.SUCCESS]:
		var box := theme.get_stylebox(&"normal", kind)
		assert_object(box).append_failure_message(kind).is_instanceof(SignBox)
		assert_float(box.content_margin_left).is_equal(float(SignBox.SIGN_PX + SignBox.GAP_PX))


func test_a_label_says_nothing_without_words() -> void:
	var label: Label = auto_free(Label.new())
	ThemeText.say(label, "Wrong")
	assert_bool(label.visible).is_true()
	ThemeText.say(label, "")
	assert_bool(label.visible).is_false()
