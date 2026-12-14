extends GdUnitTestSuite
## The running-value card of a tool never overlaps a floating Inspector (T-199 item 19, acceptance criterion 10). In Sandbox the Inspector
## floats over the 3D view; the card of Library placement and the card of Measure are placed beside the pointer at every point of the view
## and must miss every floating dock. The card of Measure also keeps off its own floating panel.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _SANDBOX := &"sandbox"
const _SIZE := Vector2i(1280, 720)
const _CARD_SIZE := Vector2(260.0, 96.0)
const _STEP_PX := 24.0

var _shell: UiShell


func after_test() -> void:
	if is_instance_valid(_shell):
		_shell.close_dialogs()
	_shell = null
	await get_tree().process_frame
	await get_tree().process_frame
	get_window().size = Vector2i(64, 64)


func _sandbox_shell() -> UiShell:
	get_window().size = _SIZE
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(_SIZE)
	add_child(host)
	auto_free(host)
	_shell = (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(_shell)
	await get_tree().process_frame
	await get_tree().process_frame
	_shell._settings.set_preset_id(_SANDBOX)
	_shell.apply_preset(_SANDBOX, _shell._settings.panel_opacity())
	await get_tree().process_frame
	await get_tree().process_frame
	return _shell


## The floating docks over the 3D view, in the view's own pixels: the Inspector among them.
func _docks() -> Array[Rect2]:
	return _shell.view_exclusions()


## A card in the 3D world beside a pointer at `pointer`, placed as `follow` places it. The card is at the world's origin, so its
## rectangle is in the view's own pixels, the same space as the docks.
func _card_rect(card: PlacementCard, pointer: Vector2, extra: Array[Rect2]) -> Rect2:
	card.follow(pointer, Vector2(_SIZE), extra)
	return Rect2(card.position, card.size)


func _assert_clear(label: String, pointer: Vector2, rect: Rect2, docks: Array[Rect2]) -> void:
	for dock: Rect2 in docks:
		assert_bool(rect.intersects(dock)).append_failure_message(
			"%s: card %s at pointer %s overlaps the floating dock %s" % [label, str(rect), str(pointer), str(dock)]).is_false()


func _sweep(label: String, card: PlacementCard, extra: Array[Rect2]) -> void:
	var docks := _docks()
	assert_array(docks).append_failure_message("no floating dock over the view in Sandbox").is_not_empty()
	var world_size := Vector2(_SIZE)
	var y := _STEP_PX
	while y < world_size.y:
		var x := _STEP_PX
		while x < world_size.x:
			var pointer := Vector2(x, y)
			var rect := _card_rect(card, pointer, extra)
			_assert_clear(label, pointer, rect, docks)
			x += _STEP_PX
		y += _STEP_PX


func _card(world: SubViewport) -> PlacementCard:
	var card: PlacementCard = auto_free(PlacementCard.new())
	world.add_child(card)
	card.set_fields(PlacementCard.Fields.NONE)
	card.size = _CARD_SIZE
	return card


func _world() -> SubViewport:
	var world: SubViewport = auto_free(SubViewport.new())
	world.size = _SIZE
	add_child(world)
	return world


## Library placement: its card follows with the shell's free rectangle alone (LibraryEditor calls `follow(screen, world size)`).
func test_a_library_placement_card_never_overlaps_the_floating_inspector_in_sandbox() -> void:
	await _sandbox_shell()
	var card := _card(_world())
	_sweep("library placement", card, [] as Array[Rect2])


## Measure: its card follows with its own floating panel as an extra blocked rectangle (MeasureEditor calls `follow(screen, world size,
## extra)`), so it is clear of the Inspector and of the panel.
func test_a_measure_card_never_overlaps_the_floating_inspector_in_sandbox() -> void:
	await _sandbox_shell()
	var card := _card(_world())
	var panel := Rect2(Vector2(40.0, 40.0), Vector2(300.0, 160.0))
	var extra: Array[Rect2] = [panel]
	_sweep("measure", card, extra)
