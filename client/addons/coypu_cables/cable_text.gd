class_name CableText
extends RefCounted
## The words and the colours of the cables (T-282): a system's, a route type's, a connect role's and a piece's names, and the colour a
## system has in the 3D view, the cross-section and the table. The drawings have the same colours in their styles.

const SYSTEMS: Array[String] = ["power_mv", "power_lv", "traction_feeder", "return", "lighting", "heating", "earthing", "signalling", "telecom"]
const ROLES: Array[String] = ["signal", "lamp", "lubricator", "mast", "cabinet", "chamber", "object"]
## Power red, telecommunication orange, signalling blue; the rest told apart from them.
const COLOURS := {
	"power_mv": Color(0.62, 0.0, 0.16), "power_lv": Color(0.86, 0.06, 0.06), "traction_feeder": Color(0.5, 0.03, 0.03),
	"return": Color(0.12, 0.12, 0.55), "lighting": Color(0.98, 0.36, 0.3), "heating": Color(0.7, 0.05, 0.63),
	"earthing": Color(0.05, 0.55, 0.28), "signalling": Color(0.06, 0.36, 0.86), "telecom": Color(0.96, 0.5, 0.04),
}
const OTHER := Color(0.6, 0.6, 0.6)


static func colour(system: String) -> Color:
	return COLOURS.get(system, OTHER)


static func system_name(system: String) -> String:
	match system:
		"power_mv":
			return TranslationServer.translate("Medium-voltage power")
		"power_lv":
			return TranslationServer.translate("Low-voltage power")
		"traction_feeder":
			return TranslationServer.translate("Traction feeder")
		"return":
			return TranslationServer.translate("Return current")
		"lighting":
			return TranslationServer.translate("Lighting")
		"heating":
			return TranslationServer.translate("Switch heating")
		"earthing":
			return TranslationServer.translate("Earthing")
		"signalling":
			return TranslationServer.translate("Signalling")
		"telecom":
			return TranslationServer.translate("Telecommunication")
	return system


## The kind of object the rule connects, in the plural.
static func role_name(role: String) -> String:
	match role:
		"signal":
			return TranslationServer.translate("Signals")
		"lamp":
			return TranslationServer.translate("Lamps")
		"lubricator":
			return TranslationServer.translate("Rail lubricators")
		"mast":
			return TranslationServer.translate("Masts")
		"cabinet":
			return TranslationServer.translate("Cabinets")
		"chamber":
			return TranslationServer.translate("Cable chambers")
		"object":
			return TranslationServer.translate("Other objects")
	return role


static func form_name(form: String) -> String:
	match form:
		"trench":
			return TranslationServer.translate("Trench")
		"duct":
			return TranslationServer.translate("Ducts")
		"trough":
			return TranslationServer.translate("Trough")
		"under_track":
			return TranslationServer.translate("Under the track")
		"aerial":
			return TranslationServer.translate("Aerial, on poles")
	return form


## A route type as the pickers list it: its form, then its name with spaces.
static func type_label(type: Dictionary) -> String:
	return "%s: %s" % [form_name(String(type.get("form", ""))), readable(String(type.get("name", "")))]


## The name of a definition as text: `trench_cable` reads "trench cable".
static func readable(name: String) -> String:
	return name.replace("_", " ")


## The name of an object a cable can end at, with its station when it stands on a design.
static func object_label(object: Dictionary) -> String:
	var name := readable(String(object.get("name", "")))
	if object.get("station") == null:
		return name
	return TranslationServer.translate("%s at %s") % [name, Fmt.station(float(object["station"]))]
