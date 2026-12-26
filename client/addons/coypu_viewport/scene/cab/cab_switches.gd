class_name CabSwitches
extends RefCounted
## What the driver's keys are set to (T-327). The user sets them, by the mouse or with a controller in VR; they stay as they are when another run
## or another train is bound, and are not kept after the app closes. They change what is drawn and nothing of the run.

signal changed(id: StringName)

const HEADLIGHTS := &"headlights"
const CAB_LIGHT := &"cab_light"
const WIPERS := &"wipers"
const SUN_BLIND := &"sun_blind"
const BRIGHTNESS := &"brightness"
const IDS: Array[StringName] = [HEADLIGHTS, CAB_LIGHT, WIPERS, SUN_BLIND, BRIGHTNESS]
## How many positions each key goes through.
const POSITIONS := {HEADLIGHTS: 3, CAB_LIGHT: 2, WIPERS: 3, SUN_BLIND: 3, BRIGHTNESS: 4}
## The headlights' positions.
enum Lights { OFF, DIMMED, FULL }

const _BRIGHTNESS: Array[float] = [0.35, 0.55, 0.8, 1.0]
const _BLIND: Array[float] = [0.0, 0.24, 0.46]
## Wiper strokes there and back in a second.
const _STROKES: Array[float] = [0.0, 0.45, 0.95]

var _at := {HEADLIGHTS: Lights.DIMMED, CAB_LIGHT: 0, WIPERS: 0, SUN_BLIND: 0, BRIGHTNESS: 2}


func position(id: StringName) -> int:
	return _at.get(id, 0)


## The key goes on to its next position, and after the last to the first.
func press(id: StringName) -> void:
	if POSITIONS.has(id):
		set_position(id, (position(id) + 1) % int(POSITIONS[id]))


func set_position(id: StringName, value: int) -> void:
	if not POSITIONS.has(id) or value == position(id) or value < 0 or value >= int(POSITIONS[id]):
		return
	_at[id] = value
	changed.emit(id)


func brightness() -> float:
	return _BRIGHTNESS[position(BRIGHTNESS)]


## The part of the windscreen's height the blind covers.
func blind_down() -> float:
	return _BLIND[position(SUN_BLIND)]


func wiper_strokes() -> float:
	return _STROKES[position(WIPERS)]


## The short word on the key.
static func label(id: StringName) -> String:
	match id:
		HEADLIGHTS:
			return TranslationServer.translate("Headlights", &"cab")
		CAB_LIGHT:
			return TranslationServer.translate("Cab light", &"cab")
		WIPERS:
			return TranslationServer.translate("Wipers", &"cab")
		SUN_BLIND:
			return TranslationServer.translate("Sun blind", &"cab")
		BRIGHTNESS:
			return TranslationServer.translate("Display", &"cab")
	return ""


## What the key is set to, in a word or two.
func state_text(id: StringName) -> String:
	var at := position(id)
	match id:
		HEADLIGHTS:
			return [TranslationServer.translate("off", &"cab"), TranslationServer.translate("dimmed", &"cab"), TranslationServer.translate("full", &"cab")][at]
		CAB_LIGHT:
			return [TranslationServer.translate("off", &"cab"), TranslationServer.translate("on", &"cab")][at]
		WIPERS:
			return [TranslationServer.translate("off", &"cab"), TranslationServer.translate("slow", &"cab"), TranslationServer.translate("fast", &"cab")][at]
		SUN_BLIND:
			return [TranslationServer.translate("up", &"cab"), TranslationServer.translate("a little down", &"cab"), TranslationServer.translate("half down", &"cab")][at]
		BRIGHTNESS:
			return Fmt.count(at + 1) + "/" + Fmt.count(POSITIONS[BRIGHTNESS])
	return ""
