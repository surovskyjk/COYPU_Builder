"""The ČÚZK licence and attribution, in one place (ADR 0009, decision 9).

A leaf module: it imports nothing from `io/`, so the ČÚZK providers, the file-name hints and the CLI can all
take the terms from here without an import cycle.
"""

from __future__ import annotations

CUZK_LICENCE = "CC BY 4.0"
CUZK_ATTRIBUTION = "© ČÚZK"
# The cadastral map's viewing service (T-259): ČÚZK publishes it as open data under CC BY 4.0, and names its
# viewing services "ČÚZK – on-line" with a link to its terms.
CUZK_CADASTRE_LICENCE = "CC BY 4.0"
CUZK_CADASTRE_ATTRIBUTION = "© ČÚZK – on-line"
CUZK_CADASTRE_NOTICE = (
    "The cadastral map of ČÚZK, open data under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). "
    "It is not the land register's binding record."
)
# The INSPIRE cadastral parcels (T-259), the same open data through ČÚZK's download service.
CUZK_PARCELS_ATTRIBUTION = "© ČÚZK, INSPIRE Cadastral Parcels, CC BY 4.0"
