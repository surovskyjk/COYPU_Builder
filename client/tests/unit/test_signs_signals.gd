extends GdUnitTestSuite
## Signs and signals on the client (T-281): the library's groups and its search without accents, a thumbnail framed on the face, the
## Inspector's list of a parameter's texts, and the main signals that follow the train while a run plays.

const SIGNAL := "a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1"
const BOARD := "b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2"
const BENCH := "c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3"
const ORIGIN := [512.0, 0.0, -512.0]

var _groups: Array = []
var _objects: Array = []
var _rows := PackedFloat32Array()
var _fetched: Array[String] = []
var _sent: Array = []


func before_test() -> void:
	_groups.clear()
	_objects.clear()
	_rows = PackedFloat32Array()
	_fetched.clear()
	_sent.clear()


func after_test() -> void:
	Session.selection().clear()
	Origin.shift_to(0.0, 0.0, 0.0)


func _reply(result: Dictionary, blobs: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.blobs = blobs
	envelope.error = {}
	return envelope


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	await get_tree().process_frame
	match method:
		"object.list":
			return _reply({"objects": _objects.duplicate(true), "generators": []})
		"object.instances":
			return _reply({"revision": 1, "groups": _groups.duplicate(true)}, {"transforms": _rows})
		"object.mesh":
			_fetched.append(String(params["key"]))
			return _mesh_reply()
	_sent.append([method, params])
	return _reply({})


## A post in grey, 4 m high, and a head in front of it with a lamp: x forward, y left, z up, as an item's mesh is.
func _mesh_reply() -> IpcEnvelope:
	var positions := PackedVector3Array([
		Vector3(0, -0.05, 0), Vector3(0, 0.05, 0), Vector3(0, 0, 4.0),
		Vector3(-0.1, -0.3, 3.0), Vector3(-0.1, 0.3, 3.0), Vector3(-0.1, 0.0, 3.8),
		Vector3(-0.2, -0.05, 3.2), Vector3(-0.2, 0.05, 3.2), Vector3(-0.2, 0.0, 3.3),
	])
	var normals := PackedVector3Array()
	normals.resize(9)
	normals.fill(Vector3.LEFT)
	return _reply({"key": "k", "item": "i", "vertex_count": 9, "index_count": 9, "materials": ["paint_grey", "signal_head", "lamp_red"]},
		{"positions": positions, "normals": normals, "indices": PackedInt32Array([0, 1, 2, 3, 4, 5, 6, 7, 8]),
		"material": PackedByteArray([0, 0, 1, 0, 2, 0])})


func _entries() -> Array:
	return [
		{"name": "signal", "kind": "equipment", "group": "signals", "sha256": SIGNAL, "keywords": ["návěstidlo", "main signal"]},
		{"name": "board", "kind": "equipment", "group": "signs", "sha256": BOARD, "keywords": ["rychlostník"]},
		{"name": "bench", "kind": "furniture", "group": "", "sha256": BENCH, "keywords": []},
	]


func test_the_signs_and_the_signals_are_groups_of_the_library() -> void:
	var catalogue := LibraryCatalogue.new(UserSettings.new())
	catalogue.set_entries(_entries())
	assert_array(Array(catalogue.groups())).is_equal(["signals", "signs"])
	catalogue.set_group("signs")
	assert_array(catalogue.filtered().map(func(entry: Dictionary) -> String: return entry["name"])).contains_exactly(["board"])


## Mutant "the words are not folded": "navestidlo" finds nothing.
func test_the_search_finds_a_czech_name_with_and_without_its_accents() -> void:
	var catalogue := LibraryCatalogue.new(UserSettings.new())
	catalogue.set_entries(_entries())
	for words: String in ["navestidlo", "NÁVĚSTIDLO", "main signal"]:
		catalogue.set_search(words)
		assert_array(catalogue.filtered().map(func(entry: Dictionary) -> String: return entry["name"])).contains_exactly(["signal"])
	catalogue.set_search("rychlostnik")
	assert_array(catalogue.filtered().map(func(entry: Dictionary) -> String: return entry["name"])).contains_exactly(["board"])


func test_a_thumbnail_is_framed_on_the_signal_s_head() -> void:
	var mesh := ObjectMeshes.new().build(_mesh_reply())
	assert_str(mesh.surface_get_name(1)).is_equal("signal_head")
	var box: AABB = LibraryThumbnails.face_box(mesh)
	assert_vector(box.position).is_equal_approx(Vector3(-0.1, -0.3, 3.0), Vector3.ONE * 1e-4)
	assert_vector(box.size).is_equal_approx(Vector3(0.0, 0.6, 0.8), Vector3.ONE * 1e-4)


func test_a_parameter_with_choices_offers_them_and_a_choice_is_one_command() -> void:
	var section: ObjectInspectorSection = auto_free(ObjectInspectorSection.new())
	add_child(section)
	section.bind(Callable(self, "_fake"))
	var entry := {"name": "signal", "sha256": SIGNAL, "parameters": [
		{"name": "height", "dimension": "length", "default": 4.0},
		{"name": "aspect", "dimension": "text", "default": "stop", "text": "stop", "max_length": 24, "choices": ["stop", "clear"]},
		{"name": "label", "dimension": "text", "default": "", "text": "", "max_length": 8, "choices": []},
	]}
	section.show_object({"id": "o1", "ref": SIGNAL, "placement": {"kind": "world", "e": 0.0, "n": 0.0, "h": 0.0}, "parameters": {}}, entry)
	assert_object(section.choices_of("parameter.label")).is_null()
	# The texts stand before the sizes.
	assert_int(section.field("parameter.aspect").get_parent().get_parent().get_index()).is_less(section.field("parameter.height").get_parent().get_parent().get_index())
	var list := section.choices_of("parameter.aspect")
	assert_int(list.get_popup().item_count).is_equal(2)
	assert_str(list.text).is_equal("stop")
	list.get_popup().index_pressed.emit(1)
	await get_tree().process_frame
	await get_tree().process_frame
	assert_int(_sent.size()).is_equal(1)
	assert_str(_sent[0][0]).is_equal("object.set")
	assert_str(_sent[0][1]["parameters"]["aspect"]).is_equal("clear")
	assert_str(section.field("parameter.aspect").text).is_equal("clear")


## Three main signals at stations 100, 500 and 900 of "al", one that faces the other way at 300, and one board without aspects.
func _place_signals() -> void:
	var ids: Array = []
	for spec: Array in [["s100", 100.0, 0.0], ["s500", 500.0, 0.0], ["s900", 900.0, 0.0], ["back", 300.0, PI]]:
		ids.append(spec[0])
		_objects.append({"id": spec[0], "ref": SIGNAL, "flags": [], "parameters": {}, "name": spec[0],
			"placement": {"kind": "lrs", "alignment_id": "al", "s": spec[1], "t": 3.0, "h": 0.0, "heading_offset": spec[2]}})
		_rows.append_array(PackedFloat32Array([1.0, 0.0, 0.0, spec[1] / 10.0, 0.0, 1.0, 0.0, 2.0, 0.0, 0.0, 1.0, 5.0]))
	_groups.append({"mesh_key": "own", "tile": [1, -1], "origin": ORIGIN, "first": 0, "count": 4, "object_ids": ids,
		"aspect_keys": {"stop": "own", "clear": "green", "caution": "yellow"}})
	_objects.append({"id": "board", "ref": BOARD, "flags": [], "parameters": {}, "name": "board",
		"placement": {"kind": "lrs", "alignment_id": "al", "s": 200.0, "t": 3.0, "h": 0.0, "heading_offset": 0.0}})
	_rows.append_array(PackedFloat32Array([1.0, 0.0, 0.0, 20.0, 0.0, 1.0, 0.0, 2.0, 0.0, 0.0, 1.0, 5.0]))
	_groups.append({"mesh_key": "board", "tile": [1, -1], "origin": ORIGIN, "first": 4, "count": 1, "object_ids": ["board"], "aspect_keys": {}})


func _signals(layers: LayerState) -> Array:
	_place_signals()
	var meshes := ObjectMeshes.new(Callable(self, "_fake"))
	var layer: ObjectLayer = auto_free(ObjectLayer.new())
	add_child(layer)
	layer.setup(Callable(self, "_fake"), meshes, func(_ref: String) -> String: return "equipment", layers)
	var signals: PlaybackSignals = auto_free(PlaybackSignals.new())
	add_child(signals)
	signals.setup(layer, meshes, layers, Callable())
	await layer.refresh()
	return [layer, signals]


## Mutant "every signal ahead and behind shows the same": the signal at 100 is no longer at stop.
func test_the_signals_behind_the_train_show_stop_and_those_ahead_show_clear() -> void:
	var made: Array = await _signals(LayerState.new())
	var signals: PlaybackSignals = made[1]
	signals.show_train("al", 500.0, 1)
	assert_str(signals.shown_aspect("s100")).is_equal("stop")
	assert_str(signals.shown_aspect("s500")).is_equal("stop")
	assert_str(signals.shown_aspect("s900")).is_equal("clear")
	assert_str(signals.shown_aspect("back")).is_equal("")
	assert_str(signals.shown_aspect("board")).is_equal("")
	# A train that runs against the stations: the signal that faces it is the turned one, still ahead at 500 and passed at 250.
	signals.show_train("al", 500.0, -1)
	assert_str(signals.shown_aspect("back")).is_equal("clear")
	assert_str(signals.shown_aspect("s100")).is_equal("")
	signals.show_train("al", 250.0, -1)
	assert_str(signals.shown_aspect("back")).is_equal("stop")
	# The selected signal keeps the aspect the user gives it.
	signals.show_train("al", 500.0, 1)
	Session.selection().select(SelectionState.KIND_OBJECT, "s900")
	signals.show_train("al", 500.0, 1)
	assert_str(signals.shown_aspect("s900")).is_equal("")
	assert_str(signals.shown_aspect("s100")).is_equal("stop")
	signals.show_train("another", 500.0, 1)
	assert_str(signals.shown_aspect("s100")).is_equal("")


## Whether `node` is the MultiMesh that draws the one signal at station 900 in place of its own group's node.
func _is_green(node: Node, own: Node) -> bool:
	if node == own or node.is_queued_for_deletion() or not node is MultiMeshInstance3D:
		return false
	var multimesh := (node as MultiMeshInstance3D).multimesh
	return multimesh.instance_count == 1 and ObjectMeshes.transform_of(multimesh.buffer, 0).origin.is_equal_approx(Vector3(90.0, 2.0, 5.0))


func test_a_signal_with_another_aspect_is_drawn_once_and_the_nodes_change_only_with_an_aspect() -> void:
	Origin.shift_to(512.0, 0.0, -512.0)
	var made: Array = await _signals(LayerState.new())
	var layer: ObjectLayer = made[0]
	var signals: PlaybackSignals = made[1]
	signals.show_train("al", 500.0, 1)
	for frame in 10:
		await get_tree().process_frame
	var own: MultiMeshInstance3D = layer.groups().filter(func(group: Dictionary) -> bool: return group["mesh_key"] == "own")[0]["node"]
	assert_float(ObjectMeshes.transform_of(own.multimesh.buffer, 2).basis.determinant()).is_equal(0.0)
	assert_float(ObjectMeshes.transform_of(own.multimesh.buffer, 0).basis.determinant()).is_equal_approx(1.0, 1e-6)
	var greens := layer.kind_root("equipment").get_children().filter(func(node: Node) -> bool: return _is_green(node, own))
	assert_int(greens.size()).is_equal(1)
	assert_vector((greens[0] as Node3D).position).is_equal_approx(Origin.local_of(PackedFloat64Array(ORIGIN)), Vector3.ONE * 1e-4)
	var before := signals.redraw_count()
	for step in 20:
		signals.show_train("al", 510.0 + step, 1)
	assert_int(signals.redraw_count()).is_equal(before)
	# Back at rest every signal is drawn by its own group again.
	signals.show_train("", 0.0, 1)
	assert_float(ObjectMeshes.transform_of(own.multimesh.buffer, 2).basis.determinant()).is_equal_approx(1.0, 1e-6)


func test_the_switch_in_the_layers_panel_gives_the_signals_their_own_aspect() -> void:
	var layers := LayerState.new()
	var made: Array = await _signals(layers)
	var signals: PlaybackSignals = made[1]
	assert_bool(layers.layers().any(func(held: Dictionary) -> bool: return held["layer_id"] == PlaybackSignals.LAYER_ID)).is_true()
	assert_str(LayersPanel.layer_title(PlaybackSignals.LAYER_ID, "")).is_equal("Signals follow the train")
	signals.show_train("al", 500.0, 1)
	assert_str(signals.shown_aspect("s900")).is_equal("clear")
	layers.set_visible(PlaybackSignals.LAYER_ID, false)
	assert_str(signals.shown_aspect("s900")).is_equal("")
	signals.show_train("al", 500.0, 1)
	assert_str(signals.shown_aspect("s900")).is_equal("")
