class_name CorridorRadialItems
extends RefCounted
## The Cross-section addon's item of the radial menu (T-274): the cross-section at the station under the pointer.

## The source the menu names on [signal EventBus.station_hovered].
const CURSOR_SOURCE := &"radial_menu"


static func register(menu: RadialMenu, editor: CorridorEditor) -> void:
	menu.register(func(context: RadialContext) -> Array: return items(context, editor))


static func items(context: RadialContext, editor: CorridorEditor) -> Array:
	if not context.on_track() and context.kind != RadialContext.STRUCTURE and context.kind != RadialContext.JUNCTION:
		return []
	return [{
		"id": "cross_section_here", "text": TranslationServer.translate("Cross-section here"), "icon": "cross_section",
		"order": RadialItems.ORDER_SECTION, "enabled": context.is_design and context.has_station(),
		"why": TranslationServer.translate("Only a design has cross-sections. Make an editable design from this track first."),
		"action": func() -> void: open_section(context.track_id, context.station, editor),
	}]


## Coroutine. Opens the cross-section dock on the design `design_id` at `station`.
static func open_section(design_id: String, station: float, editor: CorridorEditor) -> void:
	if editor.target_design() != design_id:
		Session.selection().select(SelectionState.KIND_ALIGNMENT, design_id)
	await editor.set_panel_shown(true)
	EventBus.station_hovered.emit(design_id, station, CURSOR_SOURCE)
