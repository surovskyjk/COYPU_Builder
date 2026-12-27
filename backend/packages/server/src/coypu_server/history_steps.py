"""The names of the history's steps, by key and fields (ADR 0013, ADR 0019, T-315).

The journal stores a step's label in English, made by its command. A client shows a step in its own language,
so `history.list` sends a key and fields beside the label. They are found again from the stored label: the
templates here are the labels the commands make, `step.<command>` with a suffix where a command has several.
The journal's format is unchanged, so a step of an older project gets its key too, and one whose label no
template makes keeps its stored text. A new command adds its label here.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Final

from coypu_kernel.messages import argument_names

MESSAGES: Final[dict[str, str]] = {
    "step.cable.add_route": "Add a cable route",
    "step.cable.set_route": "Change a cable route",
    "step.cable.add": "Add the cable {name}",
    "step.cable.add.unnamed": "Add the cable",
    "step.cable.set": "Change a cable",
    "step.cable.connect": "Connect objects to a cabinet",
    "step.cable.delete": "Delete cables",
    "step.drainage.add_path": "Add drainage",
    "step.drainage.set_node": "Change a drainage node",
    "step.drainage.set_link": "Change a drainage link",
    "step.drainage.insert_node": "Insert a drainage node",
    "step.drainage.from_sections": "Take the sections' ditches into the drainage",
    "step.drainage.delete": "Delete drainage",
    "step.camera_path.create": "Add a camera path '{name}'",
    "step.camera_path.set": "Change the camera path '{name}'",
    "step.camera_path.delete": "Delete a camera path",
    "step.pricelist.import": "Import a price list",
    "step.pricelist.set_active": "Set the active price list",
    "step.design.create": "Create design {name}",
    "step.design.derive": "Derive a design from an import",
    "step.design.edit": "Edit design: edit",
    "step.design.edit.move_pi": "Edit design: Move PI",
    "step.design.edit.insert_pi": "Edit design: Insert PI",
    "step.design.edit.delete_pi": "Edit design: Delete PI",
    "step.design.edit.set_radius": "Edit design: Set radius",
    "step.design.edit.set_transition": "Edit design: Set transition",
    "step.design.edit.move_vpi": "Edit design: Move VPI",
    "step.design.edit.insert_vpi": "Edit design: Insert VPI",
    "step.design.edit.delete_vpi": "Edit design: Delete VPI",
    "step.design.edit.set_vertical_radius": "Edit design: Set vertical radius",
    "step.design.edit.set_cant": "Edit design: Set cant",
    "step.design.delete": "Delete a design",
    "step.design.add_parallel": "Add a parallel track",
    "step.design.set_spacing_rule": "Set the spacing of a track",
    "step.design.set_parallel_extent": "Set the extent of a track",
    "step.design.set_parallel_extent.whole": "Make a track whole",
    "step.design.detach": "Detach a parallel track",
    "step.design.set_line_speed": "Set the line speed",
    "step.design.set_track_use": "Set the track category",
    "step.design.create_from_points": "Draw design {name}",
    "step.design.import_csv": "Import a design from CSV",
    "step.design.import_csv.into": "Import PIs and VPIs from CSV",
    "step.design.from_line": "Design from a drawn line on {layer}",
    "step.drawing.generate_set": "Generate the drawing set '{name}'",
    "step.drawing.generate_set.again": "Regenerate the drawing set '{name}'",
    "step.rules.import_gauge": "Import a gauge",
    "step.source.update": "Change source licence or attribution",
    "step.source.update.rename": "Rename source",
    "step.source.update.show": "Show source",
    "step.source.update.hide": "Hide source",
    "step.source.update.surface_model": "Change surface model",
    "step.source.update.opacity": "Change opacity",
    "step.context.override": "Edit a context object",
    "step.alignment.update": "Set alignment profile",
    "step.alignment.update.rename": "Rename alignment",
    "step.trainset.create": "Add a trainset",
    "step.trainset.set_livery": "Change a livery",
    "step.timetable.set": "Set the timetable '{name}'",
    "step.timetable.edit": "Change a timetable's lines",
    "step.timetable.delete": "Delete a timetable",
    "step.timetable.import": "Import a timetable",
    "step.timetable.to_plan": "Make a service plan of a timetable",
    "step.reference.set_info": "Change a source's container fields",
    "step.variant.create": "Create a variant",
    "step.variant.rename": "Rename a variant",
    "step.variant.set_note": "Edit a variant's note",
    "step.variant.set_preferred": "Make a variant preferred",
    "step.variant.delete": "Delete a variant",
    "step.entity.set_status": "Set an object's status",
    "step.entity.set_stage": "Assign objects to a stage",
    "step.entity.set_props": "Edit an object's properties",
    "step.entity.set_ifc": "Set the IFC class",
    "step.entity.set_ifc.clear": "Clear the IFC class",
    "step.entity.set_wbs": "Assign design objects to a WBS node",
    "step.stage.create": "Add a stage",
    "step.stage.update": "Edit a stage",
    "step.stage.reorder": "Reorder the stages",
    "step.stage.delete": "Delete a stage",
    "step.import.landxml": "Import LandXML",
    "step.import.coypu": "Import COYPU project",
    "step.import.kinematics": "Import kinematics",
    "step.import.run": "Import a source",
    "step.source.remove": "Remove a source",
    "step.import.ifc_alignments": "Import IFC alignments",
    "step.junction.family_import": "Import a junction family",
    "step.junction.place": "Place junction {family}",
    "step.junction.set": "Change a junction",
    "step.junction.delete": "Delete a junction",
    "step.label.add": "Add the label '{text}'",
    "step.label.set": "Change the label '{text}'",
    "step.label.delete": "Delete a label",
    "step.material.import": "Import a material",
    "step.material.set": "Change a material",
    "step.material.remove": "Remove a material",
    "step.material.use": "Set the material of {name}",
    "step.object.set_material": "Set an object's material",
    "step.model.make_item": "Make the item {name} of a model",
    "step.catalogue.import_pack": "Import a catalogue pack",
    "step.catalogue.import": "Import a catalogue definition",
    "step.object.place": "Place {name}",
    "step.object.move": "Move {count} object(s)",
    "step.object.set": "Set an object's parameters",
    "step.object.delete": "Delete {count} object(s)",
    "step.generator.rerun_outdated": "Run the outdated rules again",
    "step.generator.create": "Create {kind} of {ref}",
    "step.generator.create.rule": "Create rule {rule}",
    "step.generator.set": "Change a generator",
    "step.generator.delete": "Delete a generator",
    "step.review.import_bcf": "Import a BCF archive",
    "step.review.create": "Add a review topic",
    "step.review.update": "Update a review topic",
    "step.review.comment": "Comment on a review topic",
    "step.review.delete": "Delete review topics",
    "step.rules.import": "Import a rule pack",
    "step.rules.set_active": "Set the active rule pack",
    "step.checks.note": "Note an issue",
    "step.run_plan.set": "Set the service plan '{name}'",
    "step.run_plan.remove": "Delete a service plan",
    "step.section.assign": "Assign sections",
    "step.section.assign.clear": "Clear the sections",
    "step.section.update_parameters": "Set section parameters",
    "step.section.replace_text": "Edit a section as text",
    "step.section.duplicate": "Duplicate a section",
    "step.sheet_set.create": "Add a sheet set '{name}'",
    "step.sheet_set.set": "Change a sheet set",
    "step.sheet_set.set_title_block": "Fill a sheet set's title block",
    "step.sheet_set.delete": "Delete a sheet set",
    "step.sheet.create": "Add a sheet '{title}'",
    "step.sheet.set": "Change a sheet",
    "step.sheet.delete": "Delete a sheet",
    "step.sheet.reorder": "Reorder the sheets of a set",
    "step.viewport.add": "Add a viewport",
    "step.viewport.set": "Change a viewport",
    "step.viewport.delete": "Delete a viewport",
    "step.drawing.import_definition": "Import a drawing definition",
    "step.structure.place": "Place {name}",
    "step.structure.place.unnamed": "Place a structure",
    "step.structure.set": "Change a structure",
    "step.structure.delete": "Delete {count} structure(s)",
    "step.wbs.create": "Add a WBS node",
    "step.wbs.update": "Rename a WBS node",
    "step.wbs.move": "Move a WBS node",
    "step.wbs.delete": "Delete a WBS node",
    "step.wbs.apply_template": "Apply a WBS template",
    "step.project.set_setting": "Change a project setting",
}

PREFIX: Final = "step."
_COUNT: Final = "count"


@lru_cache(maxsize=1)
def _fixed() -> dict[str, str]:
    """The key of each label without fields, which names its step whatever command stored it."""
    return {template: key for key, template in MESSAGES.items() if not argument_names(template)}


@lru_cache(maxsize=1)
def _filled() -> dict[str, tuple[tuple[str, re.Pattern[str]], ...]]:
    """By command, the templates with fields: each key with the pattern of the labels it makes."""
    found: dict[str, list[tuple[str, re.Pattern[str]]]] = {}
    for key, template in MESSAGES.items():
        names = argument_names(template)
        if names:
            pattern = re.escape(template)
            for name in names:
                value = r"\d+" if name == _COUNT else ".*"
                pattern = pattern.replace(re.escape("{" + name + "}"), f"(?P<{name}>{value})")
            command = ".".join(key.removeprefix(PREFIX).split(".")[:2])
            found.setdefault(command, []).append((key, re.compile(pattern, re.DOTALL)))
    return {command: tuple(entries) for command, entries in found.items()}


def step_of(command: str, label: str) -> tuple[str, dict[str, str | int | float]]:
    """The key and the fields of a journal entry's label, or `("", {})` for one that no template makes."""
    fixed = _fixed().get(label)
    if fixed is not None:
        return fixed, {}
    for key, pattern in _filled().get(command, ()):
        match = pattern.fullmatch(label)
        if match is not None:
            return key, {
                name: int(value) if name == _COUNT else value for name, value in match.groupdict().items()
            }
    return "", {}
