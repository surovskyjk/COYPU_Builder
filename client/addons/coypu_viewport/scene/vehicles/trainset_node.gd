class_name TrainsetNode
extends Node3D
## An ordered set of [Car]s assembled from a `TrainsetDTO` (T-122). [method build] only builds the tree --
## it assigns no world transforms, so every car sits at the scene origin until T-123 poses it frame by
## frame; assembly and posing are kept separate on purpose (see the task's Contract). Fetching the
## trainset itself (`Session.fetch_trainset`/`create_trainset`) happens once, before [method build] is
## called -- never from `_process` (ADR 0007).

var _trainset_id := ""
var _cars: Array[Car] = []
var _total_length_m := 0.0
var _name := ""


## `trainset` is a `TrainsetDTO` dictionary (`trainset_id`, `spec_key`, `name`, `mode`, `gauge_mm`,
## `coupling_gap_m`, `length_m`, `cars`). Cars are built front to back in `trainset["cars"]` order -- the
## same order the wire protocol already guarantees, so no re-sorting happens here. `gauge_mm` is not a
## `CarSpecDTO` field (see [CarMeshBuilder]'s header); it is folded into a copy of each per-car dictionary
## before [method Car.from_spec] so the bogie-frame mesh can be sized from it.
static func build(trainset: Dictionary) -> TrainsetNode:
	var node := TrainsetNode.new()
	node._trainset_id = str(trainset.get("trainset_id", ""))
	node._total_length_m = float(trainset.get("length_m", 0.0))

	var gauge_mm: float = float(trainset.get("gauge_mm", CarMeshBuilder.DEFAULT_GAUGE_MM))
	var car_specs: Array = trainset.get("cars", [])
	var gap := float(trainset.get("coupling_gap_m", 0.0))
	for i in car_specs.size():
		var car_spec: Dictionary = (car_specs[i] as Dictionary).duplicate()
		car_spec["gauge_mm"] = gauge_mm
		# What a car's look is judged by besides its own fields (T-276, see [VehicleLook]).
		car_spec["mode"] = str(trainset.get("mode", "heavy_rail"))
		car_spec["set_name"] = str(trainset.get("name", ""))
		car_spec["set_index"] = i
		car_spec["set_count"] = car_specs.size()
		car_spec["gap_m"] = gap
		var car := Car.from_spec(car_spec, i)
		node.add_child(car)
		if i > 0:
			node._cars[i - 1].set_follower(car)
		node._cars.append(car)
	node._name = str(trainset.get("name", ""))
	node.set_destination("")
	return node


func _enter_tree() -> void:
	EventBus.trainset_ready.connect(_on_trainset_ready)


func _exit_tree() -> void:
	EventBus.trainset_ready.disconnect(_on_trainset_ready)


## The train's livery may have changed, by a command or an undo: its cars are painted again, with no mesh made anew (T-310).
func _on_trainset_ready(id: String) -> void:
	var dto: Variant = Session.trainset(id) if id == _trainset_id else null
	if dto is Dictionary:
		var specs: Array = (dto as Dictionary).get("cars", [])
		for i in mini(specs.size(), _cars.size()):
			_cars[i].repaint(String((specs[i] as Dictionary).get("livery", "")))


## Writes the train's destination on its displays: `text`, or the train's name when it is empty.
func set_destination(text: String) -> void:
	for car in _cars:
		car.show_text(text if not text.is_empty() else _name)


func car_count() -> int:
	return _cars.size()


func car(i: int) -> Car:
	return _cars[i]


func trainset_id() -> String:
	return _trainset_id


func total_length() -> float:
	return _total_length_m
