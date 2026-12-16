"""The keyed sentences of io-bcf (ADR 0019, T-229 A). Each key is a stable dotted name, its template holds the
English, and its `{name}` fields are the named arguments. A key is never reused for another meaning."""

from __future__ import annotations

from typing import Final

MESSAGES: Final[dict[str, str]] = {
    "bcf.cannot_read": "cannot read {path}: {reason}",
    "bcf.cannot_write": "cannot write {path}: {reason}",
    "bcf.not_zip": "{path} is not a BCF archive, which is a zip file",
    "bcf.too_many_members": "the archive holds {count} members, more than the limit of {limit}",
    "bcf.duplicate_member": "the archive holds the member {member} twice",
    "bcf.unsafe_name": "the member name {member} is absolute or leaves the archive",
    "bcf.member_too_large": "the member {member} holds {size} bytes, more than the limit of {limit}",
    "bcf.archive_too_large": "the archive's members hold {size} bytes, more than the limit of {limit}",
    "bcf.missing_member": "{member} is named by {owner} but the archive has no such member",
    "bcf.missing_version": "the archive has no bcf.version",
    "bcf.version_unsupported": "the BCF version is {found}; only 3.0 is read",
    "bcf.xml": "{member} is not well-formed XML: {reason}",
    "bcf.doctype": "{member} declares a document type, which a BCF file never needs; it is refused",
    "bcf.corrupt_member": "the member {member} is damaged and cannot be read: {reason}",
    "bcf.bad_guid": "'{text}' is not a GUID",
    "bcf.bad_number": "'{text}' in {member} is not a finite number",
    "bcf.bad_camera": "the camera of {member} is neither a perspective nor an orthogonal one",
    "bcf.bad_value": "{element} in {member} holds '{text}', which is not valid",
    "bcf.schema.version": "the BCF version is {found}, not 3.0",
    "bcf.schema.member_missing": "{member} is named by {owner} but the archive has no such member",
    "bcf.schema.xml": "{member} is not well-formed XML: {reason}",
    "bcf.schema.element_missing": "{member}: the required element {element} is missing",
    "bcf.schema.order": "{member}: {element} comes out of schema order",
    "bcf.schema.guid": "{member}: '{text}' is not a GUID",
    "bcf.schema.guid_folder": "{member}: the topic GUID {guid} does not name its folder",
    "bcf.schema.camera": "{member}: a viewpoint holds {count} cameras, not one",
}
