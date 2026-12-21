"""The COYPU archive's scenarios on the wire (T-255): `coypu.scenarios`, a read.

`COYPU_METHODS` joins the method table through `messages.FEATURE_METHODS`. It changes no project, makes no
run and sends no blob. This module imports `spec.py` only.

The cells are those of the `scenarioMatrix` the archive that made the alignment carried, with COYPU's own
times. A computed run with the cell's five (alignment, the cell's vehicle's trainset, direction, tier and
pattern) that the document's history position serves gives its id and its times between the cell's origin and
destination stops, measured as COYPU's `scenario_matrix.summarizeCell` measures them. The vehicles and the
tiers are what the compute dialog chooses from (contract 6): each trainset with where its rows come from and
the tiers it is permitted on.
"""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import ErrorCode, MethodSpec, Stability


class CoypuScenariosParams(msgspec.Struct, frozen=True):
    alignment_id: str  # an alignment, or an alignment design


class ScenarioVehicleDTO(msgspec.Struct, frozen=True):
    trainset_id: str
    name: str
    source: str  # "archive": its rows came with a COYPU archive; "catalogue": a Builder catalogue vehicle
    vehicle_index: int | None = None  # its index in the archive's vehicles; null for a catalogue vehicle
    permitted_tiers: tuple[str, ...] = ()  # the tiers it runs on, in `CoypuScenariosResult.tiers` order
    own_profile: bool = False  # it runs its own speed profile on every tier


class ScenarioCellDTO(msgspec.Struct, frozen=True):
    vehicle_index: int  # the vehicle's index in the archive
    vehicle_name: str
    pattern: str  # Os, Sp or Ex
    tier: str  # TTP, I100, I130, I150 or K
    direction: int  # 1 forward, -1 reverse
    status: str  # COYPU's: ok, notCertified, zeroSpeedSection, trainTooLong, noTrackData or tooFewStops
    raw_total_run_s: float | None = None  # COYPU's `rawTotalRunS`
    raw_origin_dest_s: float | None = None  # COYPU's `rawOriginDestS`
    origin_stop_id: str | None = None
    destination_stop_id: str | None = None
    trainset_id: str | None = None  # the trainset made for the cell's vehicle; null when none was
    run_id: str | None = None  # the computed run with the cell's five; null when there is none
    total_run_s: float | None = None  # that run's last time
    origin_dest_s: float | None = (
        None  # that run's time from the origin's departure to the destination's arrival
    )


class CoypuScenariosResult(msgspec.Struct, frozen=True):
    alignment_id: str
    tiers: tuple[
        str, ...
    ]  # the tiers a compute may take: TTP when the project keeps the published line speed
    patterns: tuple[str, ...]  # Os, Sp, Ex
    active_pattern: str  # the pattern a compute takes when it names none
    design_tier: str = "I150"  # the tier a compute takes when it names none: the settings' design tier
    vehicles: tuple[ScenarioVehicleDTO, ...] = ()
    cells: tuple[ScenarioCellDTO, ...] = ()  # empty when no archive with a matrix made the alignment


COYPU_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="coypu.scenarios",
        summary=(
            "The scenarios of the COYPU archive that made an alignment (T-255): the cells of its scenario "
            "matrix, each with its vehicle, pattern, tier, direction, status and COYPU's `rawTotalRunS` and "
            "`rawOriginDestS`, and, where the document's history position serves a computed run with the "
            "cell's alignment, trainset, direction, tier and pattern, that run's id and its total and "
            "origin-to-destination times between the cell's stops. It also lists the project's trainsets "
            "with their source (`archive` or `catalogue`) and the tiers each is permitted on, the tiers a "
            "compute may take (`TTP` when the project keeps the published line speed) and the design tier it "
            "takes by default, the patterns and the active one. A read: it makes no run. An unknown "
            "alignment is refused with `coypu.scenarios.unknown_alignment`."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=CoypuScenariosParams,
        result=CoypuScenariosResult,
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.NOT_FOUND),
    ),
)
