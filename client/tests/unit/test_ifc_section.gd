extends GdUnitTestSuite
## The Inspector's IFC section (T-227, contract 4 and acceptance 6) against a stubbed backend: the effective class, type, source and
## GlobalId from `ifc.mapping`, the three sources, the searchable class list from `ifc.classes`, the type picker with its
## enumeration and USERDEFINED, Apply and Reset sending `entity.set_ifc` for every id of a multiple selection, a refusal shown in
## the section, and the refresh on a revision change.

const _CLASSES := [
	{"ifc_class": "IfcWall", "predefined_types": ["RETAININGWALL", "SOLIDWALL", "USERDEFINED", "NOTDEFINED"]},
	{"ifc_class": "IfcColumn", "predefined_types": ["COLUMN", "PIERSTEM", "STANDCOLUMN", "USERDEFINED", "NOTDEFINED"]},
	{"ifc_class": "IfcBuildingElementProxy", "predefined_types": ["ELEMENT", "USERDEFINED", "NOTDEFINED"]},
	{"ifc_class": "IfcSite", "predefined_types": null},
]
const _GID := "3vB2YO$MX4xv5uCqZZG05x"

var _sent: Array[Dictionary] = []
var _entries: Dictionary = {}
var _set_reply: IpcEnvelope


func before_test() -> void:
	_sent.clear()
	IfcSection.clear_class_cache()
	_set_reply = null
	_entries = {
		"o-1": {"id": "o-1", "ifc_class": "IfcColumn", "predefined_type": "STANDCOLUMN", "source": "override", "global_id": _GID},
		"o-2": {"id": "o-2", "ifc_class": "IfcColumn", "predefined_type": "COLUMN", "source": "item", "global_id": "0aB2YO$MX4xv5uCqZZG05x"},
		"o-3": {"id": "o-3", "ifc_class": "IfcBuildingElementProxy", "predefined_type": null, "source": "table", "global_id": "1aB2YO$MX4xv5uCqZZG05x"},
		"o-4": {"id": "o-4", "ifc_class": null, "predefined_type": null, "source": null, "global_id": "2aB2YO$MX4xv5uCqZZG05x"},
	}


func after_test() -> void:
	IfcSection.clear_class_cache()


func _envelope(type: String, result: Variant, error: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = type
	envelope.result = result
	envelope.error = error
	return envelope


func _stub(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	match method:
		"ifc.classes":
			return _envelope("res", {"classes": _CLASSES.duplicate(true)})
		"ifc.mapping":
			var found := []
			for entity_id: Variant in params["ids"]:
				found.append(_entries[String(entity_id)])
			return _envelope("res", {"entries": found})
		"entity.set_ifc":
			return _set_reply if _set_reply != null else _envelope("res", {"changed": (params["ids"] as Array).size()})
	return _envelope("err", {}, {"code": "E_BAD_PARAMS", "message": "no reply"})


func _section(ids: Array[String]) -> IfcSection:
	var section := IfcSection.new()
	section.requester = _stub
	add_child(section)
	auto_free(section)
	await section.show_entities(PackedStringArray(ids))
	return section


func _sent_of(method: String) -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	for entry in _sent:
		if entry["method"] == method:
			found.append(entry["params"])
	return found


func test_the_section_shows_the_three_sources() -> void:
	var override := await _section(["o-1"])
	assert_str(override.class_text()).is_equal("IfcColumn")
	assert_str(override.type_text()).is_equal("STANDCOLUMN")
	assert_str(override.source_label()).is_equal(IfcSection.source_text("override"))
	assert_str(override.global_id_text()).is_equal(_GID)
	assert_bool(override.reset_button().disabled).is_false()
	var item := await _section(["o-2"])
	assert_str(item.source_label()).is_equal(IfcSection.source_text("item"))
	assert_bool(item.reset_button().disabled).is_true()
	var table := await _section(["o-3"])
	assert_str(table.source_label()).is_equal(IfcSection.source_text("table"))
	assert_str(table.type_text()).is_equal(TranslationServer.translate("None"))
	var unmapped := await _section(["o-4"])
	assert_str(unmapped.source_label()).is_equal(IfcSection.source_text(null))
	var sources := [IfcSection.source_text("override"), IfcSection.source_text("item"), IfcSection.source_text("table"), IfcSection.source_text(null)]
	for index in sources.size():
		for other in range(index + 1, sources.size()):
			assert_str(String(sources[index])).is_not_equal(String(sources[other]))
	assert_dict(_sent_of("ifc.mapping")[0]).is_equal({"ids": ["o-1"]})
	assert_int(_sent_of("ifc.classes").size()).is_equal(1)


func test_the_copy_button_copies_the_global_id() -> void:
	var section := await _section(["o-1"])
	assert_bool(section.copy_button().disabled).is_false()
	assert_str(section.copy_global_id()).is_equal(_GID)


func test_the_class_list_is_searchable_and_the_type_picker_shows_the_enumeration() -> void:
	var section := await _section(["o-1"])
	assert_int(section.class_list().item_count).is_equal(_CLASSES.size())
	assert_str(section.chosen_class()).is_equal("IfcColumn")
	var picker := section.type_choice()
	assert_str(picker.get_item_text(picker.selected)).is_equal("STANDCOLUMN")
	section.search_field().text = "wall"
	section.search_field().text_changed.emit("wall")
	assert_int(section.class_list().item_count).is_equal(1)
	assert_str(section.class_list().get_item_text(0)).is_equal("IfcWall")
	section.choose_class("IfcWall")
	var types := PackedStringArray()
	for index in picker.item_count:
		types.append(String(picker.get_item_metadata(index)))
	assert_array(Array(types)).is_equal(["", "RETAININGWALL", "SOLIDWALL", "USERDEFINED", "NOTDEFINED"])
	# The section offers the enumeration only: no free-text field (F-4 of T-227).
	assert_array(_own_line_edits(section)).is_equal([section.search_field()])
	section.choose_class("IfcSite")
	assert_int(picker.item_count).is_equal(1)


## The LineEdits the section adds itself, without the internal children of Godot's own controls.
func _own_line_edits(node: Node) -> Array:
	var found: Array = []
	for child in node.get_children():
		if child is LineEdit:
			found.append(child)
		found.append_array(_own_line_edits(child))
	return found


func test_apply_sends_set_ifc_for_every_id_of_the_selection() -> void:
	var section := await _section(["o-1", "o-2", "o-3"])
	assert_str(section.class_text()).is_equal(TranslationServer.translate("Several classes"))
	section.choose_class("IfcWall", "RETAININGWALL")
	var reply: IpcEnvelope = await section.apply()
	assert_str(reply.type).is_equal("res")
	var sent := _sent_of("entity.set_ifc")
	assert_array(sent).has_size(1)
	assert_dict(sent[0]).is_equal({"ids": ["o-1", "o-2", "o-3"], "ifc_class": "IfcWall", "predefined_type": "RETAININGWALL"})
	assert_dict(_sent_of("ifc.mapping").back()).is_equal({"ids": ["o-1", "o-2", "o-3"]})


## USERDEFINED is an item of the enumeration like any other and is sent as itself; a type outside the enumeration (one the
## export writes as USERDEFINED) shows as USERDEFINED; no type sends null.
func test_apply_with_userdefined_sends_userdefined_and_without_a_type_sends_null() -> void:
	var section := await _section(["o-2", "o-3"])
	section.choose_class("IfcWall", "noise barrier")
	var picker := section.type_choice()
	assert_str(String(picker.get_item_metadata(picker.selected))).is_equal(IfcSection.USERDEFINED)
	await section.apply()
	section.choose_class("IfcWall")
	await section.apply()
	var sent := _sent_of("entity.set_ifc")
	assert_dict(sent[0]).is_equal({"ids": ["o-2", "o-3"], "ifc_class": "IfcWall", "predefined_type": "USERDEFINED"})
	assert_dict(sent[1]).is_equal({"ids": ["o-2", "o-3"], "ifc_class": "IfcWall", "predefined_type": null})
	assert_dict(IfcSection.apply_params(PackedStringArray(["a"]), "IfcWall", "USERDEFINED")).is_equal(
		{"ids": ["a"], "ifc_class": "IfcWall", "predefined_type": "USERDEFINED"})


func test_reset_clears_the_override_of_the_whole_selection() -> void:
	var section := await _section(["o-1", "o-2"])
	assert_bool(section.reset_button().disabled).is_false()
	await section.reset()
	assert_dict(_sent_of("entity.set_ifc")[0]).is_equal({"ids": ["o-1", "o-2"], "ifc_class": null, "predefined_type": null})


func test_a_refusal_is_shown_in_the_section_and_apply_without_a_class_sends_nothing() -> void:
	var section := await _section(["o-4"])
	await section.apply()
	assert_array(_sent_of("entity.set_ifc")).is_empty()
	assert_str(section.error_text()).is_equal(TranslationServer.translate("Choose a class first."))
	var error := {"code": "E_BAD_PARAMS", "key": "ifc.unknown_type", "args": {"predefined_type": "X", "ifc_class": "IfcWall"}, "message": "X is not a type of IfcWall"}
	_set_reply = _envelope("err", {}, error)
	section.choose_class("IfcWall", "X")
	await section.apply()
	assert_str(section.error_text()).is_equal(Messages.of_error(error))


func test_a_revision_change_reads_the_mapping_again() -> void:
	var section := await _section(["o-2"])
	var before := _sent_of("ifc.mapping").size()
	_entries["o-2"] = {"id": "o-2", "ifc_class": "IfcWall", "predefined_type": "SOLIDWALL", "source": "override", "global_id": "0aB2YO$MX4xv5uCqZZG05x"}
	Backend.document_changed.emit({"revision": 12, "changed": ["o-2"], "own": true})
	await await_millis(50)
	assert_int(_sent_of("ifc.mapping").size()).is_equal(before + 1)
	assert_str(section.class_text()).is_equal("IfcWall")
	assert_str(section.source_label()).is_equal(IfcSection.source_text("override"))
