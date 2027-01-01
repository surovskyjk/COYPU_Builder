class_name Messages
extends RefCounted
## The text of a backend message (ADR 0019, T-168 Part B). The backend sends a stable `key`, the raw named `args`, and its
## English `message`. The client shows the translation of the key when one exists (`client/locale/cs_messages.po`, T-315), with the
## arguments filled in through Fmt, and the backend's English otherwise. The client never matches a message by its text: it compares
## keys or codes.
##
## A template's field is `{name}`, with one of these after the name:
## - `{name:.2f}`, `{name:g}` and `{name:,}`: a number with fixed decimals, with six digits at most, and with its thousands parted;
## - `{name:km}`: a station in metres, written as the app writes a station;
## - `{name:word}`: a word of the backend, translated with the context `word`, or shown as it is;
## - `{name:keyed}`: a sentence inside the sentence, by its own key in the argument `keyed` and with the same arguments;
## - `{name|one|few|many}`: the form of a noun or a verb that the number `name` takes, without the number;
## - `{name?a=text|b=other}`: the text of the value `name` has.
## A key whose sentence depends on its arguments has several templates, parted by ` || `: the first whose fields are all there is shown.

const ALTERNATIVES := " || "
const WORD_CONTEXT := &"word"
## The digits `{name:g}` shows at most, as the backend's English does.
const _GENERAL_DIGITS := 6

static var _field_pattern: RegEx


## The text to show for `key` with `args`: the translated template with its fields filled, or `fallback` when the key has no
## translation, or none whose fields are all in `args`.
static func text(key: String, args: Dictionary, fallback: String) -> String:
	if key.is_empty():
		return fallback
	var translated := String(TranslationServer.translate(key))
	if translated == key:
		return fallback
	for template in translated.split(ALTERNATIVES):
		if has_fields(template, args):
			return fill(template, args)
	return fallback


## True when `args` holds every field of `template`.
static func has_fields(template: String, args: Dictionary) -> bool:
	for found in _fields().search_all(template):
		if not args.has(found.get_string("name")):
			return false
	return true


## The text of a backend error (`code`, `key`, `args`, `message`, `refs`). A refusal of several errors carries `refs`, one
## keyed reference per error: their texts are joined with "; ". Otherwise the client's template for the key, else the
## backend's English.
static func of_error(error: Dictionary) -> String:
	var refs: Array = error.get("refs", [])
	if not refs.is_empty():
		var parts := PackedStringArray()
		for ref: Variant in refs:
			if ref is Dictionary:
				parts.append(ref_text(ref))
		if not parts.is_empty():
			return "; ".join(parts)
	return text(String(error.get("key", "")), error.get("args", {}), String(error.get("message", "")))


## The text of one keyed reference (`key`, `args`, `message`): the client's template for its key, else its English.
static func ref_text(ref: Dictionary) -> String:
	return text(String(ref.get("key", "")), ref.get("args", {}), String(ref.get("message", "")))


## The texts of a reply's `notes`, each a keyed reference, one to a line.
static func ref_lines(refs: Array) -> String:
	var lines := PackedStringArray()
	for ref: Variant in refs:
		if ref is Dictionary:
			lines.append(ref_text(ref as Dictionary))
	return "\n".join(lines)


## The warnings of a project's state (`warnings`, and `warning_refs` parallel to it), each by its key where it has one.
static func warnings_of(state: Dictionary) -> PackedStringArray:
	var refs: Array = state.get("warning_refs", [])
	var warnings: Array = state.get("warnings", [])
	var lines := PackedStringArray()
	for index in warnings.size():
		var ref: Dictionary = refs[index] if index < refs.size() and refs[index] is Dictionary else {}
		lines.append(text(String(ref.get("key", "")), ref.get("args", {}), String(warnings[index])))
	return lines


## The sentence of an issue or reason dictionary (`key`, `args`, `sentence`): the client's template for its key, else the
## backend's English `sentence`.
static func sentence_of(item: Dictionary) -> String:
	return text(String(item.get("key", "")), item.get("args", {}), String(item.get("sentence", "")))


## The name of a history entry (`key`, `args`, `label`): the client's template for its key, else its stored text.
static func step_text(entry: Dictionary) -> String:
	return text(String(entry.get("key", "")), entry.get("args", {}), String(entry.get("label", "")))


## Fills each field of `template` with its value in `args`: a plain `{name}` counts an int, shows a float as it is, and any other
## value as text. A field without a value stays as it is written.
static func fill(template: String, args: Dictionary) -> String:
	var filled := ""
	var from := 0
	for found in _fields().search_all(template):
		var name := found.get_string("name")
		if not args.has(name):
			continue
		filled += template.substr(from, found.get_start() - from) + _shown(args[name], found.get_string("rest"), args)
		from = found.get_end()
	return filled + template.substr(from)


static func _fields() -> RegEx:
	if _field_pattern == null:
		_field_pattern = RegEx.create_from_string("\\{(?<name>[A-Za-z_]\\w*)(?<rest>[:|?][^{}]*)?\\}")
	return _field_pattern


static func _shown(value: Variant, rest: String, args: Dictionary) -> String:
	if rest.begins_with("|"):
		return _form_of(value, rest.substr(1).split("|"))
	if rest.begins_with("?"):
		for choice in rest.substr(1).split("|"):
			if choice.get_slice("=", 0) == str(value):
				return choice.substr(choice.find("=") + 1)
		return str(value)
	match rest:
		":word":
			return String(TranslationServer.translate(str(value), WORD_CONTEXT))
		":keyed":
			return text(String(args.get("keyed", "")), args, str(value))
	if value is int or value is float:
		return _number(value, rest)
	return str(value)


static func _number(value: Variant, spec: String) -> String:
	if spec == ":km":
		var written := Fmt.station(float(value), 6)
		return written.left(-3) + written.right(3).rstrip("0")
	if spec == ":g":
		return _general(float(value))
	if spec == ":," and value is int:
		return Fmt.count(value, true)
	if spec.begins_with(":.") and spec.ends_with("f"):
		return Fmt.number(float(value), spec.trim_prefix(":.").trim_suffix("f").to_int())
	return Fmt.count(value) if value is int else Fmt.number(value, -1)


## A number with six digits at most and no zeros at its end.
static func _general(value: float) -> String:
	if value == 0.0 or not is_finite(value):
		return Fmt.number(value, -1)
	var before_point := int(floorf(log(absf(value)) / log(10.0))) + 1
	var decimals := clampi(_GENERAL_DIGITS - before_point, 0, 12)
	var written := Fmt.number(value, decimals)
	return written.rstrip("0").rstrip(".,") if decimals > 0 else written


## The form a noun takes after `value`: the first for one, the second for two to four, the last for any other number. With two forms
## the second is every number but one.
static func _form_of(value: Variant, forms: PackedStringArray) -> String:
	var number := float(str(value))
	if number == 1.0:
		return forms[0]
	if forms.size() > 2 and not (number == 2.0 or number == 3.0 or number == 4.0):
		return forms[forms.size() - 1]
	return forms[1]
