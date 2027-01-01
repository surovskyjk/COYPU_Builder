class_name XrMarkupTool
extends Node3D
## Markups in VR (T-239, contract 1; ADR 0026 §4): a pin at what the right hand's ray hits, with a category, a short text, the left
## eye's picture and the head's pose, made into a review topic through the command the desktop uses, `review.create` with
## `origin: "vr"`, so it exports to BCF with no VR-specific path.
##
## With Markup on (the panel's Markup entry), the right trigger on a scene hit ([method press]) keeps, at that moment:
## - the hit's position as the topic's pin, (E, N, H) in float64, from the pointer's float64 base-relative hit through [Origin];
## - the entity id and kind of the hit ([method XrPointer.hit]); a hit without an entity (the terrain, the context) keeps none;
## - the head's pose: its float64 base-relative position, and its basis, in the world frame (the table-top's scaled frame included);
## - the left eye's vertical field of view and aspect ratio, and its picture of the frame last drawn ([EyeSnapshot]).
##
## A pin appears at the hit, placed through [Origin], and the panel's markup page ([XrMarkupPanel]) asks for the category and the text.
## Cancel removes the pin. Save ([method save]) first uploads the picture kept since the trigger ([method SnapshotUpload.upload]), and
## only once that has answered its SHA-256 sends `review.create` with the title, the category, the text, the entity as the component,
## one viewpoint ([method ReviewCamera.from_pose] of the pose at the trigger, the entity selected, the snapshot's SHA-256), the pin,
## `origin: "vr"` and the author of the `review.author` setting. A failure of either call removes the pin and shows its reason on the
## page; a failed upload sends no `review.create`. A trigger that found no picture to read makes a topic whose viewpoint has none.
##
## The node sits under the world node with an identity transform, as [XrMeasureTool] does; its pin keeps its size in the room on the
## table-top. The rig runs the frame ([method update] after [method XrRig.advance]): the scene's [method _process] calls it while the rig
## is active, and a test calls it directly.

## The markup was saved as a topic (`topic_id`), cancelled, or failed.
signal finished(topic_id: String)
## Markup was switched on or off.
signal toggled(on: bool)

const ISSUE := "issue"
const COMMENT := "comment"
const QUESTION := "question"
const CATEGORIES: Array[String] = [ISSUE, COMMENT, QUESTION]
## The short texts, as keys; [method text_of] gives each in the user's language.
const TEXTS: Array[String] = [
	"markup.check_clearance", "markup.check_position", "markup.check_height", "markup.missing_element", "markup.conflict",
	"markup.looks_wrong", "markup.note_for_later",
]
const ORIGIN_VR := "vr"
## The reasons a markup fails on the client's side, as keys; [method reason_text] gives each sentence. A refused `review.create` keeps
## the backend's own key.
const UPLOAD_FAILED := "xr.markup_upload_failed"
const CREATE_FAILED := "xr.markup_create_failed"
## A backend's answer longer than this is not shown in the headset.
const DETAIL_MOST := 120
const PIN_RADIUS_M := 0.06
const PIN_COLOUR := Color(1.0, 0.35, 0.25)
## The eye's lens when no XR interface answers: the headset camera's own field of view, and a square picture.
const FALLBACK_ASPECT := 1.0
## The XR interface's view of the left eye.
const LEFT_EYE_VIEW := 0
const _UUID := "^[0-9a-fA-F]{8}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{12}$"

enum State { OFF, ARMED, PENDING, SAVING }

var _rig: XrRig
var _listing := false
var _snapshot: EyeSnapshot
var _session := Callable()  # () -> ReviewSession
var _entities := Callable()  # (entity_id) -> {name, station}
var _request := Callable()  # (method, params) -> IpcEnvelope
var _state := State.OFF
var _pending := {}
var _pin := MeshInstance3D.new()
var _error_key := ""
var _error_text := ""
var _uuid := RegEx.create_from_string(_UUID)


func _init() -> void:
	name = "XrMarkup"
	process_priority = 1001
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.albedo_color = PIN_COLOUR
	material.no_depth_test = true
	material.render_priority = 5
	var sphere := SphereMesh.new()
	sphere.radius = PIN_RADIUS_M
	sphere.height = PIN_RADIUS_M * 2.0
	sphere.radial_segments = 16
	sphere.rings = 8
	_pin.name = "Pin"
	_pin.mesh = sphere
	_pin.material_override = material
	_pin.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_pin.visible = false
	add_child(_pin)


## Wires the tool to `rig` (its input, pointer, head and panel) and `snapshot` (the left eye's picture). `session` is a Callable
## `() -> ReviewSession` that answers the review topics' session, or null while there is none; `entities` is `(entity_id) ->
## {name: String, station: float or null}`, empty for an id the project does not hold.
func setup(rig: XrRig, snapshot: EyeSnapshot, session: Callable, entities: Callable) -> void:
	_rig = rig
	_snapshot = snapshot
	_session = session
	_entities = entities
	var ui := rig.panel().ui()
	ui.markup_pressed.connect(func() -> void: set_on(_state == State.OFF))
	ui.measure_pressed.connect(func() -> void:
		if rig.is_measuring() and _state != State.OFF:
			set_on(false))
	var page := ui.markup_page()
	page.save_pressed.connect(func() -> void: save())
	page.cancel_pressed.connect(cancel)


## Test seam: the Callable `(method, params) -> IpcEnvelope` `review.create` goes through. Empty restores [method Backend.request].
func set_request_override(override: Callable) -> void:
	_request = override


func state() -> State:
	return _state


## Whether a markup that was saved is not told by [signal finished] yet: the tool is armed again, and the topics are being read (T-325).
func is_listing() -> bool:
	return _listing


func is_on() -> bool:
	return _state != State.OFF


## Switches Markup on or off. On switches measuring off; off cancels a markup not yet saved.
func set_on(on: bool) -> void:
	if on == is_on():
		return
	if on:
		_state = State.ARMED
		if _rig != null and _rig.is_measuring():
			_rig.set_measuring(false)
	else:
		if _state == State.PENDING:
			cancel()
		# A save under way ends by itself; it leaves Markup off.
		_state = State.OFF
		if _rig != null:
			_rig.panel().ui().markup_page().close()
	if _rig != null:
		_rig.panel().ui().set_markup(on)
	toggled.emit(on)


## One frame, after the rig's: with Markup on and no markup pending, the right trigger pulled at the scene (not at the panel) pins a
## markup at the pointer's hit. The pin keeps its size in the room on the table-top.
func update() -> void:
	if _rig == null:
		return
	var table := _rig.mode == XrRig.Mode.TABLE
	var size := _rig.table_mode().denominator() if table else 1.0
	if _pin.scale.x != size:
		_pin.scale = Vector3.ONE * size
	if _state == State.ARMED and not _rig.pointer().on_panel() and _rig.input().just_pressed(_rig.input().pointing, &"trigger_click"):
		press(_rig.pointer().hit())


func _process(_delta: float) -> void:
	if _rig != null and is_instance_valid(_rig) and _rig.active:
		update()


## The trigger at `hit` (a [method XrPointer.hit]): keeps the markup's pin, entity, head pose, lens and picture at this moment, shows the
## pin and opens the panel's page. Returns false, and keeps nothing, when Markup is off, a markup is pending, or the hit is empty.
func press(hit: Dictionary) -> bool:
	if _state != State.ARMED or hit.is_empty() or not (hit.get("position") is PackedFloat64Array):
		return false
	var at := (hit["position"] as PackedFloat64Array).duplicate()
	var entity_id := String(hit.get("entity_id", ""))
	var kind := String(hit.get("kind", ""))
	if not is_entity(entity_id):
		entity_id = ""
	var lens := eye_lens()
	_pending = {
		"base": at,
		"pin": Origin.from_render64(Origin.diff64(at, Origin.render_origin())),
		"entity_id": entity_id,
		"kind": kind,
		"head": _rig.head_position64(),
		"head_basis": head_basis(),
		"fov_deg": float(lens["fov_deg"]),
		"aspect": float(lens["aspect"]),
		"image": _snapshot.capture() if _snapshot != null else null,
	}
	_error_key = ""
	_error_text = ""
	Origin.place(_pin, at)
	_pin.visible = true
	_state = State.PENDING
	_rig.panel().ui().markup_page().open_for(heading())
	return true


## The markup kept at the trigger: `base` (the hit, base-relative float64), `pin` ((E, N, H) float64), `entity_id`, `kind`, `head`
## (base-relative float64), `head_basis`, `fov_deg`, `aspect` and `image`; empty while none is pending.
func pending() -> Dictionary:
	return _pending.duplicate()


## The pin at the hit, shown while a markup is pending.
func pin() -> MeshInstance3D:
	return _pin


## The head's basis in the world frame now: the origin's basis (the table-top's scale and yaw included) times the headset's, with the
## scale taken out.
func head_basis() -> Basis:
	return (_rig.basis * _rig.camera().basis).orthonormalized()


## The left eye's vertical field of view in degrees and its aspect ratio (width over height), from the XR interface's projection of
## view 0; the headset camera's field of view and a square picture when no interface answers.
func eye_lens() -> Dictionary:
	var interface := XRServer.primary_interface
	if interface == null or not interface.is_initialized():
		return {"fov_deg": float(_rig.camera().fov) if _rig != null else ReviewCamera.DEFAULT_FOV_DEG, "aspect": FALLBACK_ASPECT}
	var target := interface.get_render_target_size()
	var aspect := target.x / target.y if target.y > 0.0 else FALLBACK_ASPECT
	return lens_of(interface.get_projection_for_view(LEFT_EYE_VIEW, aspect, XrRig.NEAR_M, XrRig.FAR_M))



## The vertical field of view (degrees) and the aspect ratio of a perspective projection, its frustum asymmetric or not: from the tangents
## of its four half-angles.
static func lens_of(projection: Projection) -> Dictionary:
	var x := float(projection[0][0])
	var y := float(projection[1][1])
	var a := float(projection[2][0])
	var b := float(projection[2][1])
	if absf(x) < 1e-12 or absf(y) < 1e-12:
		return {"fov_deg": ReviewCamera.DEFAULT_FOV_DEG, "aspect": FALLBACK_ASPECT}
	var top := (1.0 + b) / y
	var bottom := (b - 1.0) / y
	var right := (1.0 + a) / x
	var left := (a - 1.0) / x
	return {"fov_deg": rad_to_deg(atan(top) - atan(bottom)), "aspect": (right - left) / (top - bottom)}


## What the page's heading says: the entity hit, or the place.
func heading() -> String:
	var name_text := _entity_text()
	return tr("New markup on %s") % name_text if not name_text.is_empty() else tr("New markup here")


## Cancels the pending markup: the pin goes and the page closes. Markup stays on. After a failure it closes the page.
func cancel() -> void:
	if _state != State.PENDING:
		if _state != State.SAVING and _rig != null:
			_rig.panel().ui().markup_page().close()
		return
	_clear_pending()
	_state = State.ARMED
	finished.emit("")


## Coroutine. Saves the pending markup with the page's category and text: the upload, then `review.create`. Returns the new topic's id,
## or "" when nothing was saved ([method error_key] says why).
func save() -> String:
	if _state != State.PENDING:
		return ""
	var page := _rig.panel().ui().markup_page()
	var category := page.category()
	var text_key := page.text_key()
	if text_key.is_empty():
		return ""
	_state = State.SAVING
	page.set_busy(true)
	page.set_status(tr("Saving the markup…"), false)
	var sha := ""
	var image: Image = _pending.get("image")
	if image != null:
		var png := EyeSnapshot.encode(image)
		sha = await SnapshotUpload.upload(png)
		if sha.is_empty():
			return _fail(UPLOAD_FAILED, SnapshotUpload.last_error())
	var params := create_params(category, text_key, sha)
	var envelope := await _call("review.create", params)
	if envelope == null or envelope.type != "res":
		var key := String(envelope.error.get("key", "")) if envelope != null else ""
		var detail := Messages.of_error(envelope.error) if envelope != null else tr("The calculation service did not answer.")
		return _fail(key if not key.is_empty() else CREATE_FAILED, detail)
	var topic_id := String(envelope.result.get("id", ""))
	_clear_pending()
	_settle()
	page.set_busy(false)
	var session := _review_session()
	if session != null:
		_listing = true
		await session.refresh()
		_listing = false
	finished.emit(topic_id)
	return topic_id


## The `review.create` params of the pending markup with `category`, the text `text_key` and the snapshot `sha` ("" for none).
func create_params(category: String, text_key: String, sha: String) -> Dictionary:
	var entity_id := String(_pending.get("entity_id", ""))
	var components: Array = [entity_id] if not entity_id.is_empty() else []
	var world := ReviewCamera.from_pose(_pending["head"], _pending["head_basis"], float(_pending["fov_deg"]), float(_pending["aspect"]))
	var pin: PackedFloat64Array = _pending["pin"]
	var params := {
		"title": title(category, text_key),
		"topic_type": topic_type(category),
		"description": text_of(text_key),
		"components": components,
		"pin": Array(pin),
		"viewpoint": {"camera": ReviewCamera.to_wire(world), "selected": components.duplicate(), "snapshot": null if sha.is_empty() else sha},
		"origin": ORIGIN_VR,
	}
	var session := _review_session()
	if session != null and not session.author().is_empty():
		params["author"] = session.author()
	return params


## The topic's title: the category's word, the text and the entity's name, with its station when it stands on a track.
func title(category: String, text_key: String) -> String:
	var name_text := _entity_text()
	if name_text.is_empty():
		return tr("%s: %s") % [category_word(category), text_of(text_key)]
	return tr("%s: %s, %s") % [category_word(category), text_of(text_key), name_text]


## Why the last markup failed, as a key ([constant UPLOAD_FAILED], [constant CREATE_FAILED] or the backend's own), or "".
func error_key() -> String:
	return _error_key


## The sentence shown on the page for the last failure, or "".
func error_text() -> String:
	return _error_text


## Why the last markup failed, in one short sentence for the tour's card, or "" (T-325). What the backend said is in the app's log.
func error_reason() -> String:
	if _error_key.is_empty():
		return ""
	var reason := reason_text(_error_key)
	return reason if not reason.is_empty() else reason_text(CREATE_FAILED)


## Whether `entity_id` names a project entity a topic can hold: an entity id is a UUID. A context feature's own id is not.
func is_entity(entity_id: String) -> bool:
	return not entity_id.is_empty() and _uuid.search(entity_id) != null


## The BCF topic type of a category: the word the desktop's types use.
static func topic_type(category: String) -> String:
	match category:
		COMMENT:
			return "Comment"
		QUESTION:
			return "Question"
	return "Issue"


## The category of a topic type, or "" for a type that is none of the three.
static func category_of(topic_type_value: String) -> String:
	match topic_type_value.to_lower():
		ISSUE:
			return ISSUE
		COMMENT:
			return COMMENT
		QUESTION:
			return QUESTION
	return ""


## A category's word, in the user's language.
static func category_word(category: String) -> String:
	match category:
		COMMENT:
			return TranslationServer.translate("Comment", "review topic type")
		QUESTION:
			return TranslationServer.translate("Question", "review topic type")
	return TranslationServer.translate("Issue", "review topic type")


## A short text's sentence, in the user's language.
static func text_of(key: String) -> String:
	match key:
		"markup.check_clearance":
			return TranslationServer.translate("Check the clearance")
		"markup.check_position":
			return TranslationServer.translate("Check the position")
		"markup.check_height":
			return TranslationServer.translate("Check the height")
		"markup.missing_element":
			return TranslationServer.translate("Something is missing here")
		"markup.conflict":
			return TranslationServer.translate("Conflict with another element")
		"markup.looks_wrong":
			return TranslationServer.translate("This looks wrong")
		"markup.note_for_later":
			return TranslationServer.translate("Note for later")
	return key


## The sentence of a client-side failure key.
static func reason_text(key: String) -> String:
	match key:
		UPLOAD_FAILED:
			return TranslationServer.translate("The picture could not be sent, so no topic was made.")
		CREATE_FAILED:
			return TranslationServer.translate("The topic could not be made.")
	return ""


func _entity_text() -> String:
	var entity_id := String(_pending.get("entity_id", ""))
	if entity_id.is_empty() or not _entities.is_valid():
		return ""
	var entity: Dictionary = _entities.call(entity_id)
	var name_text := String(entity.get("name", ""))
	if name_text.is_empty():
		return ""
	var station: Variant = entity.get("station")
	if station is float or station is int:
		return tr("%s at %s") % [name_text, Fmt.station(float(station))]
	return name_text


func _fail(key: String, detail: String) -> String:
	_error_key = key
	var reason := reason_text(key)
	print("XrMarkup: no topic was made (%s): %s" % [key, detail])
	# A long answer (which program holds the file, on which computer and for whom) is for the log, not for a page in the headset.
	var told := detail if detail.length() <= DETAIL_MOST else ""
	_error_text = " ".join([reason, told].filter(func(part: String) -> bool: return not part.is_empty()))
	if _error_text.is_empty():
		_error_text = reason_text(CREATE_FAILED)
	_clear_pending(false)
	_settle()
	if _state != State.OFF:
		_rig.panel().ui().markup_page().show_failure(_error_text)
	else:
		_rig.panel().ui().markup_page().close()
	finished.emit("")
	return ""


## After a save, Markup is armed again for the next markup, unless it was switched off meanwhile.
func _settle() -> void:
	if _state == State.SAVING:
		_state = State.ARMED


func _clear_pending(close_page: bool = true) -> void:
	_pending = {}
	Origin.unplace(_pin)
	_pin.visible = false
	if close_page and _rig != null:
		_rig.panel().ui().markup_page().close()


func _review_session() -> ReviewSession:
	if not _session.is_valid():
		return null
	var found: Variant = _session.call()
	return found as ReviewSession if found is ReviewSession else null


func _call(method: String, params: Dictionary) -> IpcEnvelope:
	if _request.is_valid():
		var replaced: Variant = await _request.call(method, params)
		return replaced as IpcEnvelope if replaced is IpcEnvelope else null
	return await Backend.request(method, params)
