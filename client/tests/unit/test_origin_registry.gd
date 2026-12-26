extends GdUnitTestSuite
## The placement registry of the floating origin (T-233, contract 3.4 and 3.5, acceptance criterion 2): place and unplace, the identity
## of the parents up to the world node, a node that leaves the tree, and the re-placement of 2 000 nodes within 2 ms.

const NODE_COUNT := 2000
const SAMPLES := 15
const RE_PLACE_BUDGET_MS := 2.0

var _world: Node3D
var _baseline := 0


func before_test() -> void:
	_world = auto_free(Node3D.new())
	add_child(_world)
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)
	Origin.bind_world(_world)
	_baseline = Origin.registered_count()


func after_test() -> void:
	Origin.bind_world(null)
	Origin.shift_to(0.0, 0.0, 0.0)


func _node_under(parent: Node) -> Node3D:
	var node := Node3D.new()
	parent.add_child(node)
	return node


func test_place_sets_the_position_to_the_anchor_less_the_render_origin_and_keeps_the_basis() -> void:
	Origin.shift_to(1000.0, 2.0, -1000.0)
	var node := _node_under(_world)
	node.basis = Basis.IDENTITY.rotated(Vector3.UP, 0.4).scaled(Vector3(2.0, 2.0, 2.0))
	var basis := node.basis
	Origin.place(node, PackedFloat64Array([1500.25, 2.5, -1200.75]))
	assert_vector(node.position).is_equal_approx(Vector3(500.25, 0.5, -200.75), Vector3(1e-4, 1e-4, 1e-4))
	assert_vector(node.basis.x).is_equal_approx(basis.x, Vector3(1e-6, 1e-6, 1e-6))
	assert_vector(node.basis.z).is_equal_approx(basis.z, Vector3(1e-6, 1e-6, 1e-6))
	assert_bool(Origin.is_placed(node)).is_true()


func test_placing_again_updates_the_anchor_and_the_position() -> void:
	var node := _node_under(_world)
	Origin.place(node, PackedFloat64Array([10.0, 0.0, 0.0]))
	Origin.place(node, PackedFloat64Array([30.0, 0.0, -4.0]))
	assert_vector(node.position).is_equal_approx(Vector3(30.0, 0.0, -4.0), Vector3(1e-6, 1e-6, 1e-6))
	assert_int(Origin.registered_count()).is_equal(_baseline + 1)


func test_a_shift_re_places_every_registered_node_and_emits_once() -> void:
	var node := _node_under(_world)
	var other := _node_under(_world)
	Origin.place(node, PackedFloat64Array([1500.25, 2.0, -1500.75]))
	Origin.place(other, PackedFloat64Array([-40.0, 1.0, 12.0]))
	var deltas: Array = []
	var record := func(delta: Vector3) -> void: deltas.append(delta)
	Origin.origin_shifted.connect(record)
	Origin.shift_to(1500.4, 0.0, -1500.6)
	Origin.origin_shifted.disconnect(record)
	assert_int(deltas.size()).is_equal(1)
	assert_vector(deltas[0]).is_equal(Vector3(1500.0, 0.0, -1501.0))
	assert_vector(node.position).is_equal_approx(Vector3(0.25, 2.0, 0.25), Vector3(1e-4, 1e-4, 1e-4))
	assert_vector(other.position).is_equal_approx(Vector3(-1540.0, 1.0, 1513.0), Vector3(1e-4, 1e-4, 1e-4))


func test_a_node_that_leaves_the_tree_is_removed_from_the_registry() -> void:
	var node := _node_under(_world)
	Origin.place(node, PackedFloat64Array([5.0, 0.0, 5.0]))
	assert_bool(Origin.is_placed(node)).is_true()
	_world.remove_child(node)
	assert_bool(Origin.is_placed(node)).is_false()
	assert_int(Origin.registered_count()).is_equal(_baseline)
	node.free()


func test_a_freed_node_is_gone_from_the_registry() -> void:
	var kept := _node_under(_world)
	var freed := _node_under(_world)
	Origin.place(kept, PackedFloat64Array([1.0, 0.0, 1.0]))
	Origin.place(freed, PackedFloat64Array([2.0, 0.0, 2.0]))
	assert_int(Origin.registered_count()).is_equal(_baseline + 2)
	freed.free()
	assert_int(Origin.registered_count()).is_equal(_baseline + 1)
	assert_bool(Origin.is_placed(kept)).is_true()


func test_a_queued_node_is_dropped_from_the_registry_once_it_is_freed() -> void:
	var queued := _node_under(_world)
	Origin.place(queued, PackedFloat64Array([3.0, 0.0, 3.0]))
	assert_int(Origin.registered_count()).is_equal(_baseline + 1)
	queued.queue_free()
	await get_tree().process_frame
	assert_int(Origin.registered_count()).is_equal(_baseline)


func after() -> void:
	assert_int(Origin.registered_count()).append_failure_message(
		"the full run left %d registered nodes behind: a test that places nodes must free them (see the leftovers printed above)" % Origin.registered_count()
	).is_equal(0)


func test_unplace_removes_a_node_and_leaves_its_position() -> void:
	var node := _node_under(_world)
	Origin.place(node, PackedFloat64Array([7.0, 0.0, 0.0]))
	var placed := node.position
	Origin.unplace(node)
	assert_bool(Origin.is_placed(node)).is_false()
	assert_vector(node.position).is_equal(placed)
	Origin.shift_to(3.0, 0.0, 0.0)
	assert_vector(node.position).is_equal(placed)


func test_the_chain_of_identity_parents_is_accepted() -> void:
	var middle := _node_under(_world)
	var node := _node_under(middle)
	assert_bool(Origin.chain_is_identity(node)).is_true()


func test_a_rotated_parent_breaks_the_chain() -> void:
	var middle := _node_under(_world)
	middle.rotation = Vector3(0.0, 0.3, 0.0)
	var node := _node_under(middle)
	assert_bool(Origin.chain_is_identity(node)).is_false()


## Criterion 2.4 in the real flow: a node placed before it has a parent is checked when it enters the tree, where its parents are known.
func test_a_node_placed_before_it_enters_the_tree_is_checked_when_it_enters() -> void:
	var checks := Origin.chain_checks()
	var node := Node3D.new()
	Origin.place(node, PackedFloat64Array([1.0, 0.0, 2.0]))
	assert_int(Origin.chain_checks()).append_failure_message("a node outside the tree has no parent to check").is_equal(checks)
	var middle := _node_under(_world)
	middle.add_child(node)
	assert_int(Origin.chain_checks()).append_failure_message("entering the tree did not check the parent chain").is_equal(checks + 1)
	assert_bool(Origin.is_placed(node)).is_true()


## A node already in the tree is checked by `place` itself.
func test_placing_a_node_already_in_the_tree_checks_its_chain_at_once() -> void:
	var checks := Origin.chain_checks()
	var node := _node_under(_node_under(_world))
	Origin.place(node, PackedFloat64Array([0.0, 0.0, 0.0]))
	assert_int(Origin.chain_checks()).is_equal(checks + 1)


func test_the_world_node_itself_may_be_transformed() -> void:
	_world.rotation = Vector3(0.0, 0.3, 0.0)
	var node := _node_under(_world)
	assert_bool(Origin.chain_is_identity(node)).is_true()


## A layer beside the world node may go along with it, and only with it (T-325): the table-top's layers.
func test_a_layer_beside_the_world_node_may_carry_only_its_transform() -> void:
	var view: Node3D = auto_free(Node3D.new())
	add_child(view)
	var world := _node_under(view)
	Origin.bind_world(world)
	var layer := _node_under(view)
	var node := _node_under(layer)
	assert_bool(Origin.chain_is_identity(node)).is_true()
	world.scale = Vector3.ONE * 0.002
	assert_bool(Origin.chain_is_identity(node)).is_true()
	layer.scale = Vector3.ONE * 0.003
	assert_bool(Origin.chain_is_identity(node)).is_false()
	layer.scale = world.scale
	assert_bool(Origin.chain_is_identity(node)).is_true()


func test_a_rotated_parent_above_the_world_node_is_not_checked() -> void:
	var outside: Node3D = auto_free(Node3D.new())
	outside.rotation = Vector3(0.0, 0.3, 0.0)
	add_child(outside)
	var world: Node3D = auto_free(Node3D.new())
	outside.add_child(world)
	Origin.bind_world(world)
	var node := _node_under(world)
	assert_bool(Origin.chain_is_identity(node)).is_true()


func test_re_placing_two_thousand_nodes_takes_within_two_milliseconds() -> void:
	var nodes: Array[Node3D] = []
	for index in NODE_COUNT:
		var node := _node_under(_world)
		Origin.place(node, PackedFloat64Array([float(index) * 0.5, 0.0, -float(index) * 0.25]))
		nodes.append(node)
	assert_int(Origin.registered_count()).is_equal(_baseline + NODE_COUNT)
	var times: Array = []
	for sample in SAMPLES:
		var target := 1000.0 if sample % 2 == 0 else 0.0
		var started := Time.get_ticks_usec()
		Origin.shift_to(target, 0.0, -target)
		times.append(float(Time.get_ticks_usec() - started) / 1000.0)
	TimingBudget.assert_within_budget(self, times, RE_PLACE_BUDGET_MS, "re-placing %d registered nodes" % NODE_COUNT)
	assert_vector(nodes[NODE_COUNT - 1].position).is_equal_approx(
		Vector3(float(NODE_COUNT - 1) * 0.5 - 1000.0, 0.0, -float(NODE_COUNT - 1) * 0.25 + 1000.0),
		Vector3(1e-3, 1e-3, 1e-3),
	)
