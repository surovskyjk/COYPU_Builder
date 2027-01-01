# coypu-engines

The vehicle engine and the permissible-speed and cant design of COYPU, packaged so that COYPU and COYPU Builder
run the same code. After an edit, Builder gives exactly the speeds and run that COYPU gives.

## Origin

- `src/coypu_engines/vehicle_engine.py` is COYPU v0.4.0 unchanged (tag `v0.4.0`, commit `4b295ff` in the COYPU
  repository, `surovskyjk/COYPU`), byte-identical to the file in that commit's git tree.
- `src/coypu_engines/geometry_engine.py` is the file of the same commit with one fix, listed under
  "Changes since COYPU v0.4.0".
- The backend test `backend/tests/test_coypu_engines.py` pins the SHA-256 of both.
- Builder's `backend/packages/engines` depends on no other Builder package. Builder's `domain/` does not import
  this package; the adapter from Builder's alignment, catalogue and stops lives outside it.

## Changes since COYPU v0.4.0

- **0.4.1, optimization mode 4 (inverted shift).** The search now ends where the transitions reach their ceiling
  (`L_k,max` or the straight that is left). Past that point only the radius shrank. Its outward slew cancelled the
  inward slew of the transitions, so the search could skip radii that break `d_max` and return one that was
  hundreds of metres too small. Speeds, cant, kinematics and the other optimization modes are not touched.

## The rule for changes

A module here changes only with a proven-equal result. A change is accepted when COYPU's equivalence gate
(`tests/test_shared_engines_equivalence.py` in the COYPU repository, run with `COYPU_ENGINES_GATE=1`) runs the old
and the new module on the same inputs and finds zero differences. Every output array must match in dtype, shape and
raw bytes, and every scalar in its IEEE bytes, so a NaN payload or the sign of zero counts as a difference. A change
that alters any result must be made in COYPU first, reviewed there, and then carried here, with the pinned hashes
updated in the same change.

The gate compares only converged geometry: `GeometryCalculator` stops on a wall-clock budget, so a case that did
not converge is not comparable. Behaviour, performance and style stay as they are.

## Installing

Builder: the backend declares the package as a path dependency (`backend/pyproject.toml`, `[tool.uv.sources]`).
COYPU: `requirements.txt` names it by its Git reference in the Builder repository, and `COYPU.spec` includes it.

The numerical pins follow COYPU: `numpy>=2.4.2,<3` and `pyclothoids>=0.2.0,<0.3`. Python 3.13 or later.
