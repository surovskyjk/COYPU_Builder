extends GdUnitTestSuite
## The presentation look's procedural materials (T-234, ADR 0025 §3): every built-in material name maps to a family or is
## on the explicit fallback list, a family gives a shader material, and a fallback name keeps its engineering material.

## The built-in catalogues' material names: the context keys (ContextMaterials and TreeModels), the track surfaces
## (TrackMaterials and the track mesh), and the catalogue items' materials (backend, design/placement/catalogue).
const CONTEXT_NAMES := ["building_wall", "building_roof", "canopy", "canopy_edge", "water", "watercourse",
		"tree_broadleaf", "tree_conifer", "shrub"]
const TRACK_NAMES := ["rail_left", "rail_right", "ballast", "sleeper"]
const CATALOGUE_NAMES := ["steel", "concrete", "wood", "signal_head", "rubber", "insulator", "foliage", "copper",
		"barrier", "bark"]
const EXPLICIT_FALLBACK := ["rubber", "insulator", "tree_broadleaf", "tree_conifer"]
const FAMILIES := ["ballast", "concrete", "steel", "asphalt", "grass", "gravel", "water", "timber", "rail_steel"]


func test_every_built_in_material_name_maps_to_a_family_or_is_on_the_fallback_list() -> void:
	for name: String in CONTEXT_NAMES + TRACK_NAMES + CATALOGUE_NAMES:
		var family := PresentationMaterials.family_of(name)
		if family.is_empty():
			assert_that(EXPLICIT_FALLBACK.has(name)).override_failure_message("%s has no family" % name).is_true()
		else:
			assert_that(FAMILIES.has(String(family))).override_failure_message("%s maps to %s" % [name, family]).is_true()


func test_the_nine_families_are_listed_in_their_shader_index_order() -> void:
	var names := PresentationMaterials.families()
	assert_that(names.size()).is_equal(FAMILIES.size())
	for index in names.size():
		assert_that(PresentationMaterials.index_of(names[index])).is_equal(index)
		assert_that(FAMILIES.has(String(names[index]))).is_true()


func test_a_family_name_gives_a_shader_material_that_carries_its_index() -> void:
	var steel := PresentationMaterials.for_name("steel")
	assert_that(steel is ShaderMaterial).is_true()
	assert_that((steel as ShaderMaterial).get_shader_parameter("family")).is_equal(PresentationMaterials.index_of(&"steel"))
	assert_that(PresentationMaterials.for_name("rail_left") is ShaderMaterial).is_true()


func test_the_same_family_gives_the_same_material_instance() -> void:
	assert_that(PresentationMaterials.for_name("ballast")).is_same(PresentationMaterials.for_name("ballast"))


func test_a_fallback_name_keeps_its_engineering_material() -> void:
	assert_that(PresentationMaterials.for_name("rubber")).is_null()
	assert_that(PresentationMaterials.for_name("tree_conifer")).is_null()
	assert_that(PresentationMaterials.for_name("not_a_material")).is_null()


func test_the_water_family_is_mapped_for_both_water_keys() -> void:
	assert_that(PresentationMaterials.family_of("water")).is_equal(&"water")
	assert_that(PresentationMaterials.family_of("watercourse")).is_equal(&"water")


## T-245, criterion 5: the material keys of the IFC context models (`coypu_io_mesh.models.FAMILIES`, one per class family) each resolve to
## a procedural family in presentation, as the other context keys do. The backend's test_presentation_materials checks this list against
## FAMILIES.
const MODEL_FAMILY_KEYS := ["ifc_wall", "ifc_slab", "ifc_column", "ifc_railing", "ifc_geographic", "ifc_other"]


func test_every_ifc_model_family_resolves_to_a_procedural_family() -> void:
	assert_array(ContextMaterials.MODEL_COLOURS.keys()).contains_exactly_in_any_order(MODEL_FAMILY_KEYS)
	for key: String in MODEL_FAMILY_KEYS:
		var family := PresentationMaterials.family_of(key)
		assert_bool(FAMILIES.has(String(family))).override_failure_message("%s maps to '%s'" % [key, family]).is_true()
		assert_object(PresentationMaterials.for_name(key)).override_failure_message(key).is_not_null()
