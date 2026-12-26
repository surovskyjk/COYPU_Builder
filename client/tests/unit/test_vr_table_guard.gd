extends GdUnitTestSuite
## The desktop's 3D view while VR shows the model on its table (T-325): the scene is drawn at 1 : 500, so a click of a tool that counts in
## metres would be committed at a five-hundredth. No press, no move and no key of the ring reaches the view then, and the user is told why.
## The panels work as ever, and off the table the view does.


## Counts the pointer's events that reach the viewport it stands in, as the editors' tools do.
class Tool extends Node:
	var presses := 0
	var releases := 0
	var keys := 0

	func _input(event: InputEvent) -> void:
		if event is InputEventMouseButton:
			if (event as InputEventMouseButton).pressed:
				presses += 1
			else:
				releases += 1
		elif event is InputEventKey:
			keys += 1


const _AT := Vector2(200.0, 150.0)
const _ON_PANEL := Vector2(40.0, 40.0)

var _stage: Control
var _view: SubViewportContainer
var _viewport: SubViewport
var _world: Node3D
var _session: XrSession
var _guard: XrTableGuard
var _in_view: Tool
var _ring: Tool
var _panel: Button
var _said: Array[String] = []
var _pressed := 0


func before_test() -> void:
	_said.clear()
	_pressed = 0
	Origin.shift_to(0.0, 0.0, 0.0)
	Session.view().set_look(ViewState.ENGINEERING)
	_stage = Control.new()
	_stage.size = Vector2(400.0, 300.0)
	add_child(_stage)
	_view = SubViewportContainer.new()
	_view.stretch = true
	_view.size = _stage.size
	_stage.add_child(_view)
	_viewport = SubViewport.new()
	_view.add_child(_viewport)
	_world = Node3D.new()
	_viewport.add_child(_world)
	Origin.bind_world(_world)
	_in_view = Tool.new()
	_viewport.add_child(_in_view)
	var cameras := CameraManager.new()
	_world.add_child(cameras)
	_session = XrSession.new()
	add_child(_session)
	_session.setup(cameras, _viewport, _world, UserSettings.new(), _view)
	_session.set_args_seam(PackedStringArray())
	_session.set_process(false)
	_panel = Button.new()
	_panel.size = Vector2(80.0, 80.0)
	_panel.pressed.connect(func() -> void: _pressed += 1)
	_stage.add_child(_panel)
	_guard = XrTableGuard.new()
	add_child(_guard)
	_guard.setup(_session)
	_guard.refused.connect(func(reason: String) -> void: _said.append(reason))
	# A tool that hears the window itself, as the ring of the right click does, and came later than the guard.
	_ring = Tool.new()
	add_child(_ring)
	MockXRInterface.register(true)
	assert_bool(_session.enter()).is_true()
	_session.rig().set_process(false)
	_session.rig().advance(1.0 / 90.0)


func after_test() -> void:
	for node: Node in [_session, _guard, _ring, _stage]:
		if is_instance_valid(node):
			node.free()
	MockXRInterface.unregister()
	Origin.bind_world(null)
	Origin.shift_to(0.0, 0.0, 0.0)
	Session.view().set_look(ViewState.ENGINEERING)


func _click(at: Vector2, index := MOUSE_BUTTON_LEFT) -> void:
	var motion := InputEventMouseMotion.new()
	motion.position = at
	motion.global_position = at
	get_tree().root.push_input(motion)
	for pressed: bool in [true, false]:
		var button := InputEventMouseButton.new()
		button.button_index = index
		button.pressed = pressed
		button.position = at
		button.global_position = at
		get_tree().root.push_input(button)


func _key(code: Key, shift := false) -> void:
	var key := InputEventKey.new()
	key.keycode = code
	key.shift_pressed = shift
	key.pressed = true
	get_tree().root.push_input(key)


func test_at_the_table_the_view_takes_no_design_input_and_says_why() -> void:
	_session.rig().set_mode(XrRig.Mode.WALK)
	_click(_AT)
	assert_int(_in_view.presses).is_equal(1)
	assert_int(_ring.presses).is_equal(1)
	assert_int(_session.mirror().mouse_filter).is_equal(Control.MOUSE_FILTER_IGNORE)
	assert_array(_said).is_empty()
	_session.rig().set_mode(XrRig.Mode.TABLE)
	await get_tree().process_frame
	# What lies over the view takes the pointer's moves: no tool shows a ghost of what it would do.
	assert_int(_session.mirror().mouse_filter).is_equal(Control.MOUSE_FILTER_STOP)
	_click(_AT)
	_click(_AT, MOUSE_BUTTON_RIGHT)
	_key(KEY_F10, true)
	assert_int(_in_view.presses).is_equal(1)
	assert_int(_in_view.releases).is_equal(1)
	assert_int(_ring.presses).is_equal(1)
	assert_int(_ring.releases).is_equal(1)
	assert_int(_ring.keys).is_equal(0)
	assert_array(_said).has_size(3)
	assert_str(_said[0]).is_equal(XrTableGuard.reason()).is_not_empty()
	# A panel over the view, and any other key.
	_click(_ON_PANEL)
	assert_int(_pressed).is_equal(1)
	_key(KEY_ESCAPE)
	assert_int(_ring.keys).is_equal(1)
	assert_array(_said).has_size(3)


## A handle held when the model comes on the table: every tool is told to end what it does. With no button down nobody loses their tool.
func test_a_press_in_progress_ends_when_the_table_comes() -> void:
	var ended := [0]
	var count := func(_owner: Object) -> void: ended[0] += 1
	EventBus.tool_started.connect(count)
	_session.rig().set_mode(XrRig.Mode.TABLE)
	_session.rig().set_mode(XrRig.Mode.WALK)
	assert_int(ended[0]).is_equal(0)
	var button := InputEventMouseButton.new()
	button.button_index = MOUSE_BUTTON_LEFT
	button.pressed = true
	button.position = _AT
	get_tree().root.push_input(button)
	_session.rig().set_mode(XrRig.Mode.TABLE)
	assert_int(ended[0]).is_equal(1)
	button = button.duplicate()
	button.pressed = false
	get_tree().root.push_input(button)
	_session.rig().set_mode(XrRig.Mode.WALK)
	_session.rig().set_mode(XrRig.Mode.TABLE)
	assert_int(ended[0]).is_equal(1)
	EventBus.tool_started.disconnect(count)


func test_off_the_table_the_view_works_again() -> void:
	_session.rig().set_mode(XrRig.Mode.TABLE)
	_click(_AT)
	assert_int(_in_view.presses).is_equal(0)
	_session.rig().set_mode(XrRig.Mode.WALK)
	_click(_AT)
	assert_int(_in_view.presses).is_equal(1)
	_session.rig().set_mode(XrRig.Mode.TABLE)
	_session.leave()
	assert_bool(_guard.is_on()).is_false()
	_click(_AT)
	assert_int(_in_view.presses).is_equal(2)
	assert_array(_said).has_size(1)


## The runtime ended VR at the table and it goes on there: the view is guarded again.
func test_a_vr_that_goes_on_at_the_table_is_guarded_again() -> void:
	_session.rig().set_mode(XrRig.Mode.TABLE)
	_session._leave(true)
	_click(_AT)
	assert_int(_in_view.presses).is_equal(1)
	assert_bool(_session.enter()).is_true()
	_session.rig().set_process(false)
	_session.rig().advance(1.0 / 90.0)
	assert_int(_session.rig().mode).is_equal(XrRig.Mode.TABLE)
	await get_tree().process_frame
	_click(_AT)
	assert_int(_in_view.presses).is_equal(1)
	assert_array(_said).has_size(1)
