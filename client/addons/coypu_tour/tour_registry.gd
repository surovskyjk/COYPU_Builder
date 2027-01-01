class_name TourRegistry
extends RefCounted
## What a lesson may name (T-323): the controls it points at, the conditions that end a step, and the actions of *Show me*. The names are
## the contract between the lessons and the app. What only a feature knows is registered by the composition root as Callables, so the
## tutorial needs no feature's class. `command:<id>` names a ribbon command without registration.
##
## A finder returns the [Control] to point at, a [Rect2] in window pixels, or null while there is nothing to show.

##
## Every action asks [member guard] first, the rule that keeps the user's work safe ([method GuidedTour.may_touch]). Only what sends the
## open project nothing is let past it.

const COMMAND := "command:"
const OPENS_A_PROJECT: Array[StringName] = [Ribbon.CMD_FILE_NEW]  # [ProjectFiles] asks the user itself

## `func() -> bool`: whether the tour may send the open project a command now.
var guard := Callable()
## Why the last action could not go on, for the card; "" when nothing stopped it.
var refusal := ""

var _ribbon: Ribbon
var _targets := {}
var _conditions := {}
var _actions := {}
var _settings := {}
var _clear: Array[Callable] = []
var _giving_way: Array[Callable] = []


func _init(ribbon: Ribbon = null) -> void:
	_ribbon = ribbon


## `missing` tells the user how to bring the target back when it is not shown: a text, or `func() -> String`.
func add_target(name: String, finder: Callable, missing: Variant = "") -> void:
	_targets[name] = {"finder": finder, "missing": missing, "tab": &""}


## A control a feature added to the ribbon's tab `tab`: while another tab is open, that tab is what the ring goes round.
func add_ribbon_target(name: String, finder: Callable, tab: StringName, missing := "") -> void:
	_targets[name] = {"finder": finder, "missing": missing, "tab": tab}


## `test` is `func(base: Variant) -> bool`. `start` reads what the test compares with, as the step begins. `missing` is what a step that
## requires the condition says while it does not hold: a text, or `func() -> String`.
func add_condition(name: String, test: Callable, start := Callable(), missing: Variant = "") -> void:
	_conditions[name] = {"test": test, "start": start, "missing": missing}


## `run` is `func() -> void`, a coroutine allowed: it does the step as the user would. `guarded` is false only for an action that sends the
## open project nothing.
func add_action(name: String, run: Callable, guarded := true) -> void:
	_actions[name] = {"run": run, "guarded": guarded}


## Something a lesson may change that belongs to the user, such as the look: `read` is `func() -> Variant`, `write` takes that value back.
func add_setting(name: String, read: Callable, write: Callable) -> void:
	_settings[name] = {"read": read, "write": write}


func settings_now() -> Dictionary:
	var out := {}
	for name: String in _settings:
		out[name] = (_settings[name]["read"] as Callable).call()
	return out


func put_back(settings: Dictionary) -> void:
	for name: String in settings:
		if _settings.has(name) and (_settings[name]["read"] as Callable).call() != settings[name]:
			(_settings[name]["write"] as Callable).call(settings[name])


## `finder` is `func() -> Array[Rect2]`: places in the window the card keeps clear of, though the step does not point at them.
## What gives `way` is itself put aside when the card has no other place.
func add_clear(finder: Callable, way := false) -> void:
	(_giving_way if way else _clear).append(finder)


func clear_places() -> Array[Rect2]:
	return _places_of(_clear)


## The places the card keeps clear of only while it has another one.
func places_giving_way() -> Array[Rect2]:
	return _places_of(_giving_way)


static func _places_of(finders: Array[Callable]) -> Array[Rect2]:
	var out: Array[Rect2] = []
	for finder in finders:
		out.append_array(finder.call())
	return out


func has_target(name: String) -> bool:
	if name.begins_with(COMMAND):
		return _ribbon != null and _ribbon.button(StringName(name.trim_prefix(COMMAND))) != null
	return _targets.has(name)


func has_condition(name: String) -> bool:
	return _conditions.has(name)


func has_action(name: String) -> bool:
	return name.begins_with(COMMAND) and has_target(name) or _actions.has(name)


func condition_names() -> Array:
	return _conditions.keys()


func target_names() -> Array:
	return _targets.keys()


func action_names() -> Array:
	return _actions.keys()


## What the condition compares with later.
func baseline(name: String) -> Variant:
	var entry: Dictionary = _conditions.get(name, {})
	var start: Callable = entry.get("start", Callable())
	return start.call() if start.is_valid() else null


## Whether a condition is a change from its baseline, which cannot hold already as a step begins.
func is_change(name: String) -> bool:
	return (_conditions.get(name, {}).get("start", Callable()) as Callable).is_valid()


func holds(name: String, base: Variant = null) -> bool:
	var entry: Dictionary = _conditions.get(name, {})
	return not entry.is_empty() and bool((entry["test"] as Callable).call(base))


func missing_text(name: String) -> String:
	var missing: Variant = _conditions.get(name, {}).get("missing", "")
	return missing.call() if missing is Callable else missing


## Whether an action may run only in the tour's own project.
func is_guarded(name: String) -> bool:
	if name.begins_with(COMMAND):
		return not OPENS_A_PROJECT.has(StringName(name.trim_prefix(COMMAND)))
	return bool(_actions.get(name, {}).get("guarded", true))


## Coroutine. Does a step for the user, unless it would send something to a project that is not the tour's.
func run(name: String) -> void:
	if is_guarded(name) and guard.is_valid() and not guard.call():
		return
	if name.begins_with(COMMAND):
		var id := StringName(name.trim_prefix(COMMAND))
		if _ribbon != null and can_press(_ribbon.button(id)):
			if not _ribbon.tab_of(id).is_empty():
				_ribbon.set_active_tab(_ribbon.tab_of(id))
			_ribbon.command_invoked.emit(id)
	elif _actions.has(name):
		await (_actions[name]["run"] as Callable).call()


## Presses `button` for the user when the user could; else [member refusal] says why not, which is the last line of its tooltip.
func press(button: BaseButton) -> bool:
	if not can_press(button):
		return false
	button.pressed.emit()
	return true


func can_press(button: BaseButton) -> bool:
	if button != null and not button.disabled:
		return true
	var tip := button.tooltip_text.strip_edges() if button != null else ""
	refusal = tip.get_slice("\n", tip.get_slice_count("\n") - 1) if not tip.is_empty() else TranslationServer.translate("This cannot be done just now.")
	return false


## Where to point for `names`, in order of preference: `{"rect": Rect2, "window": Window, "control": Control, "note": String}`. The note
## says how to reach the target where another control leads to it. Without anything to show, the rectangle is empty.
func find(names: Array, main: Window) -> Dictionary:
	var note := ""
	for index in names.size():
		var name := String(names[index])
		var found := _find_command(StringName(name.trim_prefix(COMMAND))) if name.begins_with(COMMAND) else _find_registered(name, main)
		if index == 0:
			note = found.get("note", "")
		if found.has("rect"):
			found["note"] = note if index > 0 else String(found.get("note", ""))
			return found
	return {"rect": Rect2(), "window": main, "control": null, "note": note}


func _find_registered(name: String, main: Window) -> Dictionary:
	var entry: Dictionary = _targets.get(name, {})
	if entry.is_empty():
		return {}
	var at: Variant = (entry["finder"] as Callable).call()
	if not String(entry["tab"]).is_empty() and _ribbon != null and _ribbon.active_tab() != entry["tab"]:
		return _shown(_tab_header(entry["tab"]), _tab_note(entry["tab"]))
	if at is Rect2 and (at as Rect2).has_area():
		return {"rect": at, "window": main, "control": null, "note": ""}
	var control := at as Control if at is Object and is_instance_valid(at) else null
	if control != null and control.is_visible_in_tree():
		return _shown(control, "")
	if control != null and not String(entry["tab"]).is_empty():
		var menu := _ribbon.stand_in(control)
		if menu != null:
			return _shown(menu, _menu_note(menu))
	return {"note": entry["missing"].call() if entry["missing"] is Callable else entry["missing"]}


## A command's button. On a tab that is not open, its tab is the target; in a menu, the menu.
func _find_command(id: StringName) -> Dictionary:
	var button := _ribbon.button(id) if _ribbon != null else null
	if button == null:
		return {}
	var note := ""
	var shown: Control = button
	var tab := _ribbon.tab_of(id)
	if not tab.is_empty() and _ribbon.active_tab() != tab:
		shown = _tab_header(tab)
		note = _tab_note(tab)
	elif not button.is_visible_in_tree():
		shown = _ribbon.stand_in(button)
		note = _menu_note(shown)
	elif button.disabled:
		note = button.tooltip_text.get_slice("\n", button.tooltip_text.get_slice_count("\n") - 1)
	if shown == null or not shown.is_visible_in_tree():
		return {}
	return _shown(shown, note)


func _tab_header(tab: StringName) -> Control:
	return _ribbon.tab_menu() if _ribbon.is_compact() else _ribbon.tab_button(tab)


## What stands before the command in a menu: how to open the menu.
static func _menu_note(menu: Control) -> String:
	var title := String(menu.get_meta(&"title", "")) if menu != null else ""
	return TranslationServer.translate("It is in the menu “%s”.") % title if not title.is_empty() else (
		TranslationServer.translate("It is in the menu of the arrow.") if menu is RibbonMenu else "")


static func _tab_note(tab: StringName) -> String:
	return TranslationServer.translate("Open the tab “%s” first.") % Ribbon.tab_title(tab)


static func _shown(control: Control, note: String) -> Dictionary:
	return {"rect": shown_rect(control), "window": control.get_window(), "control": control, "note": note}


## The part of a control that can be seen: what lies outside a scrolling or a clipping parent is cut off.
static func shown_rect(control: Control) -> Rect2:
	var rect := control.get_global_rect()
	var parent := control.get_parent()
	while parent is Control:
		var above := parent as Control
		if above.clip_contents or above is ScrollContainer:
			var cut := rect.intersection(above.get_global_rect())
			rect = cut if cut.has_area() else Rect2(rect.position.clamp(above.get_global_rect().position, above.get_global_rect().end), Vector2.ONE)
		parent = parent.get_parent()
	return rect
