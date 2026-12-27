class_name VehicleShowcase
extends RefCounted
## The vehicle pictures of T-276: a shot's `vehicle` block draws the scenario's run with another set of the built-in catalogue and stands the free
## camera beside one of its cars. The set is made and bound by the calls the app itself uses, so it is posed by the playback as a run's own train is.

const _SLAB_NODE := "VehicleShowcaseRoad"
## A road vehicle is shown beside the track, on a plain slab as wide as a street.
const _ROAD_ASIDE_M := 11.0


## Puts the catalogue set `key` on the bound run. Returns the problem as a text, empty when there is none.
static func put_on(main: Node, key: String) -> String:
	var dto: Variant = await Session.create_trainset(key, 1, "")
	if not dto is Dictionary:
		return "the set '%s' could not be made" % key
	var playback: PlaybackController = main.call("playback")
	main.call("_bind_run", playback.get("_table"), playback.run_table(), dto)
	return ""


## Stands the camera `distance_m` from the front of car `car`, `side_deg` off the way it looks and `height_m` over the rails, looking at the point
## `aim_back_m` behind that front and `aim_up_m` over the rails.
static func aim(main: Node, block: Dictionary, rig: OrbitCamera) -> void:
	var train: TrainsetNode = main.get("_trainset_node")
	var car := train.car(clampi(int(block["car"]), 0, train.car_count() - 1))
	train.position = Vector3.ZERO
	if int(block["livery"]) >= 0:
		for i in train.car_count():
			train.car(i).repaint(VehicleLivery.KEYS[int(block["livery"])])
	var old := train.get_node_or_null(_SLAB_NODE)
	if old != null:
		old.free()
	if VehicleLook.of(car.spec()) in VehicleLook.ROAD:
		_put_beside_the_track(train, car)
	var pose := car.body().global_transform
	var ahead := -pose.basis.z
	var front := pose.origin + ahead * car.length() * 0.5
	var away := ahead.rotated(Vector3.UP, -deg_to_rad(float(block["side_deg"])))
	var eye := front + away * float(block["distance_m"]) + Vector3.UP * float(block["height_m"])
	var target := front - ahead * float(block["aim_back_m"]) + Vector3.UP * float(block["aim_up_m"])
	rig.look_from(Origin.render_to_base(eye), target - eye)


static func _put_beside_the_track(train: TrainsetNode, car: Car) -> void:
	var pose := car.body().transform
	train.position = pose.basis.x * _ROAD_ASIDE_M + Vector3.UP * 0.6
	var slab := MeshInstance3D.new()
	slab.name = _SLAB_NODE
	var mesh := BoxMesh.new()
	mesh.size = Vector3(7.5, 1.6, 90.0)
	var material := StandardMaterial3D.new()
	material.albedo_color = Color(0.23, 0.23, 0.24)
	material.roughness = 0.95
	mesh.material = material
	slab.mesh = mesh
	train.add_child(slab)
	slab.transform = pose * Transform3D(Basis.IDENTITY, Vector3(1.2, -0.8, 0.0))
