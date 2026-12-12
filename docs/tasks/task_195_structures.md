# T-195 — Structures over station ranges: bridges, tunnels, culverts and walls (backend and client)

**Milestone:** P3.M3 Structures. **Depends on:** T-179 Parts A and B (sections, the corridor sweep, volumes,
`corridor.*`), T-191 (items, models, follow), T-175 (bands and profile).
**ADRs:** 0018 (sections and earthworks), 0022 (placement and follow), 0015, 0016, 0013.

## Context

D26: "Bridges, tunnels, culverts and walls are station-range objects on a track that replace the earthworks
there, from a parametric family or an imported model; no structural analysis." P3.M3's exit: "A bridge removes
the earthworks in its range and appears in the profile and the bands."

## Deliverables

- **`coypu_design/structures/`** (pure):
  - `structure/1` families: `bridge`, `tunnel`, `culvert` and `wall`;
  - `layout.py`: spans, piers, abutments, portals, the wall's height along the range;
  - `earthworks.py`: how each kind changes the sweep;
  - a synthetic catalogue: `bridge_beam_spans_max30`, `bridge_frame_single_span`, `tunnel_single_track`,
    `tunnel_double_track`, `culvert_box_2x2`, `culvert_pipe_1_2` and `retaining_wall_l`.
- **`document`:** `structure` entities. A structure is placed on a track over `[s_from, s_to]` with a family
  hash and parameters, or with a model reference (T-192).
- **Server:**
  - `structure.place`, `structure.set`, `structure.delete`, `structure.list`, `structure.get`,
    `structure.preview` (coalesced) and `structure.mesh`;
  - follow, inside design commands (ADR 0022 §6);
  - the corridor sweep and volumes respect structures (contract 3);
  - `alignment.bands` gains a "Structures" row;
  - `alignment.ground_profile` returns structure spans for the profile.
- **Client, a new addon `coypu_structures`:**
  - a tool on the Construct tab: pick a family, then click the start and end on a track, with the ghost from
    `structure.preview`;
  - the meshes;
  - an Inspector section;
  - the profile draws decks, piers and tunnel outlines from `alignment.ground_profile`'s structure spans;
  - the bands strip shows the Structures row.
- **Tests:**
  - `backend/tests/test_structures_layout.py`;
  - `test_structures_earthworks.py`;
  - `test_structure_commands.py`;
  - `client/tests/unit/test_structure_tool.gd`;
  - `client/tests/integration/test_structures_live.gd`.
- **Captures:** `structures.json`.
- **Docs:**
  - `docs/data-contracts/structures.md`;
  - the manual chapter "Structures";
  - the protocol pages.

## Contract

1. **`structure/1`.** It holds:
   - `kind`, `modes` and `parameters`;
   - for a bridge:
     - `max_span_m` (spans are equal and as few as fit);
     - the deck cross-section, a polyline relative to the track's formation;
     - the pier shape and foundation depth below ground;
     - the abutment length;
   - for a tunnel:
     - the profile polyline, relative to top of rail;
     - the portal length;
     - the cover needed;
   - for a culvert: the opening (a box or a pipe), the skew angle, and the length extension beyond the
     embankment toes;
   - for a wall: the side and the height rule (the retained height plus the freeboard).

   All are synthetic. The T-171 caps apply.
2. **Layout is pure:** `layout(family, params, track evaluation, ground profile, s_from, s_to)`.
   - Pier stations, with the spans equal to 1e-9.
   - Pier heights from the deck soffit down to the ground plus the foundation depth.
   - Abutments at the ends.
   - For a tunnel: the portals, and a warning `structure.low_cover` wherever the ground lies less than the
     cover above the crown.
   - For a culvert: its centre line across the track at the station, through the skew, out to the toes of the
     embankment from the corridor.
3. **Earthworks:**
   - **Bridges and tunnels** remove the corridor's earthworks over `[s_from + abutment, s_to − abutment]`, and
     over the tunnel's range minus its portals. The sections there are flagged `structure` (a new flag value
     in T-179's flags), and volumes treat them as no-earthworks spans, the way `no_ground` spans are treated.
   - **Abutments** keep the earthworks.
   - **A culvert** leaves the earthworks and reports its own length.
   - **A wall** replaces the slope on its side by a vertical face over its range. The volume uses the walled
     section.
4. **Follow and regeneration**, as ADR 0022 §6: a structure's range is remapped through edits. It is flagged,
   not deleted, when the range leaves the track. The sweep's span rebuild (T-179) covers the structure's range.
5. **Bands and profile.** The Structures row shows each structure's kind and its range. The profile shows the
   deck soffit line, piers as vertical lines, and the tunnel crown, with all positions from the backend.

## Acceptance criteria

1. **P3.M3's exit.** A bridge placed on Kralupy's design over a 300 m range:
   - the corridor volumes drop by exactly the cut and fill that the sweep without the bridge gives inside the
     cleared range (1e-6 relative);
   - the sections there are flagged `structure`;
   - the bands show the Structures row;
   - the profile's structure spans match;
   - undo restores every volume byte for byte.
2. **Layout:**
   - equal spans that are at most `max_span_m`;
   - pier heights against the ground profile (1e-9);
   - the tunnel's low-cover warning at the right stations;
   - the culvert's length against the corridor toes.
3. **Follow.** A PI edit upstream shifts the bridge's range by `Δ`, and its piers stay on the new track. A
   range pushed off the track is flagged.
4. **Client.** The tool places a bridge with two clicks; its ghost comes from preview, at least 30 times per
   second over a scripted hover; the profile and bands draw the structure; one undo removes it.
5. **Mutants:**
   - the earthworks not cleared;
   - the abutments cleared as well;
   - spans not equal;
   - follow skipped;
   - the profile drawing the pier at the bridge start.

   Each must be killed by a named test.

## Out of scope

- Structural analysis.
- Detailed reinforcement.
- Bridge bearings and expansion joints as objects (later, as items).
- IFC (P4.M2).
