"""The common property sets of an exported object (ADR 0024 §8, T-222 contract 5).

Every object gets, from its props (`coypu_document.props`): the classification (an `IfcClassification`
reference per code and system), the material (an `IfcMaterial`), `Pset_ManufacturerTypeInformation`
(manufacturer and product type), `COYPU_User` (the free user properties), and one `COYPU_<set>` per set its
kind declares. Every object also gets `COYPU_Design` and `COYPU_Identity`. Its status is written too as the
`Status` of the class's own common set, when ifcopenshell's 4.3 templates give that class one.

A value is text up to 255 characters (`IfcLabel`), longer text (`IfcText`), a number (`IfcReal`) or a boolean
(`IfcBoolean`). A set with no value is not written. The GlobalIds of the sets and relationships are paths
(`pset/<owner>/<set>`, `rel/<relationship>/<relating>`), so an export of an unchanged project gives the same
ids. ifcopenshell is imported inside the functions that need it."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any, Final

from coypu_io_ifc.errors import refuse
from coypu_io_ifc.guid import global_id_for_path

COYPU_DESIGN: Final = "COYPU_Design"
COYPU_IDENTITY: Final = "COYPU_Identity"
COYPU_USER: Final = "COYPU_User"
COYPU_PREFIX: Final = "COYPU_"
MANUFACTURER_SET: Final = "Pset_ManufacturerTypeInformation"
LABEL_LIMIT: Final = 255
"""The longest text an `IfcLabel` holds; a longer text is an `IfcText`."""

STATUS_VALUES: Final[Mapping[str, str]] = {
    "existing": "EXISTING",
    "new": "NEW",
    "to_be_removed": "DEMOLISH",
    "modified": "OTHER",
}
"""The IFC value of each design status (ADR 0024 §8: `modified` maps to `OTHER`)."""

TEMPLATE_TYPES: Final[Mapping[str, Mapping[str, str]]] = {
    COYPU_DESIGN: {
        "Status": "text",
        "Stage": "text",
        "Variant": "text",
        "Provenance": "text",
        "Generator": "text",
        "Slot": "text",
        "ReferenceTrack": "text",
        "Revision": "number",
    },
    COYPU_IDENTITY: {"EntityId": "text", "Lineage": "text"},
    MANUFACTURER_SET: {"Manufacturer": "text", "ModelLabel": "text"},
}
"""The kind of value each property the export writes takes: `text` is an `IfcLabel` or an `IfcText`, `number`
an `IfcReal`. The validator checks the file's values against it (ADR 0024 §10)."""

RESERVED_PREFIXES: Final = ("Pset_", "Qto_")
STANDARD_SETS: Final = frozenset({MANUFACTURER_SET})
"""The `Pset_` sets the export writes: standard ones, which the reserved-prefix rule allows."""

_OWN_SETS: Final = ("classification", "material", "manufacturer", "product_type", "user")


def kind_of_value(value: Any) -> str:
    """`text`, `number` or `boolean` for a property value. Raises a keyed refusal for any other type."""
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int | float):
        return "number"
    if isinstance(value, str):
        return "text"
    raise refuse("ifc.value_type", value_type=type(value).__name__)


def value_entity(file: Any, value: Any) -> Any:
    """The IFC value wrapper of a property value: IfcBoolean, IfcReal, IfcLabel or IfcText."""
    kind = kind_of_value(value)
    if kind == "boolean":
        return file.create_entity("IfcBoolean", bool(value))
    if kind == "number":
        number = float(value)
        if not math.isfinite(number):
            raise refuse("ifc.value_not_finite")
        return file.create_entity("IfcReal", number)
    if len(value) <= LABEL_LIMIT:
        return file.create_entity("IfcLabel", value)
    return file.create_entity("IfcText", value)


def _common_status_set(ifc_class: str, predefined_type: str | None) -> str | None:
    """The `Pset_<class>Common` set of the 4.3 templates that applies to `ifc_class` and has a `Status`.

    None when the templates give the class none. Reads ifcopenshell's pset templates, which ship with
    ifcopenshell."""
    from ifcopenshell.util import pset  # deferred: the templates are read on first use

    template = pset.get_template("IFC4X3_ADD2")
    applicable = template.get_applicable(
        ifc_class, predefined_type or "", pset_only=True, schema="IFC4X3_ADD2"
    )
    for candidate in applicable:
        name = candidate.Name or ""
        if not (name.startswith("Pset_") and name.endswith("Common")):
            continue
        if any(prop.Name == "Status" for prop in candidate.HasPropertyTemplates or ()):
            return name
    return None


class PropertyWriter:
    """Writes the property sets and relationships of the objects of one export, into one file."""

    def __init__(self, file: Any, project_id: str) -> None:
        self.file = file
        self.project_id = project_id
        self._status_cache: dict[str, str | None] = {}

    def _path_gid(self, path: str) -> str:
        return global_id_for_path(self.project_id, path)

    def add_set(self, owner: Any, owner_gid: str, set_name: str, values: Mapping[str, Any]) -> Any | None:
        """One property set of `owner`, named `set_name`, with the values that are not None.

        Nothing is written when no value is left.
        """
        present = {key: value for key, value in values.items() if value is not None}
        if not present:
            return None
        file = self.file
        properties = [
            file.create_entity(
                "IfcPropertySingleValue",
                Name=key,
                NominalValue=value_entity(file, value),
            )
            for key, value in sorted(present.items())
        ]
        pset = file.create_entity(
            "IfcPropertySet",
            GlobalId=self._path_gid(f"pset/{owner_gid}/{set_name}"),
            Name=set_name,
            HasProperties=properties,
        )
        file.create_entity(
            "IfcRelDefinesByProperties",
            GlobalId=self._path_gid(f"rel/defines/{pset.GlobalId}"),
            RelatedObjects=[owner],
            RelatingPropertyDefinition=pset,
        )
        return pset

    def status_set_name(self, ifc_class: str, predefined_type: str | None) -> str | None:
        """The name of the class's own common set with a `Status` property in the 4.3 templates, or None."""
        key = f"{ifc_class}/{predefined_type or ''}"
        if key not in self._status_cache:
            self._status_cache[key] = _common_status_set(ifc_class, predefined_type)
        return self._status_cache[key]

    def attach(
        self,
        product: Any,
        entity: Any,
        ifc_class: str,
        predefined_type: str | None,
        variant_name: str,
        revision: int,
    ) -> None:
        """All the common sets and relationships of one product.

        `entity` is an `EntityInfo`. `variant_name` and `revision` are the exported variant's name and the
        cursor revision, which `COYPU_Design` holds."""
        owner_gid = product.GlobalId
        props = entity.props
        self._classification(product, owner_gid, props.get("classification", {}))
        self._material(product, owner_gid, props.get("material", {}))
        self.add_set(
            product,
            owner_gid,
            MANUFACTURER_SET,
            {
                "Manufacturer": props.get("manufacturer", {}).get("name"),
                "ModelLabel": props.get("product_type", {}).get("name"),
            },
        )
        self.add_set(product, owner_gid, COYPU_USER, dict(props.get("user", {})))
        for set_name, values in sorted(props.items()):
            if set_name not in _OWN_SETS:
                self.add_set(product, owner_gid, COYPU_PREFIX + set_name, dict(values))
        common = self.status_set_name(ifc_class, predefined_type)
        if common is not None and entity.status in STATUS_VALUES:
            self.add_set(product, owner_gid, common, {"Status": STATUS_VALUES[entity.status]})
        self.add_set(
            product,
            owner_gid,
            COYPU_DESIGN,
            {
                "Status": entity.status,
                "Stage": entity.stage,
                "Variant": variant_name,
                "Provenance": entity.provenance,
                "Generator": entity.generator,
                "Slot": entity.slot,
                "ReferenceTrack": entity.reference_track,
                "Revision": revision,
                "Text": getattr(entity, "text", None),  # T-264: a post's station on its board
            },
        )
        self.add_set(product, owner_gid, COYPU_IDENTITY, {"EntityId": entity.id, "Lineage": entity.lineage})

    def _classification(self, product: Any, owner_gid: str, values: Mapping[str, Any]) -> None:
        code, system = values.get("code"), values.get("system")
        if not code or not system:
            return
        file = self.file
        source = file.create_entity("IfcClassification", Name=system)
        reference = file.create_entity(
            "IfcClassificationReference", Identification=code, ReferencedSource=source
        )
        file.create_entity(
            "IfcRelAssociatesClassification",
            GlobalId=self._path_gid(f"rel/classification/{owner_gid}"),
            RelatedObjects=[product],
            RelatingClassification=reference,
        )

    def _material(self, product: Any, owner_gid: str, values: Mapping[str, Any]) -> None:
        name = values.get("name")
        if not name:
            return
        file = self.file
        material = file.create_entity("IfcMaterial", Name=name)
        file.create_entity(
            "IfcRelAssociatesMaterial",
            GlobalId=self._path_gid(f"rel/material/{owner_gid}"),
            RelatedObjects=[product],
            RelatingMaterial=material,
        )
