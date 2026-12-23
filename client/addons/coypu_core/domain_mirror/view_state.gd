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

## The look (T-234, ADR 0025 §3): how the 3D view is rendered, apart from its mode and the UI preset. `vr` is filled in by T-237.
const ENGINEERING := &"engineering"
const PRESENTATION := &"presentation"
const VR := &"vr"
const LOOKS: Array[StringName] = [ENGINEERING, PRESENTATION, VR]

var _mode: StringName = REALISTIC
var _quantity: StringName = CURVATURE
var _scale: StringName = RAMP
var _look: StringName = ENGINEERING
var _show_overlays := false
var _ground_grid := true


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


## The look (T-234). Unknown looks are ignored. Emits [signal changed] only on a real change.
func look() -> StringName:
	return _look


func set_look(look: StringName) -> void:
	if not LOOKS.has(look) or look == _look:
		return
	_look = look
	changed.emit()


## Whether the editing overlays (handles, ghosts, issue markers, labels) are drawn (T-234). The presentation look hides them
## unless "Show editing overlays" is on; every other look draws them.
func overlays_shown() -> bool:
	return _look != PRESENTATION or _show_overlays


## The "Show editing overlays" choice (T-234): it matters in the presentation look only.
func show_overlays() -> bool:
	return _show_overlays


func set_show_overlays(on: bool) -> void:
	if on == _show_overlays:
		return
	_show_overlays = on
	changed.emit()


## The "Show ground grid" choice (T-306): the level grid the engineering look draws where no terrain is.
func ground_grid() -> bool:
	return _ground_grid


func set_ground_grid(on: bool) -> void:
	if on == _ground_grid:
		return
	_ground_grid = on
	changed.emit()
