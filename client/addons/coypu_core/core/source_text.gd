class_name SourceText
extends RefCounted
## The text of a value's source (T-266, ADR 0030), as the section regions panel, the object inspector and the Issues panel show it. A
## source is `{ref, typical, note}`: the reference (a document, its edition and the article, table, figure or annex), whether no cited
## source gives the value, and a note.

const TAG_FONT_PX := 11
const TAG_COLOUR := Color(0.55, 0.56, 0.6)


## The tooltip of a value with the source `source`: the reference, or that no cited source gives it, then the note; with `overridden`,
## that the value shown replaces the one the source gives. Empty without a source.
static func tooltip(source: Dictionary, overridden := false) -> String:
	if source.is_empty():
		return ""
	var lines := PackedStringArray()
	var reference := String(source.get("ref", ""))
	if bool(source.get("typical", false)):
		lines.append(TranslationServer.translate("Typical value: no cited source gives it"))
		if not reference.is_empty():
			lines.append(TranslationServer.translate("Source: %s") % reference)
	else:
		lines.append(TranslationServer.translate("Source: %s") % reference)
	var note := String(source.get("note", ""))
	if not note.is_empty():
		lines.append(note)
	if overridden:
		lines.append(TranslationServer.translate("Overridden: this value replaces the one the source gives"))
	return "\n".join(lines)


## A small grey tag named `node_name` reading `text`, with the tooltip `tip`.
static func tag(node_name: String, text: String, tip: String) -> Label:
	var label := Label.new()
	label.name = node_name
	label.text = text
	label.tooltip_text = tip
	label.mouse_filter = Control.MOUSE_FILTER_PASS
	label.add_theme_font_size_override(&"font_size", TAG_FONT_PX)
	label.add_theme_color_override(&"font_color", TAG_COLOUR)
	return label
