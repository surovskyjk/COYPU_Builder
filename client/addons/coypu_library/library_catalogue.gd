class_name LibraryCatalogue
extends RefCounted
## The library's entries and filters (T-193, contract: the library panel). The entries are `catalogue.list`'s, as the backend
## sends them: name, kind, modes, licence, attribution, anchoring, parameters, and the mesh keys and transforms a thumbnail draws.
## The filters are a search text, a kind, a mode, a group (T-286) and favourites only. Favourites are kept in the user's settings by the entry's
## SHA-256, and saved at once, so they persist across a restart. No scene tree and no backend: the panel and the tests drive it.

signal changed()

## The letters with accents the search reads as plain ones (T-281).
const PLAIN := {
	"á": "a", "ä": "a", "č": "c", "ď": "d", "é": "e", "ě": "e", "í": "i", "ľ": "l", "ĺ": "l", "ň": "n", "ó": "o", "ô": "o", "ö": "o",
	"ř": "r", "ŕ": "r", "š": "s", "ť": "t", "ú": "u", "ů": "u", "ü": "u", "ý": "y", "ž": "z",
}

## The library's groups (T-281, T-286), in the order the filter shows them.
const GROUPS: Array[String] = ["track", "platform", "signals", "signs", "street", "vegetation"]

var _entries: Array[Dictionary] = []
var _settings: UserSettings
var _search := ""
var _kind := ""
var _mode := ""
var _group := ""
var _favourites_only := false


## `settings` holds the favourites; a memory-only [UserSettings] when none is given.
func _init(settings: UserSettings = null) -> void:
	_settings = settings if settings != null else UserSettings.new()


func settings() -> UserSettings:
	return _settings


## The entries of a `catalogue.list` reply.
func set_entries(entries: Array) -> void:
	_entries.clear()
	for entry: Variant in entries:
		if entry is Dictionary:
			_entries.append(entry)
	changed.emit()


func entries() -> Array[Dictionary]:
	return _entries.duplicate()


## The entry whose SHA-256 is `sha256`, or an empty dictionary.
func entry(sha256: String) -> Dictionary:
	for found: Dictionary in _entries:
		if String(found.get("sha256", "")) == sha256:
			return found
	return {}


## The first entry named `entry_name` (the project's own before the built-in ones, as `catalogue.list` orders them).
func entry_named(entry_name: String) -> Dictionary:
	for found: Dictionary in _entries:
		if String(found.get("name", "")) == entry_name:
			return found
	return {}


func set_search(text: String) -> void:
	if text != _search:
		_search = text
		changed.emit()


func search() -> String:
	return _search


## "" shows every kind.
func set_kind(kind: String) -> void:
	if kind != _kind:
		_kind = kind
		changed.emit()


func kind() -> String:
	return _kind


## "" shows every mode.
func set_mode(mode: String) -> void:
	if mode != _mode:
		_mode = mode
		changed.emit()


func mode() -> String:
	return _mode


## "" shows every group (T-286).
func set_group(group: String) -> void:
	if group != _group:
		_group = group
		changed.emit()


func group() -> String:
	return _group


func set_favourites_only(on: bool) -> void:
	if on != _favourites_only:
		_favourites_only = on
		changed.emit()


func favourites_only() -> bool:
	return _favourites_only


func is_favourite(sha256: String) -> bool:
	return _settings.is_library_favourite(sha256)


## Marks or unmarks an entry as a favourite and saves the settings at once.
func set_favourite(sha256: String, on: bool) -> void:
	if on == is_favourite(sha256):
		return
	_settings.set_library_favourite(sha256, on)
	_settings.save()
	changed.emit()


## `text` in small letters without their accents, so that a word typed without them finds the entry (T-281).
static func folded(text: String) -> String:
	var out := text.to_lower()
	for letter: String in PLAIN:
		out = out.replace(letter, String(PLAIN[letter]))
	return out


## The entries the filters keep: favourites first, then by the title shown. Every word of the search must appear in the entry's name,
## its titles in both languages, kind, description, licence, group or search words, in any case and with or without its accents.
func filtered() -> Array[Dictionary]:
	var words := folded(_search).split(" ", false)
	var kept: Array[Dictionary] = []
	for found: Dictionary in _entries:
		if not _kind.is_empty() and String(found.get("kind", "")) != _kind:
			continue
		if not _mode.is_empty() and not (found.get("modes", []) as Array).has(_mode):
			continue
		if not _group.is_empty() and String(found.get("group", "")) != _group:
			continue
		var sha := String(found.get("sha256", ""))
		if _favourites_only and not is_favourite(sha):
			continue
		var haystack := folded(" ".join([
			String(found.get("name", "")), ItemTitle.search_words(found), String(found.get("kind", "")), String(found.get("description", "")),
			String(found.get("licence", "")), String(found.get("group", "")), " ".join(PackedStringArray(found.get("keywords", []))),
		]))
		var matched := true
		for word in words:
			if not haystack.contains(word):
				matched = false
				break
		if matched:
			kept.append(found)
	kept.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
		var fa := is_favourite(String(a.get("sha256", "")))
		var fb := is_favourite(String(b.get("sha256", "")))
		if fa != fb:
			return fa
		var title_a := folded(ItemTitle.of_entry(a))
		var title_b := folded(ItemTitle.of_entry(b))
		return title_a < title_b if title_a != title_b else String(a.get("name", "")) < String(b.get("name", "")))
	return kept


## The groups the entries name, in the order of [constant GROUPS], then any other.
func groups() -> PackedStringArray:
	var named := PackedStringArray()
	for entry_found: Dictionary in _entries:
		var group_name := String(entry_found.get("group", ""))
		if not group_name.is_empty() and not named.has(group_name):
			named.append(group_name)
	named.sort()
	var found := PackedStringArray()
	for group_name in GROUPS:
		if named.has(group_name):
			found.append(group_name)
	for group_name in named:
		if not found.has(group_name):
			found.append(group_name)
	return found


## The kinds the entries declare, sorted.
func kinds() -> PackedStringArray:
	var found := PackedStringArray()
	for entry_found: Dictionary in _entries:
		var kind_name := String(entry_found.get("kind", ""))
		if not kind_name.is_empty() and not found.has(kind_name):
			found.append(kind_name)
	found.sort()
	return found


## The modes the entries serve, sorted.
func modes() -> PackedStringArray:
	var found := PackedStringArray()
	for entry_found: Dictionary in _entries:
		for mode_name: Variant in entry_found.get("modes", []):
			if not found.has(String(mode_name)):
				found.append(String(mode_name))
	found.sort()
	return found
