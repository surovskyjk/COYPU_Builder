class_name RadialItems
extends RefCounted
## The radial menu's items (T-274): the providers, and the ring made of what they answer. No drawing, so a test needs no scene.
##
## An item is a dictionary:
## - `id` (String or StringName) and `text`, both required;
## - `icon`: the name of an icon of the shell, a [Texture2D], or a Callable that answers one of them whenever the ring is drawn;
## - `enabled` (default true) and `why`, the sentence a disabled item shows;
## - `action`: a [Callable] without arguments, run when the item is chosen;
## - `children`: an Array of items, or a Callable that answers one when the item is opened;
## - `order`: a number; the ring is sorted by it, and by id between equals;
## - `danger`: true for an item that deletes.
##
## Two providers that answer a group (an item with an Array of `children`) under the same id share one group: that is how several
## features fill [constant GROUP_ADD]. A ring holds [constant RadialLayout.MAX_ITEMS]; the last ones of a longer list go into "More".

const GROUP_ADD := &"add"
const GROUP_VIEW := &"view"
const GROUP_MORE := &"more"

## The orders of the first ring, so the features agree on their places without knowing each other.
const ORDER_EDIT := 10
const ORDER_ADD := 20
const ORDER_SECTION := 30
const ORDER_PROFILE := 40
const ORDER_SPEED := 50
const ORDER_DELETE := 60
const ORDER_VIEW := 70
const ORDER_TOPIC := 80
const ORDER_SNAPSHOT := 90

var _providers: Array[Callable] = []


## Adds a provider: `(context: RadialContext) -> Array` of items. A feature calls it once, in the block that wires it in.
func register(provider: Callable) -> void:
	if not _providers.has(provider):
		_providers.append(provider)


func unregister(provider: Callable) -> void:
	_providers.erase(provider)


func provider_count() -> int:
	return _providers.size()


## The ring for `context`: every provider's items, merged, sorted and cut to one ring. A provider that is gone, or that answers something
## that is not a list, is passed over with a warning, and the others' items stay.
func collect(context: RadialContext) -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	for provider in _providers.duplicate():
		if not provider.is_valid():
			_providers.erase(provider)
			continue
		var answer: Variant = provider.call(context)
		if not (answer is Array):
			push_warning("RadialItems: the provider %s gave no list" % provider)
			continue
		for entry: Variant in answer:
			if is_item(entry):
				_merge(found, entry as Dictionary)
			else:
				push_warning("RadialItems: the provider %s gave an item without an id or a text" % provider)
	return arrange(found)


## Whether `entry` can be shown: a dictionary with an id and a text.
static func is_item(entry: Variant) -> bool:
	if not (entry is Dictionary):
		return false
	var item := entry as Dictionary
	return not String(item.get("id", "")).is_empty() and not String(item.get("text", "")).is_empty()


## The items of `item`'s own ring, or an empty list when it opens none.
static func children_of(item: Dictionary) -> Array[Dictionary]:
	var held: Variant = item.get("children")
	if held is Callable:
		held = (held as Callable).call() if (held as Callable).is_valid() else []
	var kept: Array[Dictionary] = []
	if held is Array:
		for entry: Variant in held:
			if is_item(entry):
				_merge(kept, entry as Dictionary)
	return arrange(kept)


static func has_children(item: Dictionary) -> bool:
	var held: Variant = item.get("children")
	return (held is Array and not (held as Array).is_empty()) or held is Callable


static func is_enabled(item: Dictionary) -> bool:
	return bool(item.get("enabled", true))


## `items` sorted by `order`, then by id, and cut to one ring: with more than fit, the last place opens the rest.
static func arrange(items: Array[Dictionary]) -> Array[Dictionary]:
	var sorted := items.duplicate()
	sorted.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
		var first := float(a.get("order", 0.0))
		var second := float(b.get("order", 0.0))
		if first != second:
			return first < second
		return String(a["id"]) < String(b["id"]))
	if sorted.size() <= RadialLayout.MAX_ITEMS:
		return sorted
	var kept := sorted.slice(0, RadialLayout.MAX_ITEMS - 1)
	kept.append({"id": GROUP_MORE, "text": TranslationServer.translate("More"), "icon": "radial_more",
		"children": sorted.slice(RadialLayout.MAX_ITEMS - 1), "order": INF})
	return kept


## Adds `item` to `items`; a group whose id is there already gives its children to that one, and an enabled group wins over a disabled one.
static func _merge(items: Array[Dictionary], item: Dictionary) -> void:
	for at in items.size():
		var other := items[at]
		if String(other["id"]) != String(item["id"]):
			continue
		if not (other.get("children") is Array) or not (item.get("children") is Array):
			break
		var joined := other.duplicate()
		joined["children"] = (other["children"] as Array) + (item["children"] as Array)
		joined["enabled"] = is_enabled(other) or is_enabled(item)
		joined["order"] = minf(float(other.get("order", 0.0)), float(item.get("order", 0.0)))
		items[at] = joined
		return
	items.append(item.duplicate())
