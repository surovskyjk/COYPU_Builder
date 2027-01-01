class_name LookSample
extends PanelContainer
## What the look chosen in the settings gives (T-363): two lines of a chart, a value beside its limit, a warning and a button. The figures
## are made up and belong to no track, which the word Sample says.


func _init() -> void:
	name = "LookSample"
	auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	theme_type_variation = &"SampleCard"
	var row := HBoxContainer.new()
	row.add_theme_constant_override(&"separation", 18)
	add_child(row)
	row.add_child(_label(tr("Sample"), &"MutedLabel"))
	row.add_child(_Lines.new())
	var value := HBoxContainer.new()
	value.add_theme_constant_override(&"separation", 4)
	value.add_child(_label(tr("D", "symbol of the cant"), &"RowSymbol"))
	value.add_child(_label(Fmt.count(105), &"RowValue"))
	value.add_child(_label(tr("of %s mm") % Fmt.count(150), &"RowName"))
	row.add_child(value)
	row.add_child(_label(tr("Over %s mm") % Fmt.count(150), &"WarningLabel"))
	var button := Button.new()
	button.text = tr("Compute")
	# It only shows what a button looks like.
	button.focus_mode = Control.FOCUS_NONE
	button.mouse_filter = Control.MOUSE_FILTER_IGNORE
	button.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	row.add_child(button)


static func _label(text: String, kind: StringName) -> Label:
	var label := Label.new()
	label.text = text
	label.theme_type_variation = kind
	label.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	return label


class _Lines extends Control:
	const FIRST := [Vector2(0.0, 0.8), Vector2(0.2, 0.1), Vector2(0.55, 0.1), Vector2(0.68, 0.55), Vector2(1.0, 0.55)]
	const SECOND := [Vector2(0.0, 1.0), Vector2(0.26, 0.6), Vector2(0.6, 0.6), Vector2(0.74, 0.88), Vector2(1.0, 0.88)]

	func _init() -> void:
		name = "Lines"
		custom_minimum_size = Vector2(120.0, 28.0)
		size_flags_vertical = Control.SIZE_SHRINK_CENTER

	func _notification(what: int) -> void:
		if what == NOTIFICATION_THEME_CHANGED:
			queue_redraw()

	func _draw() -> void:
		draw_polyline(_placed(FIRST), CoypuLook.of(self, &"series_1"), 2.0, true)
		var dash: Array = CoypuTokens.DASH[1]
		draw_multiline(CoypuLook.dashes(_placed(SECOND), dash[0], dash[1]), CoypuLook.of(self, &"series_2"), 2.0)

	func _placed(shape: Array) -> PackedVector2Array:
		var out := PackedVector2Array()
		for point: Vector2 in shape:
			out.append(Vector2(point.x * size.x, 1.0 + point.y * (size.y - 2.0)))
		return out
