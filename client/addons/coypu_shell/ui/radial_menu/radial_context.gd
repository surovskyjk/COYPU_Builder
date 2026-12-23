class_name RadialContext
extends RefCounted
## What the radial menu was opened on (T-274): what a provider ([method RadialMenu.register]) reads to choose its items. The composition
## root fills it from the pick under the pointer; the menu itself only shows [member title] and [member detail] in its hub.

const TRACK := &"track"
const CORRIDOR := &"corridor"
const OBJECT := &"object"
const STRUCTURE := &"structure"
const JUNCTION := &"junction"
## A context object: a building, a tree or water of an imported source.
const CONTEXT := &"context"
const GROUND := &"ground"
const NOTHING := &"nothing"

const VIEW_3D := &"3d"
const VIEW_PLAN := &"plan"

## What was hit (one of the kinds above) and its id: an alignment's, an object's, a structure's, a junction's or a context object's.
var kind: StringName = NOTHING
var id := ""
## The hit's name, such as "Track 1" or "Terrain", and the line below it, such as "km 12.345".
var title := ""
var detail := ""
## Where it is, base-relative in float64; empty when the pointer met nothing.
var position := PackedFloat64Array()
## The layer the hit is drawn in ([LayerState]'s id), or "".
var layer_id := ""
## The nearest design or imported alignment, when one is near: its id, name and mode, whether it is an editable design, the station and
## the offset (m, positive to the left).
var track_id := ""
var track_name := ""
var track_mode := ""
var is_design := false
var station := NAN
var offset := NAN
## The view it was opened in, and the selection at that moment.
var view: StringName = VIEW_3D
var selection_kind: StringName = &""
var selection_id := ""
## What only one kind has: a context object's summary (`info`), a corridor place, a junction's or a structure's record.
var record: Dictionary = {}


func has_position() -> bool:
	return position.size() == 3


## Whether a track is near enough for the items that act at a station.
func has_station() -> bool:
	return not track_id.is_empty() and not is_nan(station)


## Whether the hit is a track itself, or its corridor: where the items of a design come first.
func on_track() -> bool:
	return kind == TRACK or kind == CORRIDOR


## Whether nothing that can be selected was hit.
func on_ground() -> bool:
	return kind == GROUND or kind == NOTHING
