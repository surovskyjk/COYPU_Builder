extends GdUnitTestSuite
## The volume of each drawn sleeper (T-322). The backend deducts a sleeper's space from the ballast by the body it takes for the drawn
## one (`coypu_design.quantities.sleeper_space`); its `test_measuring_rules.py` holds the same numbers.

const VOLUMES := {
	"concrete_mono": 0.14859, "concrete_twin": 0.10839, "timber": 0.10963, "steel_trough": 0.05373, "steel_y": 0.07123, "slab_block": 0.06672,
}
const SIZES := {  # length, width, height, spacing
	"concrete_mono": [2.6, 0.3, 0.22, 0.6], "concrete_twin": [2.4, 0.3, 0.22, 0.6], "timber": [2.6, 0.26, 0.16, 0.6],
	"steel_trough": [2.5, 0.26, 0.1, 0.6], "steel_y": [2.4, 0.6, 0.1, 1.2], "slab_block": [2.3, 0.3, 0.15, 0.65],
}
## The foot of the bar between a twin sleeper's blocks, and the half width it has at most.
const BAR_FOOT_M := -0.07
const BAR_HALF_M := 0.0301


## The volume under every face that looks up, down to the foot: a body stands on its foot, which is not drawn.
func _volume(sleeper: String) -> float:
	var size: Array = SIZES[sleeper]
	var track := TrackRange.from_wire({"sleeper_type": sleeper, "sleeper_length_m": size[0], "sleeper_width_m": size[1],
			"sleeper_height_m": size[2], "spacing_m": size[3], "rail_centre_m": 0.7535})
	var mesh := SleeperMeshes.parts_of(track).mesh()
	var total := 0.0
	for surface in mesh.get_surface_count():
		var points := mesh.surface_get_arrays(surface)[Mesh.ARRAY_VERTEX] as PackedVector3Array
		var normals := mesh.surface_get_arrays(surface)[Mesh.ARRAY_NORMAL] as PackedVector3Array
		var indices: Variant = mesh.surface_get_arrays(surface)[Mesh.ARRAY_INDEX]
		var order: PackedInt32Array = indices if indices != null else PackedInt32Array(range(points.size()))
		for i in range(0, order.size(), 3):
			var a := points[order[i]]
			var b := points[order[i + 1]]
			var c := points[order[i + 2]]
			if normals[order[i]].y <= 0.0:
				continue
			var foot := -track.height_m
			if maxf(absf(a.z), maxf(absf(b.z), absf(c.z))) < BAR_HALF_M:
				foot = BAR_FOOT_M
			var flat := absf((b.x - a.x) * (c.z - a.z) - (c.x - a.x) * (b.z - a.z)) / 2.0
			total += flat * ((a.y + b.y + c.y) / 3.0 - foot)
	return total


func test_each_drawn_sleeper_has_the_volume_the_backend_deducts() -> void:
	for sleeper: String in VOLUMES:
		var found := _volume(sleeper)
		assert_float(found).override_failure_message("%s has %.5f m³" % [sleeper, found]).is_equal_approx(float(VOLUMES[sleeper]), 0.0005)
