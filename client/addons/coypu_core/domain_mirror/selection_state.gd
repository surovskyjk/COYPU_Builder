class_name SelectionState
extends RefCounted
## The one selected object of the client, or none (T-142). Pure state: no scene tree, no backend. The Layers panel
## writes it and the Inspector (T-143) reads it; a later 3D picker or an MCP tool writes the same object. [Session]
## owns the instance and forwards [signal changed] to [signal EventBus.selection_changed].

signal changed()

const KIND_NONE := &""
const KIND_ALIGNMENT := &"alignment"
const KIND_SOURCE := &"source"
## A context object (T-155): its id is the feature's GUID, and [method Session.context_object] holds its summary.
const KIND_CONTEXT := &"context"
## A placed object (T-193): its id is the object's entity id; the Library addon's Inspector section shows it.
const KIND_OBJECT := &"object"
## A placed junction (T-188): its id is the junction's entity id; the Junctions addon's Inspector section shows it.
const KIND_JUNCTION := &"junction"
## A place on a built corridor's surface (T-260): its id is [method corridor_id] of its [method detail], which is
## `{design_id, station, link_code, region_id, offset, side}` (side 1 left, -1 right). The Cross-section addon's Inspector section shows it.
const KIND_CORRIDOR := &"corridor"
## A placed structure (T-260): its id is the structure's entity id; the Structures addon's Inspector section shows it.
const KIND_STRUCTURE := &"structure"
## A place label (T-275): its id is the label's entity id; the Labels addon's Inspector section shows it.
const KIND_LABEL := &"label"


## A cable route or a cable (T-282), chosen in the table of the cables: `id` is its entity.
const KIND_CABLE := &"cable"
## A node or a link of the drainage (T-330): its id is its entity.
const KIND_DRAINAGE := &"drainage"

var _kind: StringName = KIND_NONE
var _id := ""
var _detail: Dictionary = {}


## Selects the object of `kind` named `id`, with `detail` (what a [constant KIND_CORRIDOR] selection is). An empty `id` clears the
## selection. Emits [signal changed] only when the selection really changes.
func select(kind: StringName, id: String, detail: Dictionary = {}) -> void:
	if id.is_empty() or kind == KIND_NONE:
		clear()
		return
	if kind == _kind and id == _id and detail == _detail:
		return
	_kind = kind
	_id = id
	_detail = detail.duplicate(true)
	changed.emit()


## Selects the place `detail` on a corridor (T-260): `{design_id, station, link_code, region_id}`, with `offset` and `side` when known.
func select_corridor(detail: Dictionary) -> void:
	select(KIND_CORRIDOR, corridor_id(detail), detail)


## The id of a corridor selection: its design, its station to the millimetre, its link code and its side.
static func corridor_id(detail: Dictionary) -> String:
	return "%s@%.3f@%s@%d" % [String(detail.get("design_id", "")), float(detail.get("station", 0.0)), String(detail.get("link_code", "")),
		int(detail.get("side", 0))]


## Clears the selection. Emits [signal changed] only when something was selected.
func clear() -> void:
	if _kind == KIND_NONE and _id.is_empty():
		return
	_kind = KIND_NONE
	_id = ""
	_detail = {}
	changed.emit()


func kind() -> StringName:
	return _kind


func id() -> String:
	return _id


## What the selection holds beyond its kind and id: a corridor selection's place (T-260); empty for every other kind.
func detail() -> Dictionary:
	return _detail.duplicate(true)


func is_selected(kind: StringName, id: String) -> bool:
	return _kind == kind and _id == id
