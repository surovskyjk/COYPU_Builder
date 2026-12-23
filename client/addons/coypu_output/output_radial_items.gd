class_name OutputRadialItems
extends RefCounted
## The Output addon's item of the radial menu (T-274): a snapshot of the view, written at once with no dialog.


static func register(menu: RadialMenu, mode: OutputMode) -> void:
	menu.register(func(_context: RadialContext) -> Array: return items(mode))


static func items(mode: OutputMode) -> Array:
	return [{
		"id": "snapshot", "text": TranslationServer.translate("Snapshot"), "icon": "radial_snapshot", "order": RadialItems.ORDER_SNAPSHOT,
		"enabled": not mode.queue().is_running(), "why": TranslationServer.translate("A picture is being written."),
		"action": func() -> void: mode.snapshot(),
	}]
