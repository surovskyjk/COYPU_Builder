class_name PointCloudStyle
extends RefCounted
## How the points of a scan are drawn (T-314): what their colour shows, how large they are, and how many are drawn at once. The 3D view
## ([PointCloudField]), the cross-section ([PointCloudSection]) and the controls in the Layers panel ([PointCloudControls]) share one.
##
## The classes are layers of `Session.layers()`, `pointcloud.<code>`, each with its eye under the Point clouds group.

signal changed()

const OWN := &"own"
const HEIGHT := &"height"
const INTENSITY := &"intensity"
const CLASS := &"class"
## The colour modes, in the order of the shader's `colour_mode`.
const MODES: Array[StringName] = [OWN, HEIGHT, INTENSITY, CLASS]

const LAYER_ID := "pointcloud"
const CLASS_PREFIX := "pointcloud."

## The points drawn at once: the choices, the default, and the most in VR, where each point is drawn twice, 90 times a second.
const BUDGETS: Array[int] = [500_000, 1_000_000, 3_000_000, 6_000_000, 12_000_000]
const BUDGET_DEFAULT := 3_000_000
const BUDGET_VR := 1_000_000

const SIZE_MIN := 0.5
const SIZE_MAX := 3.0

## The colours of the classes, by code; a code not here is [constant OTHER_CLASS_COLOUR].
const CLASS_COLOURS := {
	0: Color(0.62, 0.62, 0.62),
	1: Color(0.74, 0.74, 0.74),
	2: Color(0.62, 0.45, 0.28),
	3: Color(0.62, 0.78, 0.38),
	4: Color(0.36, 0.65, 0.28),
	5: Color(0.16, 0.48, 0.20),
	6: Color(0.86, 0.36, 0.28),
	7: Color(0.95, 0.20, 0.85),
	9: Color(0.20, 0.50, 0.88),
	10: Color(0.98, 0.80, 0.15),
	11: Color(0.42, 0.42, 0.46),
	13: Color(0.55, 0.80, 0.95),
	14: Color(0.15, 0.85, 0.90),
	15: Color(0.55, 0.30, 0.80),
	16: Color(0.40, 0.70, 0.75),
	17: Color(0.95, 0.60, 0.40),
	18: Color(0.95, 0.20, 0.85),
}
const OTHER_CLASS_COLOUR := Color(0.80, 0.70, 0.85)

var _mode: StringName = OWN
var _size := 1.0
var _budget := BUDGET_DEFAULT


func mode() -> StringName:
	return _mode


func set_mode(mode: StringName) -> void:
	if not MODES.has(mode) or mode == _mode:
		return
	_mode = mode
	changed.emit()


## The points' size as a factor on the distance between them: 1 closes the gaps of an evenly scanned surface.
func size() -> float:
	return _size


func set_size(size: float) -> void:
	var clamped := clampf(size, SIZE_MIN, SIZE_MAX)
	if is_equal_approx(clamped, _size):
		return
	_size = clamped
	changed.emit()


func budget() -> int:
	return _budget


func set_budget(points: int) -> void:
	var kept := clampi(points, 1, BUDGETS[BUDGETS.size() - 1])
	if kept == _budget:
		return
	_budget = kept
	changed.emit()


## The points a view in `look` draws at most: the budget, and in VR no more than [constant BUDGET_VR].
func budget_for(look: StringName) -> int:
	return mini(_budget, BUDGET_VR) if look == ViewState.VR else _budget


static func mode_name(mode: StringName) -> String:
	match mode:
		HEIGHT:
			return TranslationServer.translate("Height", "point colour")
		INTENSITY:
			return TranslationServer.translate("Intensity", "point colour")
		CLASS:
			return TranslationServer.translate("Class", "point colour")
	return TranslationServer.translate("Own colour", "point colour")


## The name of a classification code, as the import dialog shows it.
static func class_title(code: int) -> String:
	return ImportDialog.class_label(code)


static func class_colour(code: int) -> Color:
	return CLASS_COLOURS.get(code, OTHER_CLASS_COLOUR)


static func class_layer(code: int) -> String:
	return CLASS_PREFIX + str(code)


## The codes whose layer is switched off, in order.
static func hidden_classes() -> PackedInt32Array:
	var hidden := PackedInt32Array()
	for layer: Dictionary in Session.layers().layers():
		var id := String(layer.get("layer_id", ""))
		if id.begins_with(CLASS_PREFIX) and not bool(layer.get("visible", true)):
			hidden.append(int(id.trim_prefix(CLASS_PREFIX)))
	hidden.sort()
	return hidden


## The hidden classes as the shader reads them: 256 bits in eight whole numbers.
static func class_mask(hidden: PackedInt32Array) -> PackedInt32Array:
	var mask := PackedInt32Array()
	mask.resize(8)
	mask.fill(0)
	for code in hidden:
		if code >= 0 and code < 256:
			mask[code >> 5] |= 1 << (code & 31)
	return mask
