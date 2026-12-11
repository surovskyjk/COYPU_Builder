"""The installed readers and providers, as the project file reads them (T-164 D-b).

coypu_document takes these answers through its ReaderCatalogue, so the file format never imports the registry.
"""

from __future__ import annotations

from coypu_document.readers import reader_name_usable
from coypu_io_gis.providers import provider_reader
from coypu_io_gis.sources import registry


class _Installed:
    def usable(self, format_id: str) -> bool:
        return reader_name_usable(format_id)

    def declared(self, format_id: str) -> tuple[str, ...] | None:
        for reader in registry.readers():
            if reader.format_id == format_id:
                return tuple(reader.suffixes)
        return None

    def provider_format(self, provider_id: str) -> str | None:
        return provider_reader(provider_id)


INSTALLED = _Installed()
