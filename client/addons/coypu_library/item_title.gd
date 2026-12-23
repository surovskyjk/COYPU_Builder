class_name ItemTitle
extends RefCounted
## What the interface calls a library entry (T-289, F428): the entry's title in the interface's language, or its name as a person reads
## it when it has none. The name stays the identity: requests, rules and assemblies use it, and a tooltip shows it. All static.

const ELLIPSIS := "…"


## The language of the titles, "cs" or "en".
static func language() -> String:
	return "cs" if TranslationServer.get_locale().begins_with("cs") else "en"


## The title of a `catalogue.list` entry.
static func of_entry(entry: Dictionary) -> String:
	var titles: Variant = entry.get("title")
	if titles is Dictionary and not String((titles as Dictionary).get(language(), "")).is_empty():
		return String((titles as Dictionary)[language()])
	return of_name(String(entry.get("name", "")))


## A name as a person reads it: "signal_post" is "Signal post".
static func of_name(entry_name: String) -> String:
	var words := entry_name.replace("_", " ").strip_edges()
	return words.left(1).to_upper() + words.substr(1)


## What a placed object is called: the name the user gave it, or its item's title while it still has the item's own name.
static func of_object(object: Dictionary, entry: Dictionary) -> String:
	var own := String(object.get("name", ""))
	if not entry.is_empty() and (own.is_empty() or own == String(entry.get("name", ""))):
		return of_entry(entry)
	return own


## The words the search reads for the title: both languages, whichever is shown.
static func search_words(entry: Dictionary) -> String:
	var titles: Variant = entry.get("title")
	if not titles is Dictionary:
		return of_name(String(entry.get("name", "")))
	return " ".join(PackedStringArray((titles as Dictionary).values()))


## Where an entry comes from, for its tooltip: the bundled pack that ships it, the built-in catalogue or the project.
static func pack_text(entry: Dictionary) -> String:
	var pack := String(entry.get("pack", ""))
	if not pack.is_empty():
		return TranslationServer.translate("Pack: %s") % pack
	if String(entry.get("source", "")) == "builtin":
		return TranslationServer.translate("Pack: built-in catalogue")
	return TranslationServer.translate("Pack: none, the project's own")


## `text` on at most two lines of `width` pixels, broken between words, with an ellipsis where the second line ends early.
static func two_lines(text: String, font: Font, font_size: int, width: float) -> String:
	if _width(text, font, font_size) <= width:
		return text
	var words := text.split(" ", false)
	var first := ""
	var used := 0
	for word in words:
		var longer := word if first.is_empty() else first + " " + word
		if _width(longer, font, font_size) > width:
			break
		first = longer
		used += 1
	if used == 0:
		return _cut(text, font, font_size, width)
	return first + "\n" + _cut(" ".join(words.slice(used)), font, font_size, width)


static func _cut(text: String, font: Font, font_size: int, width: float) -> String:
	if _width(text, font, font_size) <= width:
		return text
	var length := text.length()
	while length > 1 and _width(text.left(length).strip_edges() + ELLIPSIS, font, font_size) > width:
		length -= 1
	return text.left(length).strip_edges() + ELLIPSIS


static func _width(text: String, font: Font, font_size: int) -> float:
	return font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1.0, font_size).x
