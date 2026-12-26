class_name VehicleNames
extends RefCounted
## The vehicles a trip or a duty can name: those of the project's runs, by the names they have (T-311).

static var _names := {}  # trainset id -> name


## Coroutine. Reads the names of the vehicles the project's runs have.
static func read() -> void:
	_names.clear()
	for summary: Dictionary in Session.runs():
		var id: Variant = summary.get("trainset_id")
		if not id is String or _names.has(id):
			continue
		var dto: Variant = await Session.fetch_trainset(id)
		if dto is Dictionary:
			_names[id] = String(dto.get("name", id))


## For a test: the names as they are.
static func set_names(names: Dictionary) -> void:
	_names = names


static func ids() -> Array:
	return _names.keys()


static func name_of(id: Variant) -> String:
	if not id is String or String(id).is_empty():
		return ""
	return String(_names.get(id, TranslationServer.translate("another vehicle")))


## The id of the vehicle `typed` names, whatever its capitals; "" when there is none.
static func find(typed: String) -> String:
	for id: String in _names:
		if String(_names[id]).strip_edges().to_lower() == typed.strip_edges().to_lower():
			return id
	return ""
