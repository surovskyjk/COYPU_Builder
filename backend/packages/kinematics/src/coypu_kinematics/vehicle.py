"""Vehicle catalogue domain types.

`VehicleSpec`/`CarSpec` are the geometry half, loaded from `shared/catalogue/vehicles/*.json`
(`coypu_io_coypu/catalogue/vehicles.py`). `VehicleDynamics`/`TractionBand` are the optional COYPU half — what
the run was simulated with — imported from a COYPU vehicle CSV or a `.coypu` archive
(`coypu_io_coypu/vehicles.py`) and attached with `merge_dynamics`. Geometry alone is enough for Phase 1; see
docs/data-contracts/vehicle-catalogue.md.
"""

from __future__ import annotations

from dataclasses import dataclass

from coypu_kernel.modes import Mode

# The made-up liveries the client paints a car with (T-310), in the car's own colour.
LIVERIES = ("band", "sweep", "halves", "ribbon", "lined", "slats")


@dataclass(frozen=True, slots=True)
class CarSpec:
    name: str
    length_m: float
    width_m: float
    height_m: float
    floor_height_m: float
    bogie_pivot_distance_m: float
    bogie_wheelbase_m: float
    wheel_diameter_m: float
    mesh: str | None = None  # catalogue-relative path to a glTF, Phase 2; None = procedural
    color: str = "#808080"  # hex, the main colour of the procedural mesh
    # T-276: which procedural model the client draws, all optional. "" or None = the client works it out from
    # the mode, the dimensions, the place in the set and the name; a word it does not know counts as unstated.
    look: str = ""
    cab_ends: str = ""  # "front", "rear", "both" or "none"
    pantographs: int | None = None  # or pairs of trolley poles
    livery: str = ""  # one of `LIVERIES` (T-310); "" = the usual one of the car's look


@dataclass(frozen=True, slots=True)
class TractionBand:
    v_bottom_ms: float
    v_top_ms: float
    b0: float
    b1: float
    b2: float  # F(v) = b0 + b1*v + b2*v^2, kN, v in m/s


@dataclass(frozen=True, slots=True)
class VehicleDynamics:
    """The COYPU half: what the run was simulated with. Optional -- geometry alone is enough for Phase 1.

    `max_tractive_force_kn`, `davis_a/b/c` are `None` rather than 0.0 when the source (a `.coypu` archive,
    or a CSV missing its `Meta`/`Res` sections) never supplied them -- a fabricated Davis C is
    indistinguishable from a measured one downstream, so absence is preserved rather than papered over.
    This is a deliberate widening of the field types from the task's literal signature (which declared
    these as plain `float`); see the T-113 closing report.
    """

    mass_t: float
    rotating_mass_factor: float
    max_speed_ms: float
    brake_decel_ms2: float
    max_tractive_force_kn: float | None = None
    davis_a: float | None = None
    davis_b: float | None = None
    davis_c: float | None = None
    traction_bands: tuple[TractionBand, ...] = ()


@dataclass(frozen=True, slots=True)
class VehicleSpec:
    key: str  # the catalogue file stem, e.g. "dmu_br650_cd840"
    name: str
    mode: Mode
    gauge_mm: float
    cars: tuple[CarSpec, ...]
    coupling_gap_m: float = 0.0
    aliases: tuple[str, ...] = ()
    dynamics: VehicleDynamics | None = None
    provenance: str = ""

    @property
    def length_m(self) -> float:
        if not self.cars:
            return 0.0
        return sum(car.length_m for car in self.cars) + self.coupling_gap_m * (len(self.cars) - 1)


@dataclass(frozen=True, slots=True)
class CoypuVehicleRows:
    """COYPU's raw vehicle rows, in COYPU's own units, kept beside the SI `VehicleDynamics` they convert to.

    The rows are what COYPU's vehicle engine reads: `train_param` is
    [name, rotMassFactor, massTonnes, lengthM], `train_res` is [name, A, B, C], and `train_trac` holds
    [name, vFromKmh, vToKmh, b0, b1, b2] per traction band. Speeds are km/h, as COYPU stores them.
    `comparable_to_coypu` is False for a Builder catalogue vehicle, which COYPU never simulated, so its
    results are not bit-comparable with COYPU's.

    `train_res` and `train_trac` are None when the source has no such key, which COYPU then sees as missing;
    an empty tuple is a key that is present with no rows. `speed_limit_plot` is the vehicle's own profile list
    as COYPU stores it, or None when the source names none.
    """

    name: str
    train_param: tuple
    train_res: tuple | None
    train_trac: tuple[tuple, ...] | None
    max_speed_kmh: float
    brake_decel_ms2: float
    max_cant_deficiency_mm: float
    initial_speed_kmh: float = 0.0
    final_speed_kmh: float = 0.0
    comparable_to_coypu: bool = True
    speed_limit_plot: tuple[str, ...] | None = None

    @property
    def length_m(self) -> float:
        return float(self.train_param[3]) if len(self.train_param) > 3 else 0.0
