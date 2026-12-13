class_name LimitBands
extends Node
## The checks' row of the bands under the profile (T-190, contract item 4): "Checks", after T-175's bands, one coloured span per issue
## of the design the strip shows, over the issue's station range, in its severity's colour. An accepted issue is drawn faint. The row
## is hidden and kept like the strip's own bands, through the strip's Bands menu.
##
## Only the backend's stations and severities are drawn: the row maps each issue's `s_from` and `s_to` to x with the strip's own
## scale. There is no "Speed" row: the backend sends no speed profile (T-189), and the client never computes one.

const ROW_KEY := &"checks"
const MIN_SPAN_PX := 3.0
const INSET_PX := 3.0
const ACCEPTED_ALPHA := 0.35

var _strip: BandsStrip
var _checks: ChecksSession
var _design_of := Callable()
var _drawn: Array[Dictionary] = []


## Adds the row to `strip` and draws the issues of `checks` for the design `design_of` returns (the design the strip shows).
func setup(strip: BandsStrip, checks: ChecksSession, design_of: Callable) -> void:
	name = "LimitBands"
	_strip = strip
	_checks = checks
	_design_of = design_of
	strip.add_row(ROW_KEY, tr("Checks"), tr("Checks"), 1.0, _draw_row)
	checks.changed.connect(strip.queue_redraw)


func strip() -> BandsStrip:
	return _strip


## The spans the last draw placed, each `{id, severity, s_from, s_to, rect}`: what the tests compare with the result.
func drawn_spans() -> Array[Dictionary]:
	return _drawn


## The issues the row shows for `design_id`: those on its stations with a station range.
static func issues_for(issues: Array[Dictionary], design_id: String) -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	for item: Dictionary in issues:
		if ChecksSession.issue_design(item) == design_id and item.get("s_from") != null and item.get("s_to") != null:
			found.append(item)
	return found


func _draw_row(strip_node: BandsStrip, band: Rect2) -> void:
	_drawn.clear()
	var design_id := String(_design_of.call()) if _design_of.is_valid() else ""
	if design_id.is_empty() or _checks == null:
		return
	var window := strip_node.window()
	var left := strip_node.x_of(window.x)
	var right := strip_node.x_of(window.y)
	var shown := issues_for(_checks.issues(), design_id)
	shown.reverse()
	for item: Dictionary in shown:
		var s_from := float(item["s_from"])
		var s_to := float(item["s_to"])
		if s_to < window.x or s_from > window.y:
			continue
		var x0 := clampf(strip_node.x_of(s_from), left, right)
		var x1 := clampf(strip_node.x_of(s_to), left, right)
		if x1 - x0 < MIN_SPAN_PX:
			var mid := (x0 + x1) * 0.5
			x0 = mid - MIN_SPAN_PX * 0.5
			x1 = mid + MIN_SPAN_PX * 0.5
		var rect := Rect2(x0, band.position.y + INSET_PX, x1 - x0, maxf(band.size.y - 2.0 * INSET_PX, 1.0))
		var severity := String(item.get("severity", ChecksSession.ERROR))
		var colour := ChecksSession.severity_colour(severity)
		if bool(item.get("accepted", false)):
			colour.a = ACCEPTED_ALPHA
		strip_node.draw_rect(rect, colour)
		_drawn.append({"id": String(item.get("id", "")), "severity": severity, "s_from": s_from, "s_to": s_to, "rect": rect})
