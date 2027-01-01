class_name LabelItem
extends RefCounted
## One label the view may show (T-275): a stored place label, or a name the model or the context data carries. It holds what the layer
## draws and what a click on it selects. The place is float64, in Godot axes relative to the base point (ADR 0026 §3).

## The categories, in the order of the Layers panel's rows. `design` and `km` name the tracks, `train` the train of the ride, `junction` the junctions and `building` the
## context data's buildings; the other seven are the stored labels' own, and the model's names share them.
const DESIGN := "design"
const KM := "km"
const TRAIN := "train"  # the train of the ride (T-353)
const PLACE := "place"
const STATION := "station"
const STOP := "stop"
const STRUCTURE := "structure"
const JUNCTION := "junction"
const ROAD := "road"
const WATER := "water"
const BUILDING := "building"
const NOTE := "note"
const CATEGORIES: Array[String] = [DESIGN, KM, TRAIN, PLACE, STATION, STOP, STRUCTURE, JUNCTION, ROAD, WATER, BUILDING, NOTE]
## The categories a stored label takes, as `label.add` names them.
const STORED_CATEGORIES: Array[String] = [PLACE, STATION, STOP, STRUCTURE, ROAD, WATER, NOTE]

const COLOURS := {
	DESIGN: Color("#6fd08c"),
	KM: Color("#9aa4ae"),
	PLACE: Color("#e8ecf0"),
	STATION: Color("#5aa9ff"),
	STOP: Color("#4cc9c0"),
	STRUCTURE: Color("#f0a850"),
	JUNCTION: Color("#c49bf0"),
	ROAD: Color("#b9bec4"),
	WATER: Color("#58c4f0"),
	BUILDING: Color("#d3b48c"),
	NOTE: Color("#f5dc6a"),
}

var key := ""  # one per label over a refresh: "label:<id>", "structure:<id>", "km:<track>:<row>", …
var category := PLACE
var text := ""
var detail := ""
var position := PackedFloat64Array([0.0, 0.0, 0.0])
var height_m := 8.0
var importance := 2  # 1 to 3: 3 is seen from farthest and wins its place
var bias := 0.0  # added to the importance where labels compete for a place, not where they are seen from
var colour := Color.WHITE
var select_kind: StringName = SelectionState.KIND_NONE
var select_id := ""


## Whether the user made it: it then has the dot in its colour and its second line under the first. What the model names is one line (T-353).
func is_stored() -> bool:
	return select_kind == SelectionState.KIND_LABEL


## The name of one label's category, as the Inspector and the "Add label" card offer it.
static func category_name(which: String) -> String:
	match which:
		PLACE:
			return TranslationServer.translate("Place", "place label")
		STATION:
			return TranslationServer.translate("Station", "place label")
		STOP:
			return TranslationServer.translate("Stop", "place label")
		STRUCTURE:
			return TranslationServer.translate("Structure", "place label")
		ROAD:
			return TranslationServer.translate("Road", "place label")
		WATER:
			return TranslationServer.translate("Water", "place label")
		NOTE:
			return TranslationServer.translate("Note", "place label")
	return which


static func layer_id(which: String) -> String:
	return "labels." + which
