class_name FocusRegions
extends RefCounted
## The keyboard focus regions of the shell (T-162): the view, Layers, the Inspector and the bottom dock. A region is focused when
## the focus owner is its root or inside it. F6 and Shift+F6 move to the next and previous region in order ([method next],
## [method previous]); [method cycle] moves between the controls of the focused region and never out of it.
##
## The shell registers the four regions. A later panel registers itself with [method register] and joins the F6 cycle at its order;
## a region whose root has been freed leaves the cycle without a call. The model reads the focus from the viewport it is given
## and holds no other node.

## The focus moved into `region`, or out of every region (`&""`).
signal region_changed(region: StringName)

var _viewport: Viewport
var _regions := {}        # name -> {"root": Control, "order": int}
var _last_focused := {}   # name -> Control: the control last focused inside the region
var _current := &""       # the region last reported by region_changed
var _last := &""          # the region that most recently had the focus; kept when the focus leaves every region


## `host` is any node in the tree whose viewport holds the focus (the shell).
func _init(host: Node) -> void:
	_viewport = host.get_viewport()
	_viewport.gui_focus_changed.connect(_on_gui_focus_changed)


## Adds `region` with its `root` at `order`. A name registered again replaces the earlier entry.
func register(region: StringName, root: Control, order: int) -> void:
	_regions[region] = {"root": root, "order": order}


func unregister(region: StringName) -> void:
	_regions.erase(region)
	_last_focused.erase(region)


## The live regions, in F6 order. A region whose root was freed is not listed.
func names() -> Array[StringName]:
	var live: Array[StringName] = []
	for region: StringName in _regions.keys():
		if root(region) != null:
			live.append(region)
	live.sort_custom(func(a: StringName, b: StringName) -> bool: return _order_of(a) < _order_of(b))
	return live


## The root control of `region`, or null when it is not registered or its root was freed.
func root(region: StringName) -> Control:
	var entry: Dictionary = _regions.get(region, {})
	var node: Variant = entry.get("root")
	return node as Control if is_instance_valid(node) else null


## The region the focus owner is in, or `&""` when no region has the focus.
func current() -> StringName:
	return _region_of(_viewport.gui_get_focus_owner())


## The region that most recently had the focus. It is kept when the focus leaves every region, and when the focused control is freed
## (a refresh of a panel rebuilds its controls), so the focus can return to the region it was in (T-162).
func last() -> StringName:
	return _last


## Moves the focus into `region`: the control last focused there, else its first focusable control. False when there is no such
## control.
func focus(region: StringName) -> bool:
	var target := _target_of(region)
	if target == null:
		return false
	target.grab_focus()
	return true


## Moves to the next region in F6 order that has a focusable control. False when no region can take the focus.
func next() -> bool:
	return _step(1)


## Moves to the previous region in F6 order that has a focusable control (Shift+F6). False when no region can take the focus.
func previous() -> bool:
	return _step(-1)


## Moves the focus to the next (`forward`) or previous focusable control of the focused region, wrapping at its ends. Returns true when
## the key is taken: with no region focused the focus goes to the region last focused, so Tab never leaves a region.
func cycle(forward: bool) -> bool:
	var region := current()
	if region.is_empty():
		var fallback := _last if not _last.is_empty() else _first_region()
		return fallback != &"" and focus(fallback)
	var controls := focusables(region)
	if controls.is_empty():
		return true
	var index := controls.find(_viewport.gui_get_focus_owner())
	var target: Control
	if index == -1:
		target = controls[0] if forward else controls[controls.size() - 1]
	else:
		target = controls[posmod(index + (1 if forward else -1), controls.size())]
	target.grab_focus()
	return true


## The focusable controls of `region` in tree order: visible, with a focus mode other than none, and in the region's own window (a
## popup under a control is not part of the region's Tab order). Internal children count too, such as a TabContainer's tab bar (T-162).
## Empty when the region is unknown.
func focusables(region: StringName) -> Array[Control]:
	var found: Array[Control] = []
	var root_control := root(region)
	if root_control != null:
		_collect(root_control, root_control.get_window(), found)
	return found


func _collect(node: Node, window: Window, found: Array[Control]) -> void:
	if node is Window and node != window:
		return
	if node is CanvasItem and not (node as CanvasItem).visible:
		return
	# A disabled button refuses the focus (Godot's grab_focus does nothing), so it is left out of the Tab order (T-162). So does a control
	# that is there for a screen reader only, such as a menu button, while none is running (T-323).
	if node is Control and _takes_focus(node as Control) and (node as Control).get_window() == window:
		if not (node is BaseButton and (node as BaseButton).disabled):
			found.append(node as Control)
	for child: Node in node.get_children(true):
		_collect(child, window, found)


static func _takes_focus(control: Control) -> bool:
	return control.focus_mode != Control.FOCUS_NONE and (control.focus_mode != Control.FOCUS_ACCESSIBILITY or control.get_tree().is_accessibility_enabled())


## The next region in `direction` that can take the focus. A region with no focusable control (the bottom dock with its tab bar hidden,
## say) is skipped, so F6 never stops on it and never gets stuck behind it (T-162).
func _step(direction: int) -> bool:
	var order := names()
	var count := order.size()
	if count == 0:
		return false
	var from := current()
	if from.is_empty():
		from = _last
	var index := order.find(from)
	var start := index
	if index == -1:
		start = -1 if direction > 0 else count
	for offset in range(1, count + 1):
		var candidate := order[posmod(start + direction * offset, count)]
		if _target_of(candidate) != null:
			return focus(candidate)
	return false


## The control a focus into `region` lands on: the one last focused there, when it is still in the region's Tab order, else the first of
## that order. Null when the region has no focusable control. Membership in [method focusables] is the test, so a remembered control that
## was freed, hidden or disabled since is never chosen (T-162).
func _target_of(region: StringName) -> Control:
	if root(region) == null:
		return null
	var controls := focusables(region)
	# Untyped: a control freed since it was remembered must be dropped, and a typed assignment of a freed instance is an error.
	var remembered: Variant = _last_focused.get(region)
	if is_instance_valid(remembered) and controls.has(remembered):
		return remembered as Control
	return controls[0] if not controls.is_empty() else null


func _first_region() -> StringName:
	var order := names()
	return order[0] if not order.is_empty() else &""


func _order_of(region: StringName) -> int:
	return int((_regions[region] as Dictionary).get("order", 0))


func _region_of(node: Control) -> StringName:
	if node == null:
		return &""
	for region: StringName in names():
		if _in_region(node, root(region)):
			return region
	return &""


static func _in_region(node: Control, region_root: Control) -> bool:
	return node == region_root or region_root.is_ancestor_of(node)


func _on_gui_focus_changed(node: Control) -> void:
	var region := _region_of(node)
	if not region.is_empty():
		_last_focused[region] = node
		_last = region
	_report(region)


## Emits region_changed when the region differs from the last one reported. A release of the focus (gui_release_focus) emits no
## gui_focus_changed, so the shell puts the focus back itself, and that move is reported.
func _report(region: StringName) -> void:
	if region != _current:
		_current = region
		region_changed.emit(region)
