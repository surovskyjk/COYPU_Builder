# ADR 0031 — Cables: routes laid on the designs and the ground, cables as links between placed objects

Status: accepted (2026-12-23, T-282). It builds on ADRs 0016 (definition files and their hashes), 0018
(sections), 0019 (keyed messages), 0021 (rule packs), 0022 (placed objects), 0024 (drawings) and 0027
(quantities). It amends none of them.

## Context

Signals, lamps, rail lubricators, switch heaters and the overhead line all need cables. A designer draws where
the trench runs, says which cabinet feeds what, and needs three things from it: the lengths and the earthworks,
a trench that shows in the cross-section and in the drawings, and a scheme of the wiring. The trench moves with
the track, and the feeds follow the objects.

## Options compared

| Option | For | Against |
|---|---|---|
| Cables as free 3D polylines | nothing to resolve | every edit of the track leaves them behind; no station, so no section and no crossing |
| A cable per consumer with its own geometry | no shared object | ten cables in one trench are ten trenches, dug ten times |
| **A route (geometry) and cables (links with a range on it)** | one trench, any number of cables; the length, the section, the scheme and the quantities read the same two things | two entities; a cable's length depends on the route, the design and the ground |
| A network of nodes and edges with routing | finds the shortest way itself | needs a topology the user must draw first; out of scope for the first version |

## Decision

1. **A route is an ordered list of pieces** (`cable_route`). A piece runs *along* a design over a range at an
   offset, *across* it from one offset to another, or through plan *points* on open ground. Each piece names a
   route type, a `coypu/cable_route/1` definition held by its SHA-256: a trench, ducts, a trough, a crossing
   under the track, or a line on poles. The gap between two pieces belongs to the later one.
2. **A cable is a link** (`cable`): its system, its type as free text, its cores, its route, and the placed
   object at each end. It has no geometry. An end's chainage is the route's nearest point to its object, unless
   the cable names a chainage itself.
3. **Nothing derived is stored.** Lengths, chainages, issues and meshes come from the designs, the ground and
   the objects as they are. A design edit moves the stations of the pieces as it moves the sections' and the
   structures', in the same undo step.
4. **A cabinet, a chamber, a lamp, a marker post is a placed item**, not a new kind of entity. Its role is read
   from its IFC class, so an imported or a project's own item can feed or be fed.
5. **The rule that connects objects makes cables, not a generator.** It adds one cable to each object, or one
   loop through all, as one undo step. A pair already joined on the route by a cable of the same system gets
   none, so it is run again after more objects are placed. The cables are then the user's to change.
6. **The checks are pure functions served with `cable.list`.** They need no build and no station grid, and they
   compare with limits of the active rule packs (`cables.cover.min`, `cables.under_track_cover.min`,
   `cables.separation.min`, `cables.track_distance.min`, `cables.foundation_distance.min`). Of several active
   packs the strictest limit counts. A limit no pack gives is listed as not checked. Since T-317 the full check run
   and its report hold them too, by the same functions and the same choice of limit.
7. **The scheme is laid out by the backend**, as every drawing is. For each system the cabinets form a tree, a
   cabinet's feeds take contiguous rows in the order of their stations, and a loop closes around its own rows.
   Trees of contiguous rows have no crossing, so only two loops that share an object can cross. The layout
   depends on the ids' order and the stations alone: an edit elsewhere leaves it as it was.
8. **What lies in the ground is a layer.** The app draws troughs and poles as solids, and the trenches, the
   pipes and the cables over the terrain while the Cables layer is on, and always in X-ray.

## Consequences

- One route carries every system: a cable of another system in the same trench is checked for its distance by
  the spacing of the route's type, not by a drawn position. Which cable lies where in the trench is by the
  order of the systems, then of the ids. Power and control cables keep that spacing as far as the width allows,
  while cables of one kind move closer; in pipes each of the two kinds has pipes of its own when there are two.
- The current of a consumer is stated and reported. Loads, voltage drops and protection are not computed.
- A route has no branch. A branch is a second route from a chamber, and a cable lies in one route.
- A cable over two routes and a chamber on a route as a node of it are left for later.
- In IFC a cable is a cable segment and a route's trough, pipes and poles one cable carrier. The open trench is
  not exported as an earthworks cut.
