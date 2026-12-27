class_name MeasureRules
extends RefCounted
## The measuring rules in words (T-322): a fill reaches down to the original or to the stripped ground, and a ballast bed holds the
## space its sleepers take or not. The names are the backend's; both volumes come from it.

const FILL_FROM := "fill_from"
const BALLAST := "ballast_sleepers"
const ORIGINAL := "original_ground"
const STRIPPED := "stripped_ground"
const INCLUDED := "included"
const DEDUCTED := "deducted"
## Each rule's values, the default first, as `coypu_document.settings.CHOICES` has them.
const VALUES := {FILL_FROM: [ORIGINAL, STRIPPED], BALLAST: [INCLUDED, DEDUCTED]}
## Each rule's project setting.
const SETTINGS := {FILL_FROM: "measure.fill_from", BALLAST: "measure.ballast_sleepers"}


## How a volume is measured by `basis`, to follow a value: "from the original ground".
static func basis_text(basis: String) -> String:
	match basis:
		ORIGINAL:
			return TranslationServer.translate("from the original ground")
		STRIPPED:
			return TranslationServer.translate("from the stripped ground")
		INCLUDED:
			return TranslationServer.translate("with the space of the sleepers")
		DEDUCTED:
			return TranslationServer.translate("without the space of the sleepers")
	return basis


## One sentence of a rule's value: "Fill is measured from the original ground."
static func sentence(basis: String) -> String:
	match basis:
		ORIGINAL:
			return TranslationServer.translate("Fill: from the original ground.")
		STRIPPED:
			return TranslationServer.translate("Fill: from the ground after the topsoil is taken off.")
		INCLUDED:
			return TranslationServer.translate("Ballast bed: with the space of its sleepers.")
		DEDUCTED:
			return TranslationServer.translate("Ballast bed: without the space of its sleepers.")
	return ""


## The rule's value in a few words, for one line: "Fill: original ground".
static func short_text(basis: String) -> String:
	match basis:
		ORIGINAL:
			return TranslationServer.translate("Fill: original ground")
		STRIPPED:
			return TranslationServer.translate("Fill: stripped ground")
		INCLUDED:
			return TranslationServer.translate("Ballast: with sleepers")
		DEDUCTED:
			return TranslationServer.translate("Ballast: without sleepers")
	return ""


## The rules an answer with `rules` follows, each that a value in it depends on: the `rule_totals` of `quantities.get`, or the codes in
## the `total` of a comparison.
static func followed(answer: Dictionary) -> PackedStringArray:
	var held: Dictionary = answer.get("rules", {})
	var found := {}
	for item: Variant in answer.get("rule_totals", []):
		found[String((item as Dictionary).get("basis", ""))] = true
	if not answer.has("rule_totals"):
		for item: Variant in answer.get("total", []):
			var code := String((item as Dictionary).get("code", ""))
			if code == "earthworks.fill" or code.begins_with("earthworks.fill."):
				found[String(held.get(FILL_FROM, ""))] = true
			elif code.begins_with("layer.ballast"):
				found[String(held.get(BALLAST, ""))] = true
	var parts := PackedStringArray()
	for rule: String in VALUES:
		var value := String(held.get(rule, ""))
		if found.has(value):
			parts.append(value)
	return parts


## What an answer's volumes follow, in one line; "" when no value in it depends on a rule.
static func line(answer: Dictionary) -> String:
	var parts := PackedStringArray()
	for value in followed(answer):
		parts.append(short_text(value))
		if value == DEDUCTED and _beds(answer) > 0.0:
			parts[-1] += " " + TranslationServer.translate("(turnouts: with, %s)") % _cubic(_beds(answer))
	return " · ".join(parts)


## The same in whole sentences, for a tooltip.
static func sentences(answer: Dictionary) -> String:
	var parts := PackedStringArray()
	for value in followed(answer):
		parts.append(sentence(value))
		if value == DEDUCTED and _beds(answer) > 0.0:
			parts.append(junction_beds_text(answer))
	return "\n".join(parts)


## That the turnouts' own beds hold their bearers' space by either rule, with their volume; "" in an answer without any.
static func junction_beds_text(answer: Dictionary) -> String:
	if _beds(answer) <= 0.0:
		return ""
	return TranslationServer.translate("The turnouts' own beds, %s, are counted whole: they still hold the space of their bearers.") % _cubic(_beds(answer))


## Whose volume a deducted sleeper has, of a record's or a solid's `sleepers`; "" for none.
static func sleeper_text(source: String) -> String:
	match source:
		"section":
			return TranslationServer.translate("the sleeper's volume is the one the section gives")
		"mass":
			return TranslationServer.translate("the sleeper's volume is worked out from its mass")
		"drawn":
			return TranslationServer.translate("the sleeper's volume is that of the drawn body")
	return ""


static func _beds(answer: Dictionary) -> float:
	return float(answer.get("junction_beds", 0.0))


static func _cubic(value: float) -> String:
	return (TranslationServer.translate("%s m³") % QuantitiesSession.quantity_text(value, "volume")).replace(" m³", "\u00a0m³")


## The tooltip of a value that depends on a rule: it and the other one, each with how it is measured; "" for any other value.
static func values_text(item: Dictionary) -> String:
	var basis := String(item.get("basis", ""))
	if basis.is_empty():
		return ""
	var lines := PackedStringArray([volume_text(float(item.get("value", 0.0)), basis)])
	for other: Variant in item.get("other", []):
		lines.append(volume_text(float((other as Dictionary).get("value", 0.0)), String((other as Dictionary).get("basis", ""))))
	return "\n".join(lines)


## "1234.50 m³ from the original ground"; the unit never leaves its number at a line's end.
static func volume_text(value: float, basis: String) -> String:
	return (TranslationServer.translate("%s m³ %s", "a volume and how it is measured") % [QuantitiesSession.quantity_text(value, "volume"), basis_text(basis)]).replace(" m³", "\u00a0m³")
