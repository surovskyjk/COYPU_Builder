class_name LabelTool
extends RefCounted
## Moving and hiding the placed labels of a sheet (T-221 B, contract 12). A label is a composed text with a `key` and an `anchor`: the
## anchor the composer placed it for (ADR 0023 §6). Dragging one sends `viewport.set {label_overrides: {key: {offset_mm: drop −
## anchor}}}`, where the drop is the text's baseline start (its `origin`) moved by the drag, so the offset is measured from the anchor
## the backend keeps, never from the place the label was drawn at. The text's rotation is kept with it. Hide sets `hidden`, Reset
## removes the override, and Show (from the viewport options) clears `hidden`.
##
## Every function here is pure: the [ViewportTool] reads the viewport's overrides with `sheet.get` and sends the result. A label's
## viewport is not on the wire (a text's `viewport` is null): it is the viewport its key names (`object:<viewport>:…`), else the topmost
## frame that holds its anchor.

const DIMENSION_PREFIX := "dim:"
## Without the font, a text's width is taken as this many ems a character (only for picking it under the pointer).
const FALLBACK_EM_PER_CHAR := 0.6
## The text's box from its baseline, in ems: below it the descender, above it the cap height and its allowance.
const BOX_BELOW_EM := 0.3
const BOX_ABOVE_EM := 0.85


## The labels of `composition` (a [method SheetsSession.held_of] dictionary), in the wire's order: `key`, `text`, `origin` and `anchor`
## (paper mm, y up), `rotation` (rad, counter-clockwise on paper), `em_mm`, `face` and `viewport` (from [method viewport_of_label]).
## A dimension's text (`dim:` keys) is the dimension's, not a label.
static func labels_of(composition: Dictionary) -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	var result: Dictionary = composition.get("result", {})
	var frames := ViewportTool.frames_of(composition)
	for raw: Variant in result.get("texts", []):
		var text := raw as Dictionary
		var key: Variant = text.get("key")
		var anchor: Variant = text.get("anchor")
		if key == null or anchor == null or String(key).begins_with(DIMENSION_PREFIX):
			continue
		var origin: Array = text.get("origin", [0.0, 0.0])
		var at: Array = anchor
		var label := {
			"key": String(key),
			"text": String(text.get("text", "")),
			"origin": Vector2(float(origin[0]), float(origin[1])),
			"anchor": Vector2(float(at[0]), float(at[1])),
			"rotation": float(text.get("rotation", 0.0)),
			"em_mm": float(text.get("em_mm", 0.0)),
			"face": String(text.get("face", "regular")),
		}
		label["viewport"] = viewport_of_label(String(key), label["anchor"], frames)
		found.append(label)
	return found


## The viewport a label belongs to: the second part of its key when that names one of `frames` ([method ViewportTool.frames_of]), else
## the topmost frame that holds `anchor`, else "".
static func viewport_of_label(key: String, anchor: Vector2, frames: Array[Dictionary]) -> String:
	var parts := key.split(":")
	if parts.size() >= 2:
		for frame: Dictionary in frames:
			if String(frame["id"]) == parts[1]:
				return parts[1]
	return ViewportTool.frame_at(frames, anchor)


## The width of `label`'s text in paper mm: `font`'s advances at its em size, as the canvas draws it, or an estimate without a font.
static func width_mm(label: Dictionary, font: Font) -> float:
	var em := float(label["em_mm"])
	if font != null:
		return SheetsSession.text_width_mm(font, String(label["text"]), em)
	return String(label["text"]).length() * em * FALLBACK_EM_PER_CHAR


## The four corners of `label`'s box on paper (mm, y up), its origin moved by `delta`: counter-clockwise from the baseline start's
## lower corner.
static func box_of(label: Dictionary, width: float, delta := Vector2.ZERO) -> PackedVector2Array:
	var em := float(label["em_mm"])
	var origin: Vector2 = label["origin"] + delta
	var along := Vector2(cos(float(label["rotation"])), sin(float(label["rotation"])))
	var up := Vector2(-along.y, along.x)
	var below := -BOX_BELOW_EM * em
	var above := BOX_ABOVE_EM * em
	return PackedVector2Array([
		origin + up * below, origin + along * width + up * below, origin + along * width + up * above, origin + up * above,
	])


## The index in `labels` of the topmost label whose box holds `point` (paper mm), or -1. `widths` holds each label's width.
static func label_at(labels: Array[Dictionary], widths: PackedFloat64Array, point: Vector2) -> int:
	for index in range(labels.size() - 1, -1, -1):
		var width := widths[index] if index < widths.size() else 0.0
		if Geometry2D.is_point_in_polygon(point, box_of(labels[index], width)):
			return index
	return -1


## The offset a label dropped `delta` (paper mm) away from where it is drawn is sent with: its origin moved by the drag, less its
## anchor (contract 12). Never the drag alone.
static func drop_offset(label: Dictionary, delta: Vector2) -> Vector2:
	return (label["origin"] as Vector2) + delta - (label["anchor"] as Vector2)


## The overrides `overrides` (a `sheet.get` viewport's `label_overrides`) with `label` dropped `delta` away: its offset from the anchor
## and its rotation, shown.
static func dropped(overrides: Dictionary, label: Dictionary, delta: Vector2) -> Dictionary:
	var out := overrides.duplicate(true)
	var offset := drop_offset(label, delta)
	out[String(label["key"])] = {"offset_mm": [offset.x, offset.y], "rotation_rad": float(label["rotation"]), "hidden": false}
	return out


## `overrides` with `key` hidden; an offset it had is kept for when it is shown again.
static func hidden(overrides: Dictionary, key: String) -> Dictionary:
	var out := overrides.duplicate(true)
	var entry: Dictionary = (out.get(key, {}) as Dictionary).duplicate(true)
	entry["hidden"] = true
	if not entry.has("offset_mm"):
		entry["offset_mm"] = null
	if not entry.has("rotation_rad"):
		entry["rotation_rad"] = null
	out[key] = entry
	return out


## `overrides` without `key`: the label is placed by the composer again.
static func reset(overrides: Dictionary, key: String) -> Dictionary:
	var out := overrides.duplicate(true)
	out.erase(key)
	return out


## `overrides` with `key` shown again: its offset kept when it has one, else the override removed.
static func shown(overrides: Dictionary, key: String) -> Dictionary:
	var out := overrides.duplicate(true)
	var entry: Dictionary = (out.get(key, {}) as Dictionary).duplicate(true)
	if entry.get("offset_mm") == null and entry.get("rotation_rad") == null:
		out.erase(key)
		return out
	entry["hidden"] = false
	out[key] = entry
	return out


## The keys `viewport` (a `sheet.get` viewport) hides, sorted.
static func hidden_keys(viewport: Dictionary) -> PackedStringArray:
	var keys := PackedStringArray()
	var overrides: Dictionary = viewport.get("label_overrides", {})
	for key: Variant in overrides:
		var entry: Variant = overrides[key]
		if entry is Dictionary and bool((entry as Dictionary).get("hidden", false)):
			keys.append(String(key))
	keys.sort()
	return keys


## The `viewport.set` params that store `overrides` on `viewport_id` of `sheet_id`.
static func params(sheet_id: String, viewport_id: String, overrides: Dictionary) -> Dictionary:
	return {"sheet_id": sheet_id, "viewport_id": viewport_id, "label_overrides": overrides}
