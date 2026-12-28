"""The lazy feature map (T-208, Part C): a method whose handler lives in a feature module that is imported on
its first call.

`handlers.DISPATCH` names the handlers that load with the server. A method listed here instead names its
handler by module and function, and `app._handler_of` imports that module on the method's first call. A
method is in `DISPATCH` or in this map, never both (`check_disjoint`), and every method of `messages.METHODS`
is in one of them. `commands.is_command` reads `command` from the entry, so a command is known before its
module is imported.

The map holds the Phase 4 features' methods: each adds its entries here (docs/tasks/README.md, "Adding
methods").
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class FeatureHandler:
    """Where a method's handler is: `function` in the module `module` (an importable dotted name).

    `command` is True for a command (ADR 0013): `commands.is_command` answers it without importing `module`.
    """

    module: str
    function: str
    command: bool = False


FEATURE_HANDLERS: dict[str, FeatureHandler] = {
    # T-326: the recovery copies of unsaved work (ADR 0014 §6), the app's own
    "project.close": FeatureHandler("coypu_server.recovery_handlers", "handle_project_close"),
    "recovery.list": FeatureHandler("coypu_server.recovery_handlers", "handle_recovery_list"),
    "recovery.open": FeatureHandler("coypu_server.recovery_handlers", "handle_recovery_open"),
    "recovery.delete": FeatureHandler("coypu_server.recovery_handlers", "handle_recovery_delete"),
    # T-210: the work breakdown structure (ADR 0027 §6): the reads, then the commands and the project settings
    "wbs.list": FeatureHandler("coypu_server.wbs_views", "handle_wbs_list"),
    "wbs.effective": FeatureHandler("coypu_server.wbs_views", "handle_wbs_effective"),
    "wbs.create": FeatureHandler("coypu_server.wbs_commands", "handle_wbs_create", command=True),
    "wbs.update": FeatureHandler("coypu_server.wbs_commands", "handle_wbs_update", command=True),
    "wbs.move": FeatureHandler("coypu_server.wbs_commands", "handle_wbs_move", command=True),
    "wbs.delete": FeatureHandler("coypu_server.wbs_commands", "handle_wbs_delete", command=True),
    "wbs.apply_template": FeatureHandler(
        "coypu_server.wbs_commands", "handle_wbs_apply_template", command=True
    ),
    "entity.set_wbs": FeatureHandler("coypu_server.wbs_commands", "handle_entity_set_wbs", command=True),
    "project.set_setting": FeatureHandler(
        "coypu_server.wbs_commands", "handle_project_set_setting", command=True
    ),
    # T-222: the IFC export foundation (ADR 0024)
    "ifc.export": FeatureHandler("coypu_server.ifc_views", "handle_ifc_export"),
    "ifc.validate": FeatureHandler("coypu_server.ifc_views", "handle_ifc_validate"),
    "ifc.mapping": FeatureHandler("coypu_server.ifc_views", "handle_ifc_mapping"),
    "ifc.classes": FeatureHandler("coypu_server.ifc_views", "handle_ifc_classes"),
    "entity.set_ifc": FeatureHandler("coypu_server.ifc_commands", "handle_entity_set_ifc", command=True),
    # T-223 B: the import of IFC 4.3 alignments, a command and a job (ADR 0024 §11)
    "import.ifc_alignments": FeatureHandler(
        "coypu_server.ifc_commands", "handle_import_ifc_alignments", command=True
    ),
    # T-215 B: sheet sets, sheets, their viewports, the drawing definitions and the composition (ADR 0023)
    "sheet_set.create": FeatureHandler(
        "coypu_server.sheet_commands", "handle_sheet_set_create", command=True
    ),
    "sheet_set.set": FeatureHandler("coypu_server.sheet_commands", "handle_sheet_set_set", command=True),
    "sheet_set.delete": FeatureHandler(
        "coypu_server.sheet_commands", "handle_sheet_set_delete", command=True
    ),
    "sheet_set.list": FeatureHandler("coypu_server.drawing_views", "handle_sheet_set_list"),
    "sheet.create": FeatureHandler("coypu_server.sheet_commands", "handle_sheet_create", command=True),
    "sheet.set": FeatureHandler("coypu_server.sheet_commands", "handle_sheet_set", command=True),
    "sheet.delete": FeatureHandler("coypu_server.sheet_commands", "handle_sheet_delete", command=True),
    "sheet.reorder": FeatureHandler("coypu_server.sheet_commands", "handle_sheet_reorder", command=True),
    "sheet.get": FeatureHandler("coypu_server.drawing_views", "handle_sheet_get"),
    "viewport.add": FeatureHandler("coypu_server.sheet_commands", "handle_viewport_add", command=True),
    "viewport.set": FeatureHandler("coypu_server.sheet_commands", "handle_viewport_set", command=True),
    "viewport.delete": FeatureHandler("coypu_server.sheet_commands", "handle_viewport_delete", command=True),
    "drawing.templates": FeatureHandler("coypu_server.drawing_views", "handle_drawing_templates"),
    "drawing.import_definition": FeatureHandler(
        "coypu_server.sheet_commands", "handle_drawing_import_definition", command=True
    ),
    "drawing.compose": FeatureHandler("coypu_server.drawing_views", "handle_drawing_compose"),
    "drawing.font": FeatureHandler("coypu_server.drawing_views", "handle_drawing_font"),
    # T-229 A: the review topics and their snapshots (ADR 0028 §5)
    "review.list": FeatureHandler("coypu_server.review_commands", "handle_review_list"),
    "review.get": FeatureHandler("coypu_server.review_commands", "handle_review_get"),
    "review.snapshot": FeatureHandler("coypu_server.review_commands", "handle_review_snapshot"),
    "review.create": FeatureHandler("coypu_server.review_commands", "handle_review_create", command=True),
    "review.update": FeatureHandler("coypu_server.review_commands", "handle_review_update", command=True),
    "review.comment": FeatureHandler("coypu_server.review_commands", "handle_review_comment", command=True),
    "review.delete": FeatureHandler("coypu_server.review_commands", "handle_review_delete", command=True),
    "review.attach_snapshot": FeatureHandler("coypu_server.review_commands", "handle_review_attach_snapshot"),
    # T-211 B: the quantity records, their grouping and the job that computes them (ADR 0027 §1)
    "quantities.compute": FeatureHandler("coypu_server.quantity_jobs", "handle_quantities_compute"),
    "quantities.get": FeatureHandler("coypu_server.quantity_jobs", "handle_quantities_get"),
    # T-228: the glTF scene export (ADR 0028 §6)
    "gltf.export": FeatureHandler("coypu_server.gltf_views", "handle_gltf_export"),
    # T-234: the scene's sun (ADR 0025 §2), a read
    "scene.sun": FeatureHandler("coypu_server.scene_views", "handle_scene_sun"),
    # T-229 B: the BCF 3.0 exchange of the review topics (ADR 0028 §5)
    "review.import_bcf": FeatureHandler("coypu_server.review_bcf", "handle_review_import_bcf", command=True),
    "review.export_bcf": FeatureHandler("coypu_server.review_bcf", "handle_review_export_bcf"),
    # T-212: the price lists, the estimate (ADR 0027 §5) and the variant comparison (§7)
    "pricelist.list": FeatureHandler("coypu_server.cost_views", "handle_pricelist_list"),
    "pricelist.import": FeatureHandler("coypu_server.cost_commands", "handle_pricelist_import", command=True),
    "pricelist.set_active": FeatureHandler(
        "coypu_server.cost_commands", "handle_pricelist_set_active", command=True
    ),
    "estimate.get": FeatureHandler("coypu_server.cost_views", "handle_estimate_get"),
    "quantities.compare": FeatureHandler("coypu_server.quantity_jobs", "handle_quantities_compare"),
    # T-216 B: the pick of a plan's paper position as a dimension anchor (ADR 0023 §6)
    "drawing.pick": FeatureHandler("coypu_server.drawing_views", "handle_drawing_pick"),
    # T-213: the quantity and cost reports (ADR 0027 §8)
    "report.export": FeatureHandler("coypu_server.report_jobs", "handle_report_export"),
    # T-235 B: the camera paths, three commands and two reads (ADR 0025 §4)
    "camera_path.create": FeatureHandler(
        "coypu_server.camera_path_commands", "handle_camera_path_create", command=True
    ),
    "camera_path.set": FeatureHandler(
        "coypu_server.camera_path_commands", "handle_camera_path_set", command=True
    ),
    "camera_path.delete": FeatureHandler(
        "coypu_server.camera_path_commands", "handle_camera_path_delete", command=True
    ),
    "camera_path.list": FeatureHandler("coypu_server.camera_path_views", "handle_camera_path_list"),
    "camera_path.bake": FeatureHandler("coypu_server.camera_path_views", "handle_camera_path_bake"),
    # T-236 A: the Blender bridge (ADR 0025 §7): its status, a read; the offline render and the encode, jobs
    "render.status": FeatureHandler("coypu_server.render_commands", "handle_render_status"),
    "render.offline": FeatureHandler("coypu_server.render_commands", "handle_render_offline"),
    "render.encode": FeatureHandler("coypu_server.render_commands", "handle_render_encode"),
    # T-220: drawing sets, one command, and the export job (ADR 0023 §2 and §9)
    "drawing.generate_set": FeatureHandler(
        "coypu_server.drawing_sets", "handle_drawing_generate_set", command=True
    ),
    "drawing.export": FeatureHandler("coypu_server.drawing_export", "handle_drawing_export"),
    # T-231 B: the applied history written as a build recipe (ADR 0028 §3)
    "history.export_recipe": FeatureHandler(
        "coypu_server.recipes.export_recipe", "handle_history_export_recipe"
    ),
    # T-255: the COYPU archive's scenarios, a read
    "coypu.scenarios": FeatureHandler("coypu_server.coypu_views", "handle_coypu_scenarios"),
    # T-261: the catalogue packs, a read and a command
    "catalogue.inspect_pack": FeatureHandler("coypu_server.pack_views", "handle_catalogue_inspect_pack"),
    "catalogue.import_pack": FeatureHandler(
        "coypu_server.pack_commands", "handle_catalogue_import_pack", command=True
    ),
    # T-260: what a section region can aim at, a read
    "section.targets": FeatureHandler("coypu_server.section_target_views", "handle_section_targets"),
    # T-322: the volumes of a corridor's solids, a read
    "corridor.solids": FeatureHandler("coypu_server.solid_views", "handle_corridor_solids"),
    # T-263: a sheet set's title block, a command
    "sheet_set.set_title_block": FeatureHandler(
        "coypu_server.sheet_commands", "handle_sheet_set_title_block", command=True
    ),
    # T-265: a street's carriageway, a read
    "alignment.paved_widths": FeatureHandler("coypu_server.road_views", "handle_alignment_paved_widths"),
    # T-280: where the roads cross the tracks, and a level crossing's sight triangles, two reads
    "crossing.candidates": FeatureHandler("coypu_server.crossing_views", "handle_crossing_candidates"),
    "crossing.sight": FeatureHandler("coypu_server.crossing_views", "handle_crossing_sight"),
    # T-299: what a drawing makes before it is a design, a read
    "design.fit_points": FeatureHandler("coypu_server.draw_fit_view", "handle_design_fit_points"),
    # T-264: a gauge outline imported into a rule pack, a command
    "rules.import_gauge": FeatureHandler(
        "coypu_server.gauge_commands", "handle_rules_import_gauge", command=True
    ),
    # T-266: a rule pack's details with its sources, and the bundled catalogue packs, two reads
    "rules.details": FeatureHandler("coypu_server.source_views", "handle_rules_details"),
    "catalogue.bundled_packs": FeatureHandler("coypu_server.source_views", "handle_catalogue_bundled_packs"),
    # T-295: the service plans, two commands and two reads
    "run_plan.set": FeatureHandler("coypu_server.run_plan_commands", "handle_run_plan_set", command=True),
    "run_plan.remove": FeatureHandler(
        "coypu_server.run_plan_commands", "handle_run_plan_remove", command=True
    ),
    "run_plan.list": FeatureHandler("coypu_server.run_plan_views", "handle_run_plan_list"),
    "run_plan.tracks": FeatureHandler("coypu_server.run_plan_views", "handle_run_plan_tracks"),
    # T-311: the timetables, five commands and seven reads
    "timetable.set": FeatureHandler("coypu_server.timetable_commands", "handle_timetable_set", command=True),
    "timetable.edit": FeatureHandler(
        "coypu_server.timetable_commands", "handle_timetable_edit", command=True
    ),
    "timetable.delete": FeatureHandler(
        "coypu_server.timetable_commands", "handle_timetable_delete", command=True
    ),
    "timetable.to_plan": FeatureHandler(
        "coypu_server.timetable_commands", "handle_timetable_to_plan", command=True
    ),
    "timetable.import": FeatureHandler(
        "coypu_server.timetable_files", "handle_timetable_import", command=True
    ),
    "timetable.export": FeatureHandler("coypu_server.timetable_files", "handle_timetable_export"),
    "timetable.list": FeatureHandler("coypu_server.timetable_views", "handle_timetable_list"),
    "timetable.get": FeatureHandler("coypu_server.timetable_views", "handle_timetable_get"),
    "timetable.running_times": FeatureHandler(
        "coypu_server.timetable_views", "handle_timetable_running_times"
    ),
    "timetable.generate": FeatureHandler("coypu_server.timetable_views", "handle_timetable_generate"),
    "timetable.make_blocks": FeatureHandler("coypu_server.timetable_views", "handle_timetable_make_blocks"),
    "timetable.check": FeatureHandler("coypu_server.timetable_views", "handle_timetable_check"),
    # T-275: the place labels, three commands and three reads
    "label.add": FeatureHandler("coypu_server.label_commands", "handle_label_add", command=True),
    "label.set": FeatureHandler("coypu_server.label_commands", "handle_label_set", command=True),
    "label.delete": FeatureHandler("coypu_server.label_commands", "handle_label_delete", command=True),
    "label.list": FeatureHandler("coypu_server.label_views", "handle_label_list"),
    "label.model": FeatureHandler("coypu_server.label_views", "handle_label_model"),
    "label.names": FeatureHandler("coypu_server.label_views", "handle_label_names"),
    # T-285: a design's track category and station ranges, a command
    "design.set_track_use": FeatureHandler("coypu_server.track_use", "handle_set_track_use", command=True),
    # T-283: DXF both ways
    "export.model_dxf_layers": FeatureHandler("coypu_server.dxf_model", "handle_model_dxf_layers"),
    "export.model_dxf": FeatureHandler("coypu_server.dxf_model", "handle_export_model_dxf"),
    "dxf.preview": FeatureHandler("coypu_server.dxf_attach", "handle_dxf_preview"),
    "dxf.files": FeatureHandler("coypu_server.dxf_attach", "handle_dxf_files"),
    "dxf.placement": FeatureHandler("coypu_server.dxf_attach", "handle_dxf_placement"),
    "dxf.line_at": FeatureHandler("coypu_server.dxf_lines", "handle_dxf_line_at"),
    "design.from_line": FeatureHandler("coypu_server.dxf_lines", "handle_design_from_line", command=True),
    # T-278: materials with textures: the reads, then the commands
    "material.list": FeatureHandler("coypu_server.material_views", "handle_material_list"),
    "material.inspect": FeatureHandler("coypu_server.material_views", "handle_material_inspect"),
    "material.image": FeatureHandler("coypu_server.material_views", "handle_material_image"),
    "material.import": FeatureHandler(
        "coypu_server.material_commands", "handle_material_import", command=True
    ),
    "material.set": FeatureHandler("coypu_server.material_commands", "handle_material_set", command=True),
    "material.remove": FeatureHandler(
        "coypu_server.material_commands", "handle_material_remove", command=True
    ),
    "material.use": FeatureHandler("coypu_server.material_commands", "handle_material_use", command=True),
    "object.set_material": FeatureHandler(
        "coypu_server.material_commands", "handle_object_set_material", command=True
    ),
    # T-282: the cables, six commands and two reads (ADR 0031)
    "cable.add_route": FeatureHandler("coypu_server.cable_commands", "handle_cable_add_route", command=True),
    "cable.set_route": FeatureHandler("coypu_server.cable_commands", "handle_cable_set_route", command=True),
    "cable.add": FeatureHandler("coypu_server.cable_commands", "handle_cable_add", command=True),
    "cable.set": FeatureHandler("coypu_server.cable_commands", "handle_cable_set", command=True),
    "cable.connect": FeatureHandler("coypu_server.cable_commands", "handle_cable_connect", command=True),
    "cable.delete": FeatureHandler("coypu_server.cable_commands", "handle_cable_delete", command=True),
    "cable.list": FeatureHandler("coypu_server.cable_views", "handle_cable_list"),
    "cable.scene": FeatureHandler("coypu_server.cable_views", "handle_cable_scene"),
    # T-330: the drainage, six commands and three reads (ADR 0033)
    "drainage.add_path": FeatureHandler(
        "coypu_server.drainage_commands", "handle_drainage_add_path", command=True
    ),
    "drainage.set_node": FeatureHandler(
        "coypu_server.drainage_commands", "handle_drainage_set_node", command=True
    ),
    "drainage.set_link": FeatureHandler(
        "coypu_server.drainage_commands", "handle_drainage_set_link", command=True
    ),
    "drainage.insert_node": FeatureHandler(
        "coypu_server.drainage_commands", "handle_drainage_insert_node", command=True
    ),
    "drainage.from_sections": FeatureHandler(
        "coypu_server.drainage_commands", "handle_drainage_from_sections", command=True
    ),
    "drainage.delete": FeatureHandler(
        "coypu_server.drainage_commands", "handle_drainage_delete", command=True
    ),
    "drainage.list": FeatureHandler("coypu_server.drainage_views", "handle_drainage_list"),
    "drainage.scene": FeatureHandler("coypu_server.drainage_views", "handle_drainage_scene"),
    "drainage.preview": FeatureHandler("coypu_server.drainage_views", "handle_drainage_preview"),
    # T-293: the check report, a read and a job
    "checks.report": FeatureHandler("coypu_server.check_report", "handle_checks_report"),
    "checks.export_report": FeatureHandler("coypu_server.check_report", "handle_checks_export_report"),
    # T-314: the point clouds, five reads
    "pointcloud.list": FeatureHandler("coypu_server.pointcloud_views", "handle_pointcloud_list"),
    "pointcloud.tiles": FeatureHandler("coypu_server.pointcloud_views", "handle_pointcloud_tiles"),
    "pointcloud.tile": FeatureHandler("coypu_server.pointcloud_views", "handle_pointcloud_tile"),
    "pointcloud.section": FeatureHandler("coypu_server.pointcloud_views", "handle_pointcloud_section"),
    "pointcloud.pick": FeatureHandler("coypu_server.pointcloud_views", "handle_pointcloud_pick"),
    # T-319: the photogrammetric meshes
    "realitymesh.list": FeatureHandler("coypu_server.realitymesh_views", "handle_realitymesh_list"),
    "realitymesh.tiles": FeatureHandler("coypu_server.realitymesh_views", "handle_realitymesh_tiles"),
    "realitymesh.tile": FeatureHandler("coypu_server.realitymesh_views", "handle_realitymesh_tile"),
    "realitymesh.pick": FeatureHandler("coypu_server.realitymesh_views", "handle_realitymesh_pick"),
    # T-342: whether the project's file was replaced on disk, a read
    "project.file_state": FeatureHandler("coypu_server.project_file_views", "handle_project_file_state"),
    # T-312: the external references (ADR 0032): the reads, this computer's roots, the pack, the commands
    "reference.list": FeatureHandler("coypu_server.reference_views", "handle_reference_list"),
    "reference.check": FeatureHandler("coypu_server.reference_views", "handle_reference_check"),
    "reference.roots": FeatureHandler("coypu_server.reference_views", "handle_reference_roots"),
    "reference.set_root": FeatureHandler("coypu_server.reference_views", "handle_reference_set_root"),
    "project.pack": FeatureHandler("coypu_server.project_pack", "handle_project_pack"),
    "reference.set_storage": FeatureHandler(
        "coypu_server.reference_commands", "handle_reference_set_storage", command=True
    ),
    "reference.locate": FeatureHandler(
        "coypu_server.reference_commands", "handle_reference_locate", command=True
    ),
    "reference.reload": FeatureHandler(
        "coypu_server.reference_commands", "handle_reference_reload", command=True
    ),
    "reference.set_info": FeatureHandler(
        "coypu_server.reference_commands", "handle_reference_set_info", command=True
    ),
    # T-309: the map's scale and the setting-out table, two reads and a job
    "project.map_scale": FeatureHandler("coypu_server.accuracy_views", "handle_project_map_scale"),
    "design.setting_out": FeatureHandler("coypu_server.accuracy_views", "handle_design_setting_out"),
    "design.export_setting_out": FeatureHandler(
        "coypu_server.accuracy_views", "handle_design_export_setting_out"
    ),
}


def check_disjoint(dispatch: Collection[str], feature_handlers: Mapping[str, FeatureHandler]) -> None:
    """Refuses a method in both `DISPATCH` and the feature map: one of the two would never answer it."""
    both = sorted(set(dispatch) & set(feature_handlers))
    if both:
        raise ValueError(f"these methods are both in DISPATCH and in the feature map: {both}")
