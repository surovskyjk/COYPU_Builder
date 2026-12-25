# Entity model and topology (ADR 0006)

`backend/src/coypu_builder/domain/model/` and `domain/topology/`. Pure domain types: frozen dataclasses,
`EntityId` strings, no I/O, no protocol types, `networkx` for the graph view only.

## Identity

`coypu_kernel/ids.py`:

```python
EntityId = str          # uuid4().hex — 32 lowercase hex characters
def new_id() -> EntityId: ...
```

ADR 0005 maps `EntityId` to an IFC `GlobalId` via `ifcopenshell.guid.compress` at export time, in `io/`
only — `ifcopenshell` is never imported from `domain/`.

## Placement: `LrsAnchor`

`coypu_model/anchor.py`. The universal placement for every positioned entity — assets, and (once T-112
lands) trainsets on a run — is an offset into an alignment's linear reference system:

```python
@dataclass(frozen=True, slots=True)
class LrsAnchor:
    alignment_id: EntityId
    s: float                    # absolute station, metres (coypu_kernel/lrs.py convention)
    y: float = 0.0               # left-positive lateral offset in the track plane
    z: float = 0.0               # offset along the track-plane normal ("up")
    heading_offset: float = 0.0  # radians, ccw, relative to the alignment tangent
```

`y`, `z` and the station convention match `docs/data-contracts/coordinate-conventions.md`. Nothing here
is mode-specific; `coypu_kernel/lrs.py: to_xyz` resolves an anchor to `(E, N, H)` for any `Mode`.

## Network and topology

`coypu_model/network.py`:

```python
class JunctionKind(StrEnum):
    TURNOUT = "turnout"
    CROSSING = "crossing"
    SLIP = "slip"
    INTERSECTION = "intersection"     # road / tram street intersection
    BUFFER_STOP = "buffer_stop"
    CONNECTION = "connection"         # plain end-to-end continuity, no special semantics

@dataclass(frozen=True, slots=True)
class Junction:
    kind: JunctionKind
    properties: Mapping[str, object] = {}   # kind-specific (e.g. turnout hand/radius); generated
                                            # geometry is Phase 2 and is never modelled here

@dataclass(frozen=True, slots=True)
class Node:
    id: EntityId
    position: tuple[float, float, float]    # (E, N, H) float64, project CRS — denormalised from the
                                             # alignment(s) that meet here, for display and lookup only
    junction: Junction | None = None        # None = a plain topological node (a mid-alignment split)
    name: str = ""

@dataclass(frozen=True, slots=True)
class Link:
    id: EntityId
    alignment_id: EntityId
    start_node: EntityId
    end_node: EntityId
    s_start: float           # station range of the alignment this link occupies
    s_end: float              # may be less than s_start: the link is traversed against the
                              # alignment's station direction. Nothing here rejects that.
    name: str = ""

@dataclass(frozen=True, slots=True)
class Network:
    id: EntityId
    mode: Mode
    nodes: tuple[Node, ...]
    links: tuple[Link, ...]
    name: str = ""
```

A `Network` is one mode's topology; a project composed of multiple modes (e.g. heavy rail plus a tram
network sharing an alignment corridor) holds one `Network` per mode, not one mixed graph — `mode` is a
field of `Network`, not of `Node`/`Link`.

### `coypu_model/topology/graph.py`

Builds a disposable `networkx.MultiGraph` view over a `Network` on every call — the `Network` is the
source of truth, the graph is never persisted or mutated in place. A `MultiGraph` because a node pair may
be joined by more than one `Link` (a passing loop, or — as in the tram fixture — the two halves of a
terminal loop).

```python
def build_graph(network: Network) -> nx.MultiGraph: ...
def connected_components(network: Network) -> list[set[EntityId]]: ...
def shortest_path_links(network: Network, start: EntityId, end: EntityId) -> list[Link]: ...
def degree(network: Network, node_id: EntityId) -> int: ...
def validate(network: Network) -> list[str]: ...
```

`shortest_path_links` minimises total `|s_end - s_start|` across the path and returns the `Link`s in
traversal order; it raises `networkx.NetworkXNoPath` (not caught) when the two nodes are disconnected.

`validate` never raises — it returns human-readable warnings for:

- a link endpoint (`start_node`/`end_node`) that is not one of the network's node ids ("dangling")
- a duplicate `EntityId` shared by two nodes, two links, or a node and a link
- a link with `s_start == s_end` (zero-length station range)
- a node degree inconsistent with its declared `JunctionKind`: `BUFFER_STOP` must be degree 1,
  `CONNECTION` must be degree 2, `TURNOUT`/`SLIP`/`CROSSING`/`INTERSECTION` must be degree ≥ 3, and a
  node with **no** `Junction` but degree ≥ 3 is flagged (a real turnout that nobody annotated)

It does **not** check whether a link's station range falls inside its alignment's extent — `Network`
carries only `alignment_id`, never the `Alignment` geometry, so that check needs a caller holding both and
belongs there, not in `domain/topology`.

## Corridor and cross-section (declared only)

`coypu_model/corridor.py`. Types only — no sweeping, no section library. That is Phase 2
(`domain/sections/` stays empty; roadmap decision 3).

```python
@dataclass(frozen=True, slots=True)
class CrossSectionInterval:
    s_start: float
    s_end: float
    section_id: str                        # catalogue key; the catalogue itself is Phase 2
    parameters: Mapping[str, float] = {}

@dataclass(frozen=True, slots=True)
class Corridor:
    id: EntityId
    alignment_id: EntityId
    intervals: tuple[CrossSectionInterval, ...] = ()
    name: str = ""
```

## Asset

`coypu_model/asset.py`. A catalogue-backed item placed by `LrsAnchor` — a signal, a pole, a switch
machine — independent of `Mode`:

```python
@dataclass(frozen=True, slots=True)
class Asset:
    id: EntityId
    catalogue_id: str
    anchor: LrsAnchor
    layer_id: EntityId | None = None
    properties: Mapping[str, object] = {}
    name: str = ""
```

## Organisation: `Layer`, `WbsNode`

`coypu_model/organisation.py`. Two independent trees over the same entities — display grouping and cost
breakdown — neither owning the entities it groups:

```python
@dataclass(frozen=True, slots=True)
class Layer:
    id: EntityId
    name: str
    visible: bool = True
    opacity: float = 1.0
    parent_id: EntityId | None = None

@dataclass(frozen=True, slots=True)
class WbsNode:
    id: EntityId
    code: str
    name: str
    parent_id: EntityId | None = None
```

## Sheets: `sheet_set` and `sheet` (T-215 B)

Two design-table kinds, stored as design rows of a variant. A `sheet_set` row is `{name, fields}`. A `sheet` row holds
its set, its position and number, its title, its template and style (by hash), its fields, its revision rows and its
viewports. Both are created with the status `new`. A sheet's rows never enter the content key of its drawing's
cache. The layout is in `docs/data-contracts/drawings.md`.

## Place labels: `place_label` (T-275)

A design-table kind, stored as a design row of a variant with the status `new`: a name the 3D view shows at a place, for
orientation. `coypu_design.place_label.PlaceLabel` holds and checks it, `coypu_document.label_rows` stores it:

| Field | Meaning |
|---|---|
| `text`, `detail` | the name and an optional second line, each one line of at most 80 characters |
| `anchor` | `{kind: "lrs", alignment_id, s, y, z}` on a design of its variant, or `{kind: "world", e, n, h}` in the project CRS |
| `height_ref` | of a world anchor: `absolute`, or `ground`, whose `h` the backend read from the bare ground when the command ran |
| `height_m` | how high the label stands above its anchor, 0 to 500 m |
| `category` | `place`, `station`, `stop`, `structure`, `road`, `water` or `note` |
| `colour` | `#rrggbb`, or null for the category's |
| `importance` | 1 to 3; 3 is seen from farthest and keeps its place on the screen before the others |
| `layer` | the row's layer, or empty |

A label on a design follows its edits in the edit's own history entry, as a placed object does (ADR 0022 §6). One whose
station leaves the design is flagged `placement.station_outside` and stands at the design's end; one whose design is
deleted is flagged `placement.alignment_missing` and has no place. A new variant copies its labels onto its own designs,
and `variant.compare` leaves them out, as it does camera paths. `label.model` and `label.names` name what the model and
the context data already hold; those names are read, never stored.

## Service plans: `run_plan` (T-295)

A design-table kind, stored as a design row of a variant with the status `new`: several of the project's runs on one clock.
`coypu_design.run_plan.RunPlan` holds and checks it, `coypu_document.run_plan_rows` stores it:

| Field | Meaning |
|---|---|
| `name` | one line of at most 80 characters |
| `services` | at most 60, which make at most 300 trains together |
| `headway_s` | the diagram marks a train that follows another one closer than this, 120 s by default |

A service has a `run`, its first `departure_s`, `trains` that depart every `repeat_s`, a `colour` and a `name`. A run id does not
outlive a new compute, so the row keeps the run's identity beside its id: the alignment, the trainset, the direction, the
tier and the pattern. `run_plan.list` gives the run each service has now: the stored one, else a run of the same identity,
a current one before a stale one, else none. A plan is no input of the engines, so its commands leave the computed runs
current. A new variant copies its plans onto its own designs, and `variant.compare` leaves them out. `run_plan.tracks`
gives the stations of the derived parallel tracks on their reference, for the time-distance diagram.

## Timetables: `timetable` (T-311)

A design-table kind stored as a service plan is: one design row of a variant with the status `new`, whose `data` is the
whole timetable. `coypu_design.timetable.model` holds and checks it, `coypu_document.timetable_rows` stores it:

| Field | Meaning |
|---|---|
| `name` | one line of at most 80 characters |
| `day_types` | 1 to 20, each a code of 1 to 8 characters and a name |
| `lines` | at most 40: a number, a name, a mode, a colour and one or two directions. A direction has 2 to 200 stops, each with its station, planned running time and dwell, and may name the run that plays it |
| `trips` | at most 5 000: the line, the direction, a number, the day types, the departure, and `times` where they are not the planned ones: a pair of arrival and departure for each stop, null for a stop passed by |
| `blocks` | at most 1 000 vehicle duties: a number, a day type, the depot times and the trips |

Times are whole seconds from midnight of the service day, up to 30 hours. The stored form is one of a kind, so equal
timetables have equal rows: trips in the order of line, direction, departure and number, duties by day type and number,
and `times` null where they equal the planned ones. A direction keeps its run as a service of a plan does, and a new
variant moves it onto its own designs. A timetable is no input of the engines, and `variant.compare` leaves it out.
`timetable.to_plan` makes a service plan of the trips of a window, which is what plays.

## Defined elsewhere

Two ADR 0006 entities live outside this module so that T-110, T-111 and T-113 could proceed in parallel:
`KinematicsRun` in `coypu_kinematics/run.py` (T-111), and `Trainset` in `coypu_kinematics/trainset_def.py`
alongside `VehicleSpec` in `coypu_kinematics/vehicle.py` (T-113).

## Synthetic tram fixture

`backend/tests/fixtures/synthetic/tram_loop.py: build_tram_loop() -> tuple[Network, dict[EntityId,
Alignment]]`. Built entirely in code (no data files): a street `Alignment` feeding a closed terminal-loop
`Alignment`, `Mode.LIGHT_RAIL_TRAM`, 1000 mm gauge with a 1100 mm superelevation base. Four nodes
(`terminus`: `BUFFER_STOP`, degree 1; `street_mid`: plain, degree 2; `loop_entry`: `TURNOUT`, degree 3;
`loop_far_side`: plain, degree 2) and four links; `validate()` returns `[]` for it. Exists to prove the
non-heavy-rail requirement in ADR 0006's consequences section — see `backend/tests/test_multimodal.py`.
