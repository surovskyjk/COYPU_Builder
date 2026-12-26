class_name RealityMeshControls
extends HBoxContainer
## The choice of how much of the photogrammetric meshes is drawn (T-319), in the Layers panel under its tree while the project has one.

## The user chose another level: the scene keeps it in the settings.
signal detail_chosen(level: int)

var _style: RealityMeshStyle
var _detail := OptionButton.new()


func _init(style: RealityMeshStyle) -> void:
	name = "RealityMeshControls"
	_style = style
	visible = false
	var tip := tr("How many triangles and how much picture memory the photogrammetric meshes may take. More show finer detail farther away and need a stronger graphics card. VR uses the lowest.")
	var label := Label.new()
	label.text = tr("Mesh detail")
	label.tooltip_text = tip
	label.mouse_filter = Control.MOUSE_FILTER_PASS
	add_child(label)
	_detail.name = "Detail"
	_detail.tooltip_text = tip
	_detail.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_detail.fit_to_longest_item = false
	_detail.clip_text = true
	_detail.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_detail.auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	for level in RealityMeshStyle.TRIANGLES.size():
		_detail.add_item("")
	_name_items()
	_detail.item_selected.connect(_on_selected)
	add_child(_detail)
	_style.changed.connect(sync)
	sync()


func _notification(what: int) -> void:
	if what == NOTIFICATION_TRANSLATION_CHANGED and _detail.item_count > 0:
		_name_items()


func _name_items() -> void:
	for level in _detail.item_count:
		_detail.set_item_text(level, RealityMeshStyle.detail_name(level))


func detail_choice() -> OptionButton:
	return _detail


## Shows the style's level, whoever changed it.
func sync() -> void:
	_detail.select(_style.detail())


func _on_selected(level: int) -> void:
	_style.set_detail(level)
	detail_chosen.emit(_style.detail())
