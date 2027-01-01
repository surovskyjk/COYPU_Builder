class_name CommandSearch
extends RefCounted
## What the command field finds (T-352): names compared without accents and upper case, the best first.

const _PLAIN := {
	"á": "a", "ä": "a", "à": "a", "â": "a", "ą": "a", "č": "c", "ć": "c", "ç": "c", "ď": "d", "é": "e", "ě": "e", "è": "e", "ê": "e", "ë": "e", "ę": "e",
	"í": "i", "î": "i", "ï": "i", "ĺ": "l", "ľ": "l", "ł": "l", "ň": "n", "ń": "n", "ñ": "n", "ó": "o", "ô": "o", "ö": "o", "ő": "o", "ŕ": "r", "ř": "r",
	"š": "s", "ś": "s", "ß": "s", "ť": "t", "ú": "u", "ů": "u", "ü": "u", "ű": "u", "ý": "y", "ž": "z", "ź": "z", "ż": "z",
}


## `text` in lower case and without accents. It has as many characters as `text`, so a place in one is the same place in the other.
static func fold(text: String) -> String:
	var out := text.to_lower()
	for k in out.length():
		if out.unicode_at(k) > 127 and _PLAIN.has(out[k]):
			out[k] = _PLAIN[out[k]]
	return out


## How well `name` answers `query`: 0 when it starts with it, 1 when every word of it starts a word, 2 when every word stands somewhere,
## -1 when it does not. `also` holds more words for the same thing, and a match only there is the last.
static func rank(query: String, name: String, also := "") -> int:
	var wanted := fold(query).strip_edges()
	if wanted.is_empty():
		return -1
	var folded := fold(name)
	if folded.begins_with(wanted):
		return 0
	var words := wanted.split(" ", false)
	if _all(words, folded, true):
		return 1
	if _all(words, folded, false):
		return 2
	return 3 if _all(words, folded + " " + fold(also), true) else -1


## The entries that answer `query`, the best first and at most `limit`; with the accents as typed before without. An entry is a dictionary with `name`, and `also` if it has other words.
static func find(query: String, entries: Array[Dictionary], limit: int) -> Array[Dictionary]:
	var by_rank: Array[Array] = [[], [], [], [], [], [], [], []]
	var typed := query.strip_edges().to_lower()
	for entry in entries:
		var at := rank(query, String(entry["name"]), String(entry.get("also", "")))
		if at >= 0:
			by_rank[at * 2 + (0 if String(entry["name"]).to_lower().contains(typed) else 1)].append(entry)
	var found: Array[Dictionary] = []
	for group in by_rank:
		found.append_array(group)
	return found.slice(0, limit)


## Where the words of `query` stand in `name`, as (start, length) in order, for the marks in the list.
static func marks(query: String, name: String) -> Array[Vector2i]:
	var folded := fold(name)
	var out: Array[Vector2i] = []
	for word in fold(query).split(" ", false):
		var at := _word_start(folded, word)
		if at < 0:
			at = folded.find(word)
		if at >= 0 and not out.any(func(mark: Vector2i) -> bool: return at < mark.x + mark.y and mark.x < at + word.length()):
			out.append(Vector2i(at, word.length()))
	out.sort()
	return out


## The station a query names, in metres, or NAN. A whole number of at most three digits is kilometres, as a person says it.
static func station_of(query: String) -> float:
	var body := query.strip_edges()
	if body.length() <= 3 and body.is_valid_int():
		return NAN if int(body) < 0 else float(body) * 1000.0
	return Fmt.parse_station(body)


static func _all(words: PackedStringArray, text: String, at_start: bool) -> bool:
	for word in words:
		if (_word_start(text, word) if at_start else text.find(word)) < 0:
			return false
	return true


static func _word_start(text: String, word: String) -> int:
	var at := text.find(word)
	while at > 0 and _is_letter(text.unicode_at(at - 1)):
		at = text.find(word, at + 1)
	return at


static func _is_letter(code: int) -> bool:
	return code >= 48 and code <= 57 or code >= 97 and code <= 122 or code > 127
