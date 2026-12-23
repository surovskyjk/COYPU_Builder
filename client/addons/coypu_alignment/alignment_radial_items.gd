class_name AlignmentRadialItems
extends RefCounted
## The Alignment addon's items of the radial menu (T-274): edit the design under the pointer, or make one from an imported track, and the
## design's line speed.


static func register(menu: RadialMenu, editor: AlignmentEditor, shell: UiShell) -> void:
	menu.register(func(context: RadialContext) -> Array: return items(context, editor, shell))


static func items(context: RadialContext, editor: AlignmentEditor, shell: UiShell) -> Array:
	if not context.on_track():
		return []
	var out: Array = []
	if context.is_design:
		var editing := editor.is_active() and editor.design_id() == context.track_id
		out.append({
			"id": "edit_alignment", "text": TranslationServer.translate("Edit alignment"), "icon": "alignment_design",
			"order": RadialItems.ORDER_EDIT, "enabled": not editing,
			"why": TranslationServer.translate("This design is already being edited."),
			"action": func() -> void: editor.enter(context.track_id),
		})
	else:
		out.append({
			"id": "derive_design", "text": TranslationServer.translate("Make an editable design…"), "icon": "alignment_design",
			"order": RadialItems.ORDER_EDIT,
			"action": func() -> void: editor.derive_dialog().open_for(context.track_id),
		})
	out.append({
		"id": "line_speed", "text": TranslationServer.translate("Line speed…"), "icon": "radial_speed", "order": RadialItems.ORDER_SPEED,
		"enabled": context.is_design, "why": TranslationServer.translate("Only a design has a line speed to set."),
		"action": func() -> void: focus_line_speed(shell),
	})
	return out


## Puts the keyboard in the Inspector's line speed field, which the selection of the design shows. The Inspector rebuilds at the end of
## the frame, so the field is looked for on the next ones.
static func focus_line_speed(shell: UiShell) -> void:
	shell.focus_regions().focus(UiShell.REGION_INSPECTOR)
	for _frame in 10:
		await shell.get_tree().process_frame
		var field := shell.inspector_panel().find_child("LineSpeed", true, false) as LineEdit
		if field != null and field.is_visible_in_tree():
			field.grab_focus()
			field.select_all()
			return
