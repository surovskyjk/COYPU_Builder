class_name ParameterText
extends RefCounted
## What the interface calls the parameters of a library entry (T-350). A definition gives only their identifiers, so the common ones have
## a name in the interface's language here; any other is shown as a person reads its identifier. All static.


static func title(parameter: String) -> String:
	match parameter:
		"height":
			return TranslationServer.translate("Height")
		"width":
			return TranslationServer.translate("Width")
		"length":
			return TranslationServer.translate("Length")
		"depth":
			return TranslationServer.translate("Depth")
		"radius":
			return TranslationServer.translate("Radius")
		"thickness":
			return TranslationServer.translate("Thickness")
		"size":
			return TranslationServer.translate("Size")
		"offset":
			return TranslationServer.translate("Offset")
		"text":
			return TranslationServer.translate("Text")
		"label":
			return TranslationServer.translate("Label")
		"aspect":
			return TranslationServer.translate("Aspect", "signal")
		"mast_height":
			return TranslationServer.translate("Mast height")
		"head_height":
			return TranslationServer.translate("Head height")
		"post_radius":
			return TranslationServer.translate("Post radius")
		"board_width":
			return TranslationServer.translate("Board width")
		"board_height":
			return TranslationServer.translate("Board height")
		"board_bottom":
			return TranslationServer.translate("Board above the ground")
		"platform_height":
			return TranslationServer.translate("Platform height")
		"contact_height":
			return TranslationServer.translate("Contact wire height")
		"footing":
			return TranslationServer.translate("Footing")
		"base_level":
			return TranslationServer.translate("Base level")
	return parameter.capitalize()
