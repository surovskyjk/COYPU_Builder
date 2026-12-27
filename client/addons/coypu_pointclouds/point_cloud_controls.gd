class_name PointCloudControls
extends VBoxContainer
## The controls of the scans' drawing (T-314), in the Layers panel under its tree while the project has a point cloud: what the points'
## colour shows, their size, and how many are drawn at once. They write a [PointCloudStyle]; a class is switched by its eye in the tree.

## The user chose another number of points: the scene keeps it in the settings.
signal budget_chosen(points: int)

var _style: PointCloudStyle
var _mode := OptionButton.new()
var _size := HSlider.new()
var _budget := OptionButton.new()


func _init(style: PointCloudStyle) -> void:
	name = "PointCloudControls"
	_style = style
	visible = false
	var grid := GridContainer.new()
	grid.name = "Grid"
	grid.columns = 2
	add_child(grid)
	_mode.name = "ColourBy"
	for mode in PointCloudStyle.MODES:
		_mode.add_item("")
	_mode.item_selected.connect(func(index: int) -> void: _style.set_mode(PointCloudStyle.MODES[index]))
	_add_row(grid, tr("Points' colour"), _mode, tr("What the colour of the points shows: their own colour, their height, their intensity or their class."))
	_size.name = "PointSize"
	_size.min_value = PointCloudStyle.SIZE_MIN
	_size.max_value = PointCloudStyle.SIZE_MAX
	_size.step = 0.25
	_size.focus_mode = Control.FOCUS_ALL
	_size.value_changed.connect(func(value: float) -> void: _style.set_size(value))
	_add_row(grid, tr("Points' size"), _size, tr("How large the points are drawn. A larger size closes the gaps of a surface, a smaller one shows its edges."))
	_budget.name = "Budget"
	for points in PointCloudStyle.BUDGETS:
		_budget.add_item("")
	_name_items()
	_budget.item_selected.connect(_on_budget_selected)
	_add_row(grid, tr("Points drawn"), _budget, tr("The most points drawn at once. More show finer detail far away and need a stronger graphics card. VR draws at most 1 million."))
	_style.changed.connect(sync)
	sync()


func _notification(what: int) -> void:
	if what == NOTIFICATION_TRANSLATION_CHANGED and _mode.item_count > 0:
		_name_items()


## The items' names and numbers in the interface's language.
func _name_items() -> void:
	for control: OptionButton in [_mode, _budget]:
		control.auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	for index in _mode.item_count:
		_mode.set_item_text(index, PointCloudStyle.mode_name(PointCloudStyle.MODES[index]))
	for index in _budget.item_count:
		_budget.set_item_text(index, budget_text(PointCloudStyle.BUDGETS[index]))


static func budget_text(points: int) -> String:
	return TranslationServer.translate("%s million", "points drawn") % Fmt.number(points / 1.0e6, 1 if points < 1_000_000 else 0)


func _add_row(grid: GridContainer, text: String, control: Control, tip: String) -> void:
	var label := Label.new()
	label.text = text
	label.tooltip_text = tip
	label.mouse_filter = Control.MOUSE_FILTER_PASS
	grid.add_child(label)
	control.tooltip_text = tip
	control.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	if control is OptionButton:
		(control as OptionButton).fit_to_longest_item = false
		(control as OptionButton).clip_text = true
		(control as OptionButton).text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	grid.add_child(control)


func mode_choice() -> OptionButton:
	return _mode


func size_slider() -> HSlider:
	return _size


func budget_choice() -> OptionButton:
	return _budget


## Shows the style's values on the controls, whoever changed them.
func sync() -> void:
	_mode.select(PointCloudStyle.MODES.find(_style.mode()))
	_size.set_value_no_signal(_style.size())
	var nearest := 0
	for index in PointCloudStyle.BUDGETS.size():
		if PointCloudStyle.BUDGETS[index] <= _style.budget():
			nearest = index
	_budget.select(nearest)


func _on_budget_selected(index: int) -> void:
	_style.set_budget(PointCloudStyle.BUDGETS[index])
	budget_chosen.emit(_style.budget())
