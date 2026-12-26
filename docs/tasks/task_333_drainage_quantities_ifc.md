# T-333 — Drainage counted, priced and exported (backend, client)

**Milestone:** Phase 4, quantities and IFC. **Depends on:** T-330; T-331 for a culvert's fall. **ADR:** 0024, 0027, 0033 §9. **Estimate:** M, one worker.

## Context

**What the user gets:** metres of pipe by type, manholes by depth, excavation, bedding and filter in the quantities and the estimate, and the network in IFC and the 3D exports.

## Preconditions

`quantities/measures_cables.py`, `io-ifc/elements_structures.py` and `mapping.py` show the same for cables, open trenches (T-291) and culverts.

## Deliverables

`coypu_design/drainage/measures.py`, `quantities/measures_drainage.py`; example prices and WBS rules; `io-ifc/elements_drainage.py`, rows in `mapping.py` and `quantity_sets.py`; the glTF and
DXF model exports; `quantities.md`, `ifc-mapping.md`, `drainage.md`; chapters 24 and 26 (en, cs); tests.

## Contract

1. **Codes**, with part and material in the record's facts and the station range where the element lies on a design:

   | Code | Dimension | Rule |
   |---|---|---|
   | `drainage.pipe.length`, `drainage.drain.length`, `drainage.channel.length`, `drainage.ditch.length` | length | in space, between the inner walls of the nodes; a ditch to the node's point |
   | `drainage.section_ditch.length` | length | the ditch the section has. Never its earth |
   | `drainage.trench.excavation`, `drainage.ditch.excavation` | volume | from the surface of contract 2 |
   | `drainage.trench.bed`, `.surround`, `.filter`, `.backfill` | volume | the pipe's outer volume taken out |
   | `drainage.lining.area` | area | the lined profile times the length |
   | `drainage.manhole.count`, `.depth`; `drainage.inlet.count`, `drainage.soakaway.count`, `drainage.outfall.count` | count, length | `depth` from top to invert less the sump |
   | `drainage.soakaway.excavation`, `drainage.node.excavation` | volume | the outer shape down to the base |

2. **From which surface.** Inside the corridor a trench is dug from the formation or the finished slope, for the rest is in the cut already; outside, from the bare ground. The part of a trench
   inside a manhole's own excavation is not counted twice. Two trenches that overlap are both counted, and the note `drainage.trench_overlap` says where and how much.
3. **IFC** by the table of ADR 0033 §9: one element for each entity with its row's GlobalId; open ditches and trenches void the existing ground as T-291's do; ports at each end, joined
   where a link meets a node (paths `port/<link>/<from|to>` and `port/<node>/<link>`); one `IfcDistributionSystem` for each system, its GlobalId from the path `drainage/system/<outlet id>`.
   A section's ditch has no element of its own: it is part of the cut, and the system says so in a property. The levels, the gradient and the part go into `COYPU_Drainage`. A culvert keeps its element and joins its system.
4. **Prices and WBS.** The example list and the example template get rows for the codes, with made-up values, as they do for cables.
5. **Coordinates and stages** as for every other element. glTF and the DXF model have the layer `drainage`.

## Invariants

One source of numbers (ADR 0027 §1). GlobalIds are functions (ADR 0024 §4). No number of a project without drainage changes. A culvert's quantities keep their codes.

## Acceptance criteria

1. Every volume against a prism computed in the test by other means: a straight pipe on a slope, in the corridor and outside, with a filter, at a manhole.
2. The cut of a corridor with and without its ditches in the network is the same to the bit.
3. Totals equal the sum of their parts by each grouping; a split by stations is exact.
4. The exported file passes the offline validation, reads back with positions within 1 mm, and its ports form the network `drainage.list` gives. Two exports are byte-identical.
5. The price list and the WBS cover every new code, by the tests that pin them.

## Out of scope

Shoring, dewatering of the excavation, haul. A property of flow (T-336).

## Verification

The quantity, estimate, price-list, WBS, IFC (`--extra ifc`) and scene-export tests, both scenarios, the lint and message gates.

## Report back

One table with the quantities of the example network; any IFC type a common viewer does not show.
