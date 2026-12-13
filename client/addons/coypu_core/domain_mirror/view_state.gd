class_name ViewState
extends RefCounted
## How the 3D view draws the scene (T-144). Pure state: no scene tree, no backend. [Session] holds the one instance and forwards
## [signal changed] to [signal EventBus.view_changed]; the ribbon, Settings, the scene and later the MCP screenshot tool and an XR
## panel all go through it. [UserSettings] keeps the three values across starts, in its `view` section.
##
## The modes that no part has built yet are not offered by the ribbon, but [method set_mode] accepts them, and the scene then draws
## them as Realistic (Part B adds X-ray, Part C Diagnostics).

signal changed()

const REALISTIC := &"realistic"
const WIREFRAME := &"wireframe"
const XRAY := &"xray"
const DIAGNOSTICS := &"diagnostics"
## The checks' view (T-190): the scene dimmed under the issues' marks, which the checks' overlay draws.
const CHECKS := &"checks"
const MODES: Array[StringName] = [REALISTIC, WIREFRAME, XRAY, DIAGNOSTICS, CHECKS]

const CURVATURE := &"curvature"
const CANT := &"cant"
const GRADIENT := &"gradient"
const QUANTITIES: Array[StringName] = [CURVATURE, CANT, GRADIENT]

const RAMP := &"ramp"
const LIMITS := &"limits"
const SCALES: Array[StringName] = [RAMP, LIMITS]

var _mode: StringName = REALISTIC
var _quantity: StringName = CURVATURE
var _scale: StringName = RAMP


func mode() -> StringName:
	return _mode


## An unknown mode is ignored. Emits [signal changed] only on a real change.
func set_mode(mode: StringName) -> void:
	if not MODES.has(mode) or mode == _mode:
		return
	_mode = mode
	changed.emit()


## What Diagnostics shows (Part C). Defaults to curvature.
func quantity() -> StringName:
	return _quantity


func set_quantity(quantity: StringName) -> void:
	if not QUANTITIES.has(quantity) or quantity == _quantity:
		return
	_quantity = quantity
	changed.emit()


## How Diagnostics colours the quantity: a continuous ramp over the line's own range, or limit bands (Part C).
func scale() -> StringName:
	return _scale


func set_scale(scale: StringName) -> void:
	if not SCALES.has(scale) or scale == _scale:
		return
	_scale = scale
	changed.emit()
