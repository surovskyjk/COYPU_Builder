class_name XrActions
extends RefCounted
## What each button does in VR (T-313, contract 2), as one table. The labels beside the controllers ([XrButtonLabels]), the panel's Help
## page, the manual's table of buttons and the tests all read it, so none of them can say something else.
##
## A row is an action of the user:
## - `id`: its key; [method label] gives the short text beside the button, [method sentence] the line of Help and of the manual;
## - `modes`: the modes it works in ([enum XrRig.Mode]);
## - `hand`: whose controller. `pointing` is the hand with the ray, `holding` the one with the panel (they swap for a left-handed user),
##   `both` either of them, and `left` the left controller whatever the user's hand: only that one has a menu button;
## - `control`: the button, one of the CONTROLS, whose input names the action map binds;
## - `tool`: shown only while that tool is on (`measure` or `markup`), and `not_tool` only while none is.

const POINTING := &"pointing"
const HOLDING := &"holding"
const BOTH := &"both"
const LEFT_ONLY := &"left"

const TRIGGER := &"trigger"
const GRIP := &"grip"
const STICK := &"stick"
const LOWER := &"lower"
const UPPER := &"upper"
const MENU := &"menu"
## The controls of a controller, and the input each is read by ([XrInput]).
const CONTROLS := {
	TRIGGER: &"trigger_click", GRIP: &"grip_click", STICK: &"primary", LOWER: &"ax_button", UPPER: &"by_button", MENU: &"menu_button",
}

const _ALL := [XrRig.Mode.NONE, XrRig.Mode.CAB, XrRig.Mode.WALK, XrRig.Mode.TABLE, XrRig.Mode.FRONT]
const TABLE: Array[Dictionary] = [
	{"id": &"press", "modes": _ALL, "hand": POINTING, "control": TRIGGER, "not_tool": true},
	{"id": &"measure_point", "modes": _ALL, "hand": POINTING, "control": TRIGGER, "tool": &"measure"},
	{"id": &"markup_point", "modes": _ALL, "hand": POINTING, "control": TRIGGER, "tool": &"markup"},
	{"id": &"move", "modes": [XrRig.Mode.WALK], "hand": POINTING, "control": STICK},
	{"id": &"turn", "modes": _ALL, "hand": POINTING, "control": STICK},
	{"id": &"play", "modes": [XrRig.Mode.CAB, XrRig.Mode.FRONT], "hand": POINTING, "control": LOWER},
	{"id": &"grab", "modes": [XrRig.Mode.TABLE], "hand": BOTH, "control": GRIP},
	{"id": &"panel", "modes": _ALL, "hand": HOLDING, "control": UPPER},
	{"id": &"recentre", "modes": _ALL, "hand": HOLDING, "control": UPPER},
	{"id": &"panel_menu", "modes": _ALL, "hand": LEFT_ONLY, "control": MENU},
	{"id": &"help", "modes": _ALL, "hand": HOLDING, "control": LOWER},
]


## The rows that hold in `mode` on the controller `side` (`left` or `right`), with `pointing` the hand of the ray and `tool` the tool that
## is on (`measure`, `markup` or empty).
static func rows(mode: XrRig.Mode, side: StringName, pointing: StringName, tool: StringName = &"") -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for row in TABLE:
		if not (row["modes"] as Array).has(mode) or not on_side(row, side, pointing):
			continue
		if row.has("tool") and StringName(row["tool"]) != tool or row.has("not_tool") and tool != &"":
			continue
		out.append(row)
	return out


## Whether the row's button is on the controller `side`.
static func on_side(row: Dictionary, side: StringName, pointing: StringName) -> bool:
	match StringName(row["hand"]):
		POINTING:
			return side == pointing
		HOLDING:
			return side != pointing
		LEFT_ONLY:
			return side == XrInput.LEFT
	return true


## The short text beside the button.
static func label(id: StringName) -> String:
	match id:
		&"press":
			return TranslationServer.translate("Press")
		&"measure_point":
			return TranslationServer.translate("Set a point")
		&"markup_point":
			return TranslationServer.translate("Place a markup")
		&"move":
			return TranslationServer.translate("Forward: move")
		&"turn":
			return TranslationServer.translate("Sideways: turn")
		&"play":
			return TranslationServer.translate("Play or pause")
		&"grab":
			return TranslationServer.translate("Hold: move the model")
		&"panel":
			return TranslationServer.translate("Panel")
		&"panel_menu":
			return TranslationServer.translate("Panel too")
		&"recentre":
			return TranslationServer.translate("Hold: recentre")
		&"help":
			return TranslationServer.translate("Help")
	return ""


## What the action does, in a sentence: Help on the panel and the manual's table.
static func sentence(id: StringName) -> String:
	match id:
		&"press":
			return TranslationServer.translate("Presses the button or the key on the desk that the ray points at.")
		&"measure_point":
			return TranslationServer.translate("Sets a point of the measurement.")
		&"markup_point":
			return TranslationServer.translate("Places a markup where the ray points.")
		&"move":
			return TranslationServer.translate("Forward shows where you will stand; let go to move there.")
		&"turn":
			return TranslationServer.translate("To the side turns you.")
		&"play":
			return TranslationServer.translate("Starts or stops the train.")
		&"grab":
			return TranslationServer.translate("Held, it moves the model. Both together turn and scale it.")
		&"panel":
			return TranslationServer.translate("Opens or closes the panel.")
		&"panel_menu":
			return TranslationServer.translate("Does the same, unless the headset keeps this button for itself.")
		&"recentre":
			return TranslationServer.translate("Held for about a second, it brings you back to a good position.")
		&"help":
			return TranslationServer.translate("Shows or hides these labels.")
	return ""


## The name of a button, as Help and the manual write it. The two face buttons carry letters that differ between the hands.
static func control_name(control: StringName, side: StringName) -> String:
	match control:
		TRIGGER:
			return TranslationServer.translate("Trigger")
		GRIP:
			return TranslationServer.translate("Grip")
		STICK:
			return TranslationServer.translate("Stick")
		LOWER:
			return "X" if side == XrInput.LEFT else "A"
		UPPER:
			return "Y" if side == XrInput.LEFT else "B"
		MENU:
			return TranslationServer.translate("Menu button")
	return ""


static func side_name(side: StringName) -> String:
	return TranslationServer.translate("Left controller") if side == XrInput.LEFT else TranslationServer.translate("Right controller")
