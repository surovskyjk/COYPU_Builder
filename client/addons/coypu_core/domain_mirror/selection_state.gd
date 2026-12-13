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

var _kind: StringName = KIND_NONE
var _id := ""


## Selects the object of `kind` named `id`. An empty `id` clears the selection. Emits [signal changed] only when the
## selection really changes.
func select(kind: StringName, id: String) -> void:
	if id.is_empty() or kind == KIND_NONE:
		clear()
		return
	if kind == _kind and id == _id:
		return
	_kind = kind
	_id = id
	changed.emit()


## Clears the selection. Emits [signal changed] only when something was selected.
func clear() -> void:
	if _kind == KIND_NONE and _id.is_empty():
		return
	_kind = KIND_NONE
	_id = ""
	changed.emit()


func kind() -> StringName:
	return _kind


func id() -> String:
	return _id


func is_selected(kind: StringName, id: String) -> bool:
	return _kind == kind and _id == id
