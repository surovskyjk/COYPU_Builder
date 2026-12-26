class_name MeasureText
extends RefCounted
## The sentences of the measure tool (T-202): the ghost's running value, a finished measurement's lines in the results panel, and its
## text for the clipboard. Every value is the backend's (`measure.points`), shown with [Fmt]: lengths with millimetres, stations in km
## to the millimetre, areas in m², grades in per mille, cant in mm. A backend key is shown by its translation, never matched by its
## English.

const DISTANCE := &"distance"
const PATH := &"path"
const AREA := &"area"
const OFFSET := &"offset"
const MODES: Array[StringName] = [DISTANCE, PATH, AREA, OFFSET]


static func mode_name(mode: StringName) -> String:
	match mode:
		DISTANCE:
			return TranslationServer.translate("Distance")
		PATH:
			return TranslationServer.translate("Path")
		AREA:
			return TranslationServer.translate("Area")
		OFFSET:
			return TranslationServer.translate("Offset")
	return ""


## A length in metres with millimetres: "12.345 m". Less than half a millimetre either side of zero is "0.000 m", never "-0.000 m".
static func length(metres: float) -> String:
	return Fmt.length_m(0.0 if absf(metres) < 0.0005 else metres, 3)


## A station in km to the millimetre: "km 1.234567".
static func station(metres: float) -> String:
	return "km " + Fmt.number(metres / 1000.0, 6)


static func area(square_metres: float) -> String:
	return Fmt.number(square_metres, 3) + " m²"


## A grade in per mille, or a dash for a vertical segment.
static func grade(value: Variant) -> String:
	if value == null:
		return "–"
	return Fmt.number(float(value) * 1000.0, 2) + " ‰"


## What the point under the pointer snapped to, in a word or two: the running value's title says it after the mode.
static func snap_kind(kind: String) -> String:
	match kind:
		"attach":
			return TranslationServer.translate("attach point")
		"structure_end":
			return TranslationServer.translate("structure end")
		"axis":
			return TranslationServer.translate("track axis")
		"track":
			return TranslationServer.translate("track")
		"free":
			return TranslationServer.translate("pointer")
	return TranslationServer.translate("as typed")


## The running value's title: the mode and what the point under the pointer snapped to, "Distance · structure end".
static func running_title(mode: StringName, reply: Dictionary) -> String:
	var points: Array = reply.get("points", [])
	if points.is_empty():
		return mode_name(mode)
	return "%s · %s" % [mode_name(mode), snap_kind(String((points[points.size() - 1] as Dictionary).get("snap_kind", "")))]


## The sentence of a backend key the reply carries, in the user's language; the reply's English for a key the client does not know.
static func key_sentence(key: String, english: String) -> String:
	match key:
		"measure.no_track":
			return TranslationServer.translate("No track within 20 m gives that height: the pointer's height is kept.")
		"measure.ground_not_available":
			return TranslationServer.translate("No terrain covers the point: the pointer's height is kept.")
		"measure.formation_not_available":
			return TranslationServer.translate("The track has no formation there: the pointer's height is kept.")
	return english


## One point's place on its design: "km 1.234567, offset 3.000 m, 0.000 m above the top of rail", with the cant where there is one.
## An empty string when the point is not near a design.
static func point_on_design(point: Dictionary) -> String:
	if point.get("s") == null:
		return ""
	var text := TranslationServer.translate("%s, offset %s, %s above the top of rail") % [
		station(float(point["s"])), length(float(point["y"])), length(float(point["z"]))]
	var cant := float(point.get("cant_mm", 0.0)) if point.get("cant_mm") != null else 0.0
	if absf(cant) > 0.0:
		text += TranslationServer.translate(", cant %s mm") % Fmt.number(cant, 0)
	if bool(point.get("outside", false)):
		text += TranslationServer.translate(" (past the design's end)")
	return text


## The running value of the ghost: the reply for the points so far and the one under the pointer.
static func running_lines(mode: StringName, reply: Dictionary) -> PackedStringArray:
	var lines := PackedStringArray()
	var points: Array = reply.get("points", [])
	if points.is_empty():
		return lines
	var last: Dictionary = points[points.size() - 1]
	var segments: Array = reply.get("segments", [])
	match mode:
		DISTANCE:
			if not segments.is_empty():
				var segment: Dictionary = segments[0]
				lines.append(TranslationServer.translate("Length %s") % length(float(reply.get("length", 0.0))))
				lines.append(TranslationServer.translate("Horizontal %s, rise %s, grade %s") % [
					length(float(segment.get("horizontal", 0.0))), length(float(segment.get("vertical", 0.0))), grade(segment.get("grade"))])
		PATH:
			if not segments.is_empty():
				var side: Dictionary = segments[segments.size() - 1]
				lines.append(TranslationServer.translate("Length %s") % length(float(reply.get("length", 0.0))))
				lines.append(TranslationServer.translate("Last side %s, %s") % [length(float(side.get("length", 0.0))), grade(side.get("grade"))])
		AREA:
			if reply.get("area") != null:
				lines.append(TranslationServer.translate("Area %s") % area(float(reply["area"])))
			lines.append(TranslationServer.translate("Perimeter %s") % length(float(reply.get("length", 0.0))))
	var on_ground := GroundLength.line(reply) if mode == DISTANCE or mode == PATH else ""
	if not on_ground.is_empty():
		lines.append(on_ground)
	var on_design := point_on_design(last)
	if not on_design.is_empty():
		lines.append(on_design)
	elif mode == OFFSET:
		lines.append(TranslationServer.translate("No design within reach"))
	var key := String(last.get("key", ""))
	if not key.is_empty():
		lines.append(key_sentence(key, Messages.of_error(last)))
	return lines


## A finished measurement's title: its mode and its main value.
static func title(mode: StringName, reply: Dictionary) -> String:
	match mode:
		DISTANCE:
			return TranslationServer.translate("Distance %s") % length(float(reply.get("length", 0.0)))
		PATH:
			return TranslationServer.translate("Path %s") % length(float(reply.get("length", 0.0)))
		AREA:
			if reply.get("area") != null:
				return TranslationServer.translate("Area %s") % area(float(reply["area"]))
			return TranslationServer.translate("Area")
		OFFSET:
			var points: Array = reply.get("points", [])
			if not points.is_empty() and (points[0] as Dictionary).get("y") != null:
				return TranslationServer.translate("Offset %s") % length(float(points[0]["y"]))
			return TranslationServer.translate("Offset")
	return ""


## A finished measurement's lines, under its title.
static func result_lines(mode: StringName, reply: Dictionary, design_names: Dictionary = {}) -> PackedStringArray:
	var lines := PackedStringArray()
	var points: Array = reply.get("points", [])
	var segments: Array = reply.get("segments", [])
	match mode:
		DISTANCE:
			if not segments.is_empty():
				var segment: Dictionary = segments[0]
				lines.append(TranslationServer.translate("Horizontal %s, rise %s, grade %s") % [
					length(float(segment.get("horizontal", 0.0))), length(float(segment.get("vertical", 0.0))), grade(segment.get("grade"))])
		PATH:
			lines.append(TranslationServer.translate_plural("%d point", "%d points", points.size()) % points.size())
			lines.append(TranslationServer.translate("Horizontal %s") % length(float(reply.get("horizontal_length", 0.0))))
		AREA:
			lines.append(TranslationServer.translate_plural("%d corner", "%d corners", points.size()) % points.size())
			lines.append(TranslationServer.translate("Perimeter %s") % length(float(reply.get("length", 0.0))))
	if mode == DISTANCE or mode == PATH:
		var on_ground := GroundLength.line(reply)
		if not on_ground.is_empty():
			lines.append(on_ground)
	for index in points.size():
		var point: Dictionary = points[index]
		var on_design := point_on_design(point)
		if on_design.is_empty():
			if mode == OFFSET:
				lines.append(TranslationServer.translate("No design within reach"))
			continue
		var design := String(point.get("design_id", ""))
		var named := String(design_names.get(design, design))
		if mode == OFFSET:
			lines.append(TranslationServer.translate("%s: %s") % [named, on_design])
		elif mode == DISTANCE or points.size() <= 4:
			lines.append(TranslationServer.translate("Point %d on %s: %s") % [index + 1, named, on_design])
	return lines


## The text a result copies: its title and its lines, one to a line.
static func copy_text(mode: StringName, reply: Dictionary, design_names: Dictionary = {}) -> String:
	var lines := PackedStringArray([title(mode, reply)])
	lines.append_array(result_lines(mode, reply, design_names))
	return "\n".join(lines)
