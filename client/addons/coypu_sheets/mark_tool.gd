class_name MarkTool
extends RefCounted
## The marks a drafter sets on the sheet itself (T-284, contract 4): revision clouds, detail callouts and notes, in paper millimetres
## (y up). They are rows of the sheet (`sheet.get`'s `marks`), and every change is one `sheet.set {marks}`, so one step of the history.
## The composer draws them (`coypu_drafting.annotate.marks`) in items keyed `mark:<id>:<part>`, by which [ViewportTool] selects one.
##
## This class is the geometry and the parameters only, all static and pure: what a drag makes, and the list with one mark added, moved,
## replaced or removed. A drag on a mark's text moves the text alone and its leader follows; a drag on anything else moves the mark.

const KINDS: Array[String] = ["cloud", "callout_rect", "callout_circle", "note"]
const PREFIX := "mark:"
const TEXT_PARTS: Array[String] = ["text", "revision", "triangle"]
const LEAST_RECT_MM := 4.0
const MAX_TEXT_CHARS := 500
## Where a new mark's text stands: from the rectangle's top right corner, or from the point a note is clicked at without a drag.
const CLOUD_TEXT_MM := Vector2(9.0, 5.0)
const CALLOUT_TEXT_MM := Vector2(14.0, 8.0)
const NOTE_TEXT_MM := Vector2(12.0, 10.0)


## The entry's name in the menu.
static func kind_label(kind: String) -> String:
	match kind:
		"cloud":
			return TranslationServer.translate("Revision cloud")
		"callout_rect":
			return TranslationServer.translate("Detail callout, rectangle")
		"callout_circle":
			return TranslationServer.translate("Detail callout, circle")
		"note":
			return TranslationServer.translate("Note with a leader")
	return kind


## What the next drag draws, for the hint.
static func hint(kind: String) -> String:
	if kind == "note":
		return TranslationServer.translate("Press at the point the note is about and drag to where its text stands. Esc cancels.")
	if kind == "cloud":
		return TranslationServer.translate("Drag a rectangle around what the revision changed. Esc cancels.")
	return TranslationServer.translate("Drag a rectangle around the detail. Esc cancels.")


## The mark a drag of `kind` from `from` to `to` (paper mm) makes, without an id; empty for a rectangle too small to be meant.
static func drawn(kind: String, from: Vector2, to: Vector2) -> Dictionary:
	if kind == "note":
		var at := to if from.distance_to(to) >= LEAST_RECT_MM else from + NOTE_TEXT_MM
		return {"kind": "note", "point": [from.x, from.y], "at": [at.x, at.y], "text": ""}
	var rect := Rect2(from, Vector2.ZERO).expand(to)
	if rect.size.x < LEAST_RECT_MM or rect.size.y < LEAST_RECT_MM:
		return {}
	var offset := CLOUD_TEXT_MM if kind == "cloud" else CALLOUT_TEXT_MM
	var mark := {"kind": "cloud" if kind == "cloud" else "callout", "rect": [rect.position.x, rect.position.y, rect.size.x, rect.size.y],
		"at": [rect.end.x + offset.x, rect.end.y + offset.y], "text": ""}
	if kind != "cloud":
		mark["shape"] = "circle" if kind == "callout_circle" else "rect"
	return mark


## The id and the part a composed item's key names (`mark:<id>:<part>`), or an empty dictionary.
static func of_key(key: Variant) -> Dictionary:
	if key == null or not String(key).begins_with(PREFIX):
		return {}
	var parts := String(key).substr(PREFIX.length()).split(":")
	if parts.size() != 2 or parts[0].is_empty() or parts[1].is_empty():
		return {}
	return {"id": parts[0], "part": parts[1]}


## A mark id `marks` does not use: `m<n>`, n one more than the largest used.
static func next_id(marks: Array) -> String:
	var largest := 0
	for mark: Variant in marks:
		var id := String((mark as Dictionary).get("id", "")) if mark is Dictionary else ""
		if id.begins_with("m") and id.substr(1).is_valid_int():
			largest = maxi(largest, id.substr(1).to_int())
	return "m%d" % (largest + 1)


## The mark `id` of `marks`, or an empty dictionary.
static func find(marks: Array, id: String) -> Dictionary:
	for mark: Variant in marks:
		if mark is Dictionary and String((mark as Dictionary).get("id", "")) == id:
			return mark
	return {}


## `marks` with `mark` in place of the one of its id, or at the end, with a new id when it has none.
static func with_mark(marks: Array, mark: Dictionary) -> Array:
	var all := marks.duplicate(true)
	var put := mark.duplicate(true)
	if String(put.get("id", "")).is_empty():
		put["id"] = next_id(marks)
	for index in all.size():
		if String((all[index] as Dictionary).get("id", "")) == String(put["id"]):
			all[index] = put
			return all
	all.append(put)
	return all


static func without_mark(marks: Array, id: String) -> Array:
	return marks.filter(func(mark: Variant) -> bool: return mark is Dictionary and String((mark as Dictionary).get("id", "")) != id).duplicate(true)


## `mark` moved by `delta` (paper mm): its text alone when it was dragged by its text, else all of it.
static func moved(mark: Dictionary, part: String, delta: Vector2) -> Dictionary:
	var out := mark.duplicate(true)
	out["at"] = _shifted(out.get("at", [0.0, 0.0]), delta)
	if part not in TEXT_PARTS:
		if out.get("rect") != null:
			out["rect"] = _shifted(out["rect"], delta)
		if out.get("point") != null:
			out["point"] = _shifted(out["point"], delta)
	return out


static func _shifted(values: Array, delta: Vector2) -> Array:
	var out := values.duplicate()
	out[0] = float(out[0]) + delta.x
	out[1] = float(out[1]) + delta.y
	return out
