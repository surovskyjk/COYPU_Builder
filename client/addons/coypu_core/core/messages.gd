class_name Messages
extends RefCounted
## The text of a backend message (ADR 0019, T-168 Part B). The backend sends a stable `key`, the raw named `args`, and its
## English `message`. The client shows the translation of the key when one exists, with the arguments filled in through
## Fmt, and the backend's English otherwise. The client never matches a message by its text: it compares keys or codes.


## The text to show for `key` with `args`: the translated template with each `{name}` filled, or `fallback` when the key
## has no translation.
static func text(key: String, args: Dictionary, fallback: String) -> String:
	if key.is_empty():
		return fallback
	var template := TranslationServer.translate(key)
	if template == key:
		return fallback
	return fill(template, args)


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


## The sentence of an issue or reason dictionary (`key`, `args`, `sentence`): the client's template for its key, else the
## backend's English `sentence`.
static func sentence_of(item: Dictionary) -> String:
	return text(String(item.get("key", "")), item.get("args", {}), String(item.get("sentence", "")))


## Fills each `{name}` in `template` with the matching value of `args`: an int is counted, a float is shown as it is,
## and any other value is shown as text.
static func fill(template: String, args: Dictionary) -> String:
	var text := template
	for name in args.keys():
		var value: Variant = args[name]
		var shown := ""
		if value is int:
			shown = Fmt.count(value)
		elif value is float:
			shown = Fmt.number(value, -1)
		else:
			shown = str(value)
		text = text.replace("{%s}" % str(name), shown)
	return text
