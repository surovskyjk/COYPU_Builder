class_name JunctionRadialItems
extends RefCounted
## The Junctions addon's items of the radial menu (T-274): edit or delete the junction under the pointer.


static func register(menu: RadialMenu, editor: JunctionEditor, shell: UiShell) -> void:
	menu.register(func(context: RadialContext) -> Array: return items(context, editor, shell))


static func items(context: RadialContext, editor: JunctionEditor, shell: UiShell) -> Array:
	if context.kind != RadialContext.JUNCTION:
		return []
	return [
		{
			"id": "edit_junction", "text": TranslationServer.translate("Edit"), "icon": "radial_edit", "order": RadialItems.ORDER_EDIT,
			"action": func() -> void: shell.focus_regions().focus(UiShell.REGION_INSPECTOR),
		},
		{
			"id": "delete_junction", "text": TranslationServer.translate("Delete"), "icon": "radial_delete", "order": RadialItems.ORDER_DELETE,
			"danger": true, "action": func() -> void: editor.delete_junction(context.id),
		},
	]
