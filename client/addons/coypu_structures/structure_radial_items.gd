class_name StructureRadialItems
extends RefCounted
## The Structures addon's items of the radial menu (T-274): edit or delete the structure under the pointer, and start a structure of a
## family at the station under the pointer.

const FAMILY_ICON := "structure_bridge"


static func register(menu: RadialMenu, editor: StructureEditor) -> void:
	menu.register(func(context: RadialContext) -> Array: return items(context, editor))


static func items(context: RadialContext, editor: StructureEditor) -> Array:
	if context.kind == RadialContext.STRUCTURE:
		return [
			{
				"id": "edit_structure", "text": TranslationServer.translate("Edit"), "icon": "radial_edit", "order": RadialItems.ORDER_EDIT,
				"action": func() -> void: editor.edit_structure(context.id),
			},
			{
				"id": "delete_structure", "text": TranslationServer.translate("Delete"), "icon": "radial_delete",
				"order": RadialItems.ORDER_DELETE, "danger": true, "action": func() -> void: editor.delete_structure(context.id),
			},
		]
	if not context.on_track():
		return []
	return [{
		"id": RadialItems.GROUP_ADD, "text": TranslationServer.translate("Add"), "icon": "radial_add", "order": RadialItems.ORDER_ADD,
		"children": [_family_group(context, editor)],
	}]


## The families that serve the track's mode. A choice sets the structure's start at the station; the next click on the track is its end.
static func _family_group(context: RadialContext, editor: StructureEditor) -> Dictionary:
	var children: Array = []
	for family: Dictionary in editor.families():
		if not (family.get("modes", []) as Array).has(context.track_mode):
			continue
		var family_name := String(family.get("name", ""))
		children.append({
			"id": "structure:%s" % family_name, "text": StructureEditor.family_title(family), "icon": FAMILY_ICON, "order": children.size(),
			"action": func() -> void: start_here(family_name, context, editor),
		})
	var why := TranslationServer.translate("No structure family serves this kind of track.")
	if not context.is_design:
		why = TranslationServer.translate("A structure stands on a design. Make an editable design from this track first.")
	return {
		"id": "add_structure", "text": TranslationServer.translate("Structure"), "icon": FAMILY_ICON, "order": 50,
		"enabled": context.is_design and not children.is_empty(), "why": why, "children": children,
	}


## Coroutine. The Structure tool with its start already set at the hit's station.
static func start_here(family: String, context: RadialContext, editor: StructureEditor) -> void:
	if await editor.start(family, context.track_id):
		editor.tool().click_station(StructureTool.snap(context.station), signf(context.offset) if absf(context.offset) > 0.5 else 0.0)
