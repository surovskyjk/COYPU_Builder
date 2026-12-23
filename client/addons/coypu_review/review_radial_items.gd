class_name ReviewRadialItems
extends RefCounted
## The Review addon's item of the radial menu (T-274): a new topic from the view, with what is selected.


static func register(menu: RadialMenu, editor: ReviewEditor) -> void:
	menu.register(func(context: RadialContext) -> Array: return items(context, editor))


static func items(_context: RadialContext, editor: ReviewEditor) -> Array:
	return [{
		"id": "new_topic", "text": TranslationServer.translate("New review topic here…"), "icon": "radial_topic", "order": RadialItems.ORDER_TOPIC,
		"action": func() -> void: editor.add_topic_from_view(),
	}]
