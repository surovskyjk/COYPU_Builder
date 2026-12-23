class_name MeasureRadialItems
extends RefCounted
## The Measure addon's item of the radial menu (T-274): a distance from the place under the pointer.


static func register(menu: RadialMenu, editor: MeasureEditor) -> void:
	menu.register(func(context: RadialContext) -> Array: return items(context, editor))


static func items(context: RadialContext, editor: MeasureEditor) -> Array:
	if not context.on_ground():
		return []
	return [{
		"id": "measure_from_here", "text": TranslationServer.translate("Measure from here"), "icon": "measure",
		"order": RadialItems.ORDER_SECTION, "enabled": context.has_position(),
		"why": TranslationServer.translate("The pointer meets no ground here."),
		"action": func() -> void: measure_from(context.position, editor),
	}]


## Starts the distance tool with its first point at `position` (base-relative), and reads the pointer at that height from then on.
static func measure_from(position: PackedFloat64Array, editor: MeasureEditor) -> void:
	editor.start(MeasureText.DISTANCE)
	editor.set_pick_height(position[1])
	var render := Origin.render_origin()
	var enh := Origin.from_render64(PackedFloat64Array([position[0] - render[0], position[1] - render[1], position[2] - render[2]]))
	editor.tool().set_pointer(enh[0], enh[1], enh[2])
	editor.tool().click()
