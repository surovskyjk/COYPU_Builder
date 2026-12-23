class_name SystemsRadialItems
extends RefCounted
## The Systems addon's item of the radial menu (T-274): a platform along the design under the pointer, through the platform rules' dialog.

const PLATFORM := "platform"


static func register(menu: RadialMenu, editor: SystemsEditor) -> void:
	menu.register(func(context: RadialContext) -> Array: return items(context, editor))


static func items(context: RadialContext, editor: SystemsEditor) -> Array:
	if not context.on_track():
		return []
	var ready := editor.group().is_kind_enabled(PLATFORM)
	var why := editor.group().reason(PLATFORM)
	if not context.is_design:
		why = TranslationServer.translate("A platform stands along a design. Make an editable design from this track first.")
	return [{
		"id": RadialItems.GROUP_ADD, "text": TranslationServer.translate("Add"), "icon": "radial_add", "order": RadialItems.ORDER_ADD,
		"children": [{
			"id": "add_platform", "text": TranslationServer.translate("Platform…"), "icon": "radial_platform", "order": 40,
			"enabled": ready and context.is_design, "why": why, "action": func() -> void: editor.open_dialog(PLATFORM),
		}],
	}]
