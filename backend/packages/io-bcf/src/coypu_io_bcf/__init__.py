"""BCF 3.0 review archives (ADR 0028 §5, T-229 A): the value model, the reader with its archive limits, the
writer with its fixed zip entries, and the schema check. Standard library and kernel only."""

from coypu_io_bcf.model import (
    BcfArchive,
    BcfCamera,
    BcfComment,
    BcfTopic,
    BcfViewpoint,
)
from coypu_io_bcf.reader import read_bcf, read_bytes
from coypu_io_bcf.schema_check import check_archive
from coypu_io_bcf.writer import to_bytes, write_bcf

__all__ = [
    "BcfArchive",
    "BcfCamera",
    "BcfComment",
    "BcfTopic",
    "BcfViewpoint",
    "check_archive",
    "read_bcf",
    "read_bytes",
    "to_bytes",
    "write_bcf",
]
