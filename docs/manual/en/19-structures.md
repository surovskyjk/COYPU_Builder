# 19. Structures

[Contents](index.md) · [Česky](../cs/19-structures.md)

A structure stands on a design's track over a range of stations: a bridge, a tunnel, a culvert or a retaining
wall. It is built from a family, which gives its shape and its default values. A bridge or a tunnel takes the
earthworks out of the corridor over its range, a wall replaces the slope on one side by a vertical face, and a
culvert crosses under the embankment. Structures follow every edit of their design.

## Placing a structure

1. Select a design in the Layers panel (see [Editing an alignment](12-editing-an-alignment.md)). With only one
   design in the project, that design is used.
2. On the **Construct** tab, in the Structures group, press **Structure…**. A menu lists the families that
   serve the design's mode, each with its kind, for example *Bridge — bridge_beam_spans_max30*.
3. Choose a family. The status bar asks for the start: click the track in the 3D view where the structure
   begins. The station snaps to the whole metre, and a yellow marker shows it.
4. Move the pointer along the track. A translucent ghost shows the structure the backend lays out between the
   start and the pointer: its deck and piers, its tunnel tube, its culvert or its wall. The ghost turns orange
   when the layout has a warning. Where the family cannot take the range, for example when it is shorter than
   the two abutments, the ghost disappears.
5. Click the end. The structure is placed, as one change that Ctrl+Z undoes.

Press **Esc**, or **Structure…** again, to stop without placing anything. A placement the backend refuses
keeps the start, and the status bar says why.

### The family's parameters

While the tool runs, the **Structure** card beside the Layers panel lists the chosen family's parameters: a
field for each, with its unit, its range in the tooltip and the family's value to start with. Change a value
before or between the clicks: the ghost shows it at the next move of the pointer, and the placement carries
every value that differs from the family's. A value outside the range is not taken; the field keeps the last
good one.

A wall's **Side** is a list. It starts at **From the click**: the wall goes on the side of the track the first
click lands on, left or right of the track's direction. Choose **Left** or **Right** to place it there
wherever you click.

![The Structure card under the Layers panel with the parameters of noise_wall_3m, its side at From the click](../img/19-parameters.png)

## The example families

Builder comes with twelve example families. Their values are round numbers made up for the files, not taken
from any standard: import your own families before you rely on a layout.

| Family | Kind | What it is |
|---|---|---|
| `bridge_beam_spans_max30` | bridge | equal spans of at most 30 m on piers, with a 10 m abutment at each end |
| `bridge_frame_single_span` | bridge | one span of at most 20 m between two abutments, no piers |
| `tunnel_single_track`, `tunnel_double_track` | tunnel | a tube with a portal at each end, and the cover it needs over its crown |
| `tunnel_single_track_lined` | tunnel | the single-track tube with a lining 0.5 m thick outside its face |
| `culvert_box_2x2`, `culvert_pipe_1_2` | culvert | a box or a pipe under the embankment, out past its toes |
| `retaining_wall_l` | wall | a vertical face on the left side instead of the slope |
| `noise_wall_3m` | wall | panels 3 m high on posts every 4 m, 4 m beside the track's axis |
| `cut_and_cover_box` | tunnel | a rectangular box built in an open cut and covered again, with portals |
| `underpass_box_single_track` | culvert | a box under the track for a path, 4 m wide and 3 m high |
| `underpass_box_road` | culvert | a wider box under the track for a road, 8 m wide and 4.5 m high |

## What a structure does

- **A bridge** has an abutment at each end and equal spans between them, as few as its largest span allows.
  Each pier stands on a foundation below the ground. Between the abutments the corridor has no cut or fill:
  the cross-sections there are marked *structure*, and the volumes leave them out. The abutments keep their
  earthworks.
- **A tunnel** has a portal at each end, and no earthworks between them. Where the ground above its crown is
  less than the cover the family needs, the layout warns with the stations of that stretch.
- **A culvert** leaves the earthworks as they are. It crosses the track at its start station, turned by its
  skew, and reaches past the toes of the embankment. It needs a built corridor to find those toes.
- **A wall** replaces the slope on its side by a vertical face, from the formation edge to the ground, with the
  freeboard above it. The volumes use the walled cross-section. It needs a built corridor too.

- **A noise wall** stands beside the track at its offset from the axis, on the ground of the corridor there
  (the top of a fill slope or the side of a cut), with posts at equal spacing over its range. It leaves the
  earthworks as they are.
- **A tunnel's portals**: the example tunnels and the cut-and-cover box have a headwall at each end, framing
  the opening, with two wing walls splayed back into the slope. A family without the headwall values has
  plain ends.
- **A tunnel's lining**: a bored tunnel's profile is the face of its lining. A family that gives
  `lining_thickness_m` has a lining that thick outside the face: the 3D view, the plan, the IFC export and the
  cross-section show it with its thickness, and the quantities list its volume as `structure.tunnel.lining`.
  Without it the lining is its face alone.
- **A cut-and-cover box** is a tunnel with a rectangular inside: walls, roof and floor. The cover check uses
  the top of its roof. Its layout reports the **backfill**, the volume of soil put back over the roof up to
  the ground, which the quantities list as `structure.tunnel.backfill`.
- **An underpass** is a culvert with an inside to walk or drive through: a deck slab under the track, two
  walls, a floor and four wing walls. It crosses at its start station, as a culvert does, with the same checks,
  and the floor of its opening lies under the rail by its formation depth, its deck and its clear height.

After a placement the corridor's volumes are out of date until the corridor is built again. The new build
sweeps only the structure's range again.

## In the profile and the bands

The profile of the design draws each bridge's deck soffit as a line, its piers as vertical lines down to their
foundations, a tunnel's crown, and a wall's top. Inside a bridge or a tunnel the cut and fill are not shaded,
and the readout says *Cut —* and *Fill —*. The **Structures** band under the profile shows each structure as a
bar over its range, with its kind (see [The profile editor and the plan view](15-profile-and-plan-view.md)).

## In the cross-section

At a station where a structure stands, the cross-section panel draws the parts the section cuts, filled by
their material: a bridge's deck and, at a pier, the pier; a cut-and-cover box's roof, floor and walls, with the
backfill above it; a wall; a culvert's barrel, cut along its centre line. At a tunnel's portal the section cuts
its headwall, with the opening left out, and its wing walls, also where they reach past the tunnel's own
range. A lining with a thickness is drawn as a filled ring around the track; a lining without one goes around
the track as a thick outline, so the track shows inside it. On a bridge the section shows the track on the
deck: the rails, the sleepers and the ballast standing on the deck's top, without the formation and the
earthworks the section has elsewhere. A bridge or a tunnel on a track beside the design, such as a twin
track's deck, is cut and filled too, with its own name. A legend in the panel's lower left lists each
structure and its materials. A click on a part, or near a lining's outline, selects the structure, as a
click in the 3D view does.

On a sheet, a part thinner on paper than the drawing style's limit (1 mm in the example styles) is filled solid
in its pen's colour instead of hatched, as thin sections usually are: a 0.2 m noise wall is a solid band at
1:500 and hatched at 1:50. The legend shows the solid fill with the part's name. A cross-section sheet draws
the track on a bridge's deck as the panel does, without the formation and the earthworks.

## In the Inspector

With a design selected, the Inspector lists its structures under **Structures**: the kind and the family, then
the range in metres. **Delete** removes a structure, as one change that Ctrl+Z undoes.

**Edit** opens the structure above the list: its family, its start and end station, and its parameters, as
the tool shows them. Each change shows as the ghost in the 3D view. Stations snap to the whole metre, as they
do when placing. **Apply** changes the structure as one change that Ctrl+Z undoes, and its checks run again;
a change the backend refuses keeps the form open with the reason. **Cancel**, or **Esc**, leaves it as it was.

![A noise wall's edit in the Inspector, its end moved 20 m on, and the edit's ghost in blue over the wall](../img/19-edit.png)

## Importing a family

The family menu of **Structure…** ends with **Import family…**. Choose a family file (`.yaml`, schema
`coypu/structure/1`): Builder checks it as it checks the example families and keeps its text in the project.
The menu then lists it under **Imported**, and it places as any other family. A file that cannot be used is
refused with the reason in the status bar. Importing the same file twice adds nothing, and Ctrl+Z undoes an
import.

## When the design changes

A structure follows its design. Drag a PI upstream of a bridge, and the bridge's range moves with the stations
of the track under it, in the same change, which one Ctrl+Z undoes. Its piers are laid out again on the new
track, and the corridor's next build sweeps the old and the new range.

A structure is never deleted by an edit:

- When an edit pushes its range off the track, it is kept and marked *Its range left the track*. It is not
  drawn and does not change the earthworks until an edit puts its range back on the track.
- When its design is deleted, it is kept and marked *Its track was deleted*. Undoing the deletion brings it
  back as it was.

## In the project file

A project keeps the text of each family its structures use, so it opens on another computer without the
family files. A structure can also name an imported model; until model import is available, such a placement
is refused.

---

Previous: [Library and placement](18-library-and-placement.md) · [Contents](index.md) · Next: [Systems by
rule](20-systems.md)
