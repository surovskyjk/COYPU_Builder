extends GdUnitTestSuite
## A design started from PIs, from a template or from a CSV has no imported alignment: its `source_alignment_id` arrives as null
## (`AlignmentSummary`). The editors that look for the design of the selection read past such a design to the one derived from the
## selected import (seen in the T-204 capture as a script error in the ribbon refresh).

const IMPORT := "import-1"
const PLAIN := "design-plain"
const DERIVED := "design-derived"

var _saved_alignments: Array[Dictionary] = []
var _saved_kind := SelectionState.KIND_NONE
var _saved_id := ""


func before_test() -> void:
	_saved_alignments = Session._alignments.duplicate()
	_saved_kind = Session.selection().kind()
	_saved_id = Session.selection().id()
	var alignments: Array[Dictionary] = [
		{"alignment_id": IMPORT, "name": "Import", "mode": "heavy_rail", "design": false, "source_alignment_id": null},
		{"alignment_id": PLAIN, "name": "Plain", "mode": "heavy_rail", "design": true, "source_alignment_id": null},
		{"alignment_id": DERIVED, "name": "Derived", "mode": "heavy_rail", "design": true, "source_alignment_id": IMPORT},
	]
	Session._alignments = alignments


func after_test() -> void:
	Session._alignments = _saved_alignments
	Session.selection().select(_saved_kind, _saved_id)


func _world() -> SubViewport:
	var world := SubViewport.new()
	add_child(world)
	auto_free(world)
	return world


func test_the_alignment_editor_finds_the_design_of_a_selected_import_past_a_design_with_no_source() -> void:
	var editor := AlignmentEditor.new()
	add_child(editor)
	auto_free(editor)
	editor.setup(null, _world(), null)
	Session.selection().select(SelectionState.KIND_ALIGNMENT, IMPORT)
	assert_str(editor._selected_design_id()).is_equal(DERIVED)
	Session.selection().select(SelectionState.KIND_ALIGNMENT, PLAIN)
	assert_str(editor._selected_design_id()).is_equal(PLAIN)


func test_the_corridor_editor_targets_the_design_of_a_selected_import_past_a_design_with_no_source() -> void:
	Session.selection().select(SelectionState.KIND_ALIGNMENT, IMPORT)
	assert_str(CorridorEditor.target_design()).is_equal(DERIVED)
	Session.selection().select(SelectionState.KIND_ALIGNMENT, PLAIN)
	assert_str(CorridorEditor.target_design()).is_equal(PLAIN)


func test_the_structure_editor_targets_the_design_of_a_selected_import_past_a_design_with_no_source() -> void:
	var editor := StructureEditor.new()
	add_child(editor)
	auto_free(editor)
	editor.setup(null, _world(), null)
	Session.selection().select(SelectionState.KIND_ALIGNMENT, IMPORT)
	assert_str(editor.target_design()).is_equal(DERIVED)
	Session.selection().select(SelectionState.KIND_ALIGNMENT, PLAIN)
	assert_str(editor.target_design()).is_equal(PLAIN)
