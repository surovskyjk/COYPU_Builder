class_name RuleGhost
extends Node3D
## The ghost of a rule generator (T-198, contract item 3): while a track range is picked or a parameter edited, `generator.preview` runs the
## rule on the inputs and returns each slot's mesh key and transform, and the ghost draws them as T-193's ghost draws a preview: the
## backend's rows set as MultiMesh buffers, unchanged. Nothing is committed until the dialog's OK.
##
## Both previews go through T-193's coalesced [PlacementPreviewLoop]: the pointer's snap (`object.preview`, which names the track and the
## station under the pointer) and the rule's run (`generator.preview`). Each loop keeps at most one preview in flight, and the newest
## request wins. A refusal hides the ghost and keeps its sentence; the places the rule could not fill come with each reply.

## A preview was drawn: `reply` is its `generator.preview` result.
signal previewed(reply: Dictionary)
## A preview was refused: `error` is the envelope's error, with its key and arguments.
signal refused(error: Dictionary)
## The pointer was snapped: `reply` is the `object.preview` result (its `track_id` and `s`, or no track).
signal snapped(reply: Dictionary)

var _ghost := PlacementGhost.new()
var _rule_loop: PlacementPreviewLoop
var _snap_loop: PlacementPreviewLoop
var _reply: Dictionary = {}
var _snap: Dictionary = {}
var _error: Dictionary = {}
var _updates := 0


## An editing overlay (T-234): drawn on the overlay layer, which the presentation look takes away from the cameras when the overlays are off.
func _enter_tree() -> void:
	ViewLook.tag_overlay(self)


func _init(request: Callable = Callable()) -> void:
	name = "RuleGhost"
	add_child(_ghost)
	_rule_loop = PlacementPreviewLoop.new(request, "generator.preview", Callable(self, "_on_rule_reply"))
	_snap_loop = PlacementPreviewLoop.new(request, "object.preview", Callable(self, "_on_snap_reply"))


func set_request(request: Callable) -> void:
	_rule_loop.set_request(request)
	_snap_loop.set_request(request)


func set_meshes(meshes: ObjectMeshes) -> void:
	_ghost.set_meshes(meshes)


func ghost() -> PlacementGhost:
	return _ghost


func rule_loop() -> PlacementPreviewLoop:
	return _rule_loop


func snap_loop() -> PlacementPreviewLoop:
	return _snap_loop


## Starts drawing previews; replies of an earlier run are dropped.
func begin() -> void:
	_reply = {}
	_snap = {}
	_error = {}
	_rule_loop.begin()
	_snap_loop.begin()


func is_active() -> bool:
	return _rule_loop.is_active()


## Stops: replies still in flight are dropped and the ghost hides.
func end() -> void:
	_rule_loop.stop()
	_snap_loop.stop()
	_ghost.hide_ghost()


## The rule's inputs to preview: `generator.preview`'s params without `seq` (`kind`, `ref`, `spec`, `parameters`). Sent when no preview is
## in flight, else when the one in flight is answered; only the newest is sent.
func set_spec(params: Dictionary) -> void:
	_rule_loop.set_params(params)
	_rule_loop.pump()


## The pointer's hit (E, N, H) in 64 bits, snapped to a track by `object.preview` with the item `ref` (one the rule places on a track).
func set_pointer(e: float, n: float, h: float, ref: String) -> void:
	_snap_loop.set_params({
		"ref": ref,
		"pointer": {"e": e, "n": n, "h": h},
		"snap": {"track": true, "station_step": 0.0, "offset_step": 0.0, "attach": false, "height_ref": null},
		"heading": 0.0,
	})
	_snap_loop.pump()


## The newest preview drawn, or an empty dictionary.
func reply() -> Dictionary:
	return _reply


## The newest snap, or an empty dictionary.
func snap() -> Dictionary:
	return _snap


## The newest refusal's error, or an empty dictionary when the newest preview was drawn.
func error() -> Dictionary:
	return _error


## The places the newest preview could not fill.
func not_placed() -> Array:
	return _reply.get("not_placed", [])


## How many previews were drawn.
func updates() -> int:
	return _updates


func _on_rule_reply(_seq: int, envelope: IpcEnvelope) -> void:
	if envelope.type != "res":
		_error = envelope.error
		_reply = {}
		_ghost.hide_ghost()
		refused.emit(_error)
		return
	_error = {}
	_reply = envelope.result
	_updates += 1
	_ghost.show_groups(_reply.get("groups", []), envelope.blobs.get("transforms", PackedFloat32Array()), not not_placed().is_empty())
	previewed.emit(_reply)


func _on_snap_reply(_seq: int, envelope: IpcEnvelope) -> void:
	if envelope.type != "res":
		return
	_snap = envelope.result
	snapped.emit(_snap)
