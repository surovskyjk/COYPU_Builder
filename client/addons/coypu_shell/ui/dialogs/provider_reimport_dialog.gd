class_name ProviderReimportDialog
extends ConfirmationDialog
## The confirmation before an online source is fetched again (T-156 B2, fix round 1). It names the source, the server the data comes from
## (its scheme and host only, since an address may carry a key in its path or query) and the area the stored request names. What it offers
## depends on [enum Offer]: Fetch when the server is known, Open Settings… for an Overpass server Settings refuse, Retry when the backend
## did not answer the provider list (fix round 2: a list that answered without the provider is UNKNOWN, with Cancel only), and nothing but
## Cancel while an import runs. Fetch emits [signal fetch_confirmed]; Retry emits [signal retry_requested]; Cancel, Escape and the close box
## send nothing.

enum Offer { FETCH, OPEN_SETTINGS, RETRY, BUSY, UNKNOWN }

signal fetch_confirmed(source_id: String)
signal settings_requested
signal retry_requested(source_id: String)

const SETTINGS_ACTION := &"open_settings"
const RETRY_ACTION := &"retry"
## The server goes on its own line: a host wrapped after "https://" reads as two addresses (T-156 B2, fix round 2, S14).
## The widest corridor the backend accepts (domain/sources.py MAX_CORRIDOR_BUFFER_M): a stored buffer beyond it is not described.
const MAX_BUFFER_M := 5000.0
## The narrowest buffer described in metres: a buffer under it would round to "0 m", so the line falls back to STORED_AREA (fix round 2, S12).
const MIN_BUFFER_M := 0.5
## The largest length the line shows, in metres or project units: a station, a box coordinate or a box extent beyond it is not described
## (fix round 2, S12).
const MAX_LENGTH_M := 1.0e7
## The scheme and host of a server address, as the confirmation shows them (T-156 B2): "https://overpass-api.de".
const SERVER_PATTERN := "^(https?)://([^/?#]+)"

var _source_id := ""
var _settings_button: Button
var _retry_button: Button


func _init() -> void:
	title = tr("Fetch online data")
	ok_button_text = tr("Fetch")
	cancel_button_text = tr("Cancel")
	dialog_autowrap = true
	min_size = Vector2i(460, 0)
	confirmed.connect(_on_confirmed)
	custom_action.connect(_on_custom_action)
	_settings_button = add_button(tr("Open Settings…"), false, SETTINGS_ACTION)
	_settings_button.visible = false
	_retry_button = add_button(tr("Retry"), false, RETRY_ACTION)
	_retry_button.visible = false


## Names the source, its server and its area, and pops the dialog up in the middle of the window. `server` is the scheme and host ("" when
## it is not known). `area` is the words [method area_text] gives. Cancel has the focus, so Enter cancels: a fetch is a request to a server,
## and a key pressed by habit must not send one.
func ask(source_id: String, source_name: String, server: String, area: String, offer: Offer = Offer.FETCH, provider_id := "") -> void:
	_source_id = source_id
	get_ok_button().visible = offer == Offer.FETCH
	_settings_button.visible = offer == Offer.OPEN_SETTINGS
	_retry_button.visible = offer == Offer.RETRY
	var lines := PackedStringArray([lead_text(offer, source_name, server, provider_id)])
	# An import running and an unknown provider say why nothing can be fetched; the area and the kept data have no part in that.
	if offer != Offer.BUSY and offer != Offer.UNKNOWN:
		lines.append(tr("Area: %s.") % area)
		lines.append(tr("The project keeps its current data until the new data arrives."))
	dialog_text = "\n\n".join(lines)
	popup_centered()
	get_cancel_button().grab_focus()


## The id of the source the dialog asks about, or "" before [method ask].
func source_id() -> String:
	return _source_id


func get_settings_button() -> Button:
	return _settings_button


func get_retry_button() -> Button:
	return _retry_button


## The first sentence for an offer: what Fetch would contact, what is missing, or why nothing can be fetched now.
static func lead_text(offer: Offer, source_name: String, server: String, provider_id := "") -> String:
	match offer:
		Offer.FETCH:
			return TranslationServer.translate("Fetch today’s data for “%s” from:\n%s?") % [source_name, server]
		Offer.OPEN_SETTINGS:
			return (
				TranslationServer.translate("Fetch today’s data for “%s”? No server is set for it, so it cannot be fetched yet. Set its address under “OpenStreetMap server (Overpass)” in Settings.") % source_name
			)
		Offer.RETRY:
			return TranslationServer.translate("The backend did not answer, so the server of “%s” is not known. Retry asks the backend again.") % source_name
		Offer.UNKNOWN:
			return (
				TranslationServer.translate("This version of Builder does not know the provider “%s”, so “%s” cannot be fetched again. Update Builder, or remove the source from the project.")
				% [provider_id, source_name]
			)
	return TranslationServer.translate("The import is running, so “%s” cannot be fetched yet.") % source_name


## The scheme and host of a server address (T-156 B2): `https://overpass-api.de` for `https://overpass-api.de/api/interpreter`. "" when the
## address has no scheme or host, or carries user information. The path, the query and the fragment are never shown.
static func scheme_and_host(url: String) -> String:
	var found := RegEx.create_from_string(SERVER_PATTERN).search(url)
	if found == null:
		return ""
	var authority := found.get_string(2)
	if authority.contains("@"):
		return ""
	return "%s://%s" % [found.get_string(1), authority]


## The area a stored request names, in words for the confirmation (T-156 B2, fix round 1). A request with no clip gets the default corridor,
## as the backend gives it. A clip whose fields are missing, not finite, out of range or of the wrong type gets [constant STORED_AREA]: its
## numbers are never shown. A buffer under [constant MIN_BUFFER_M], a station or box value beyond [constant MAX_LENGTH_M] and a box extent
## beyond it are out of range too (fix round 2, S12). `alignments` names a corridor's one alignment when it is listed; a station range is
## shown as km.
static func area_text(query: Dictionary, alignments: Array[Dictionary] = []) -> String:
	if not query.has("clip"):
		return TranslationServer.translate("the default corridor around the track")
	var clip: Variant = query["clip"]
	if not clip is Dictionary:
		return TranslationServer.translate("the area stored with this source")
	var shape := clip as Dictionary
	var kind: Variant = shape.get("type")
	if kind == "corridor":
		return _corridor_words(shape, alignments)
	if kind == "bbox":
		return _box_words(shape)
	return TranslationServer.translate("the area stored with this source")


static func _corridor_words(shape: Dictionary, alignments: Array[Dictionary]) -> String:
	var buffer: Variant = shape.get("buffer_m")
	if not _is_finite_number(buffer) or float(buffer) < MIN_BUFFER_M or float(buffer) > MAX_BUFFER_M:
		return TranslationServer.translate("the area stored with this source")
	var ids: Variant = shape.get("alignment_ids", [])
	if not ids is Array:
		return TranslationServer.translate("the area stored with this source")
	for id: Variant in ids as Array:
		if not id is String:
			return TranslationServer.translate("the area stored with this source")
	var station_from: Variant = shape.get("station_from")
	var station_to: Variant = shape.get("station_to")
	var ranged := station_from != null or station_to != null
	if (station_from != null and not _is_length(station_from)) or (station_to != null and not _is_length(station_to)):
		return TranslationServer.translate("the area stored with this source")
	if ranged and (ids as Array).size() > 1:
		return TranslationServer.translate("the area stored with this source")
	if station_from != null and station_to != null and float(station_from) >= float(station_to):
		return TranslationServer.translate("the area stored with this source")
	var metres := Fmt.number(float(roundi(float(buffer))), 0)
	var words := TranslationServer.translate("a corridor of %s m around %s") % [metres, _around_words(ids as Array, alignments)]
	if station_from != null:
		words += TranslationServer.translate(" from %s") % Fmt.station(float(station_from))
	if station_to != null:
		words += TranslationServer.translate(" to %s") % Fmt.station(float(station_to))
	return words


static func _around_words(ids: Array, alignments: Array[Dictionary]) -> String:
	if ids.is_empty():
		return TranslationServer.translate("the track")
	if ids.size() > 1:
		return TranslationServer.translate_plural("%s alignment", "%s alignments", ids.size()) % Fmt.count(ids.size())
	for alignment: Dictionary in alignments:
		if String(alignment.get("id", "")) == String(ids[0]) and alignment.get("name") is String:
			return TranslationServer.translate("“%s”") % String(alignment["name"])
	return TranslationServer.translate("the track")


static func _box_words(shape: Dictionary) -> String:
	for key: String in ["min_e", "min_n", "max_e", "max_n"]:
		if not _is_length(shape.get(key)):
			return TranslationServer.translate("the area stored with this source")
	var min_e := float(shape["min_e"])
	var min_n := float(shape["min_n"])
	var max_e := float(shape["max_e"])
	var max_n := float(shape["max_n"])
	if not (min_e < max_e and min_n < max_n):
		return TranslationServer.translate("the area stored with this source")
	# The extent is taken after the range check, so it is finite; an extent beyond the range is not described either.
	if max_e - min_e > MAX_LENGTH_M or max_n - min_n > MAX_LENGTH_M:
		return TranslationServer.translate("the area stored with this source")
	return TranslationServer.translate("a box %s by %s project units (east by north)") % [
		Fmt.number(max_e - min_e, 0),
		Fmt.number(max_n - min_n, 0),
	]


static func _is_finite_number(value: Variant) -> bool:
	return (value is float or value is int) and is_finite(float(value))


## A number the confirmation may show as a length or a coordinate: finite, and within MAX_LENGTH_M of zero.
static func _is_length(value: Variant) -> bool:
	return _is_finite_number(value) and absf(float(value)) <= MAX_LENGTH_M


func _on_confirmed() -> void:
	fetch_confirmed.emit(_source_id)


func _on_custom_action(action: StringName) -> void:
	if action == SETTINGS_ACTION:
		hide()
		settings_requested.emit()
	elif action == RETRY_ACTION:
		hide()
		retry_requested.emit(_source_id)
