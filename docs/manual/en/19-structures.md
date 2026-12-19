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

## The example families

Builder comes with seven example families. Their values are round numbers made up for the files, not taken
from any standard: import your own families before you rely on a layout.

| Family | Kind | What it is |
|---|---|---|
| `bridge_beam_spans_max30` | bridge | equal spans of at most 30 m on piers, with a 10 m abutment at each end |
| `bridge_frame_single_span` | bridge | one span of at most 20 m between two abutments, no piers |
| `tunnel_single_track`, `tunnel_double_track` | tunnel | a tube with a portal at each end, and the cover it needs over its crown |
| `culvert_box_2x2`, `culvert_pipe_1_2` | culvert | a box or a pipe under the embankment, out past its toes |
| `retaining_wall_l` | wall | a vertical face on the left side instead of the slope |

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

After a placement the corridor's volumes are out of date until the corridor is built again. The new build
sweeps only the structure's range again.

## In the profile and the bands

The profile of the design draws each bridge's deck soffit as a line, its piers as vertical lines down to their
foundations, a tunnel's crown, and a wall's top. Inside a bridge or a tunnel the cut and fill are not shaded,
and the readout says *Cut —* and *Fill —*. The **Structures** band under the profile shows each structure as a
bar over its range, with its kind (see [The profile editor and the plan view](15-profile-and-plan-view.md)).

## In the Inspector

With a design selected, the Inspector lists its structures under **Structures**: the kind and the family, then
the range in metres. **Delete** removes a structure, as one change that Ctrl+Z undoes.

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
