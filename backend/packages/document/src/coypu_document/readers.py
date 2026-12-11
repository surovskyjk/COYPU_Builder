"""What the project file needs from the installed readers, passed in by its caller (T-164 D-b).

The readers and the provider table live in coypu_io_gis, which depends on this package, so the project
file takes them as a ReaderCatalogue. coypu_io_gis.catalogue.INSTALLED answers from the installed readers.
NO_READERS answers for a caller that installs none: no reader is declared and no provider is known.
"""

from __future__ import annotations

from typing import Protocol

READER_NAME_MAX = 80  # the longest reader name a project file keeps: the rule the reader applies on open


def reader_name_usable(format_id: str) -> bool:
    """A reader's name is at most 80 printable characters: the project reader refuses anything else."""
    return len(format_id) <= READER_NAME_MAX and format_id.isprintable()


class ReaderCatalogue(Protocol):
    """The three answers the project file needs about the installed readers and providers."""

    def usable(self, format_id: str) -> bool:
        """Whether a reader name is one a project file keeps."""

    def declared(self, format_id: str) -> tuple[str, ...] | None:
        """The suffixes the installed reader `format_id` declares, or None when it is not installed."""

    def provider_format(self, provider_id: str) -> str | None:
        """The format id of the reader a registered provider uses, or None when the provider is unknown."""


class _NoReaders:
    def usable(self, format_id: str) -> bool:
        return reader_name_usable(format_id)

    def declared(self, format_id: str) -> tuple[str, ...] | None:
        return None

    def provider_format(self, provider_id: str) -> str | None:
        return None


NO_READERS: ReaderCatalogue = _NoReaders()
