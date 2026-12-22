# 34. Section targets and picking the corridor

[Contents](index.md) · [Česky](../cs/34-targets-and-picking.md)

A section's points can follow lines that are not part of the design: a kerb from a base map, a property line
from a GIS layer, or another alignment's level. A region's slopes can run to one terrain source alone, or to
another design's finished corridor. And once a corridor is built, a click on it in the 3D view or in the
cross-section shows what shapes that part of it, and lets you change it there.

## Points that follow a line

A section file may give a point a target (see [Sections and earthworks](22-sections-and-earthworks.md)):

- `target_offset: {to: kerb, side: left}` places the point at the line named `kerb`, measured across the
  design on its left side. Optional `min` and `max` keep the distance within bounds; past them the point stays
  at the bound.
- `target_level: {to: platform}` sets the point's height to the line's level.

The name is bound in the region. In the Inspector's **Section regions** list, each name the section's points
follow gets a row **Line “kerb”**. Choose an alignment there, or a source with lines: a DXF base map's
polylines, or a GeoJSON or shapefile layer. A base map line without heights serves only `target_offset`.

Where the line is missing, for example beyond its end, the points keep the offsets the section gives them, and
the cross-section panel's footer says so at each such station.

## Where the slopes end

Each region has a **Daylight to** row:

- **Terrain (every source)** is the default: the slopes meet the terrain as before.
- A terrain source's name makes the slopes meet that source alone, for example a new survey.
- Another design's name makes them meet that design's finished corridor, for example the road beside the
  track. A design whose corridor is not built yet is marked **(not built yet)**; build it first.

Where the chosen surface holds no data, the side stays open, as it does when the terrain is missing, and the
cross-section panel's footer says **no data in** and the surface's name.

## Picking the corridor

Build the corridor (**Build corridor** in the cross-section panel). Then hold the pointer over a surface in
the 3D view: a highlight shows the strip of that surface 10 m either side of the pointer, on that side of
the track. Click to select it.

![A slope in cut selected: the Inspector shows what shapes it, and the cross-section the link](../img/34-selected-slope.png)

The Inspector shows the place you clicked:

- the **Region**, the **Section**, the **Station** and the **Link** (its code and side);
- **What shapes it**: the section's parameters that drive that link: `fill_slope` for a slope in fill,
  `cut_slope` for one in cut, a ditch's width, depth and slopes, and for the formation the parameters that
  place its points.

Type a new value, a number with its unit or a formula, and press **Change**. With **This region only** the
value becomes the region's override, as in the regions list; type the section's own value to remove the
override. With **Every region of this section** the section's own value changes. A built-in section cannot
change, so there each region that uses it gets the override. The corridor is built again, and the slope
changes in the 3D view.

The cross-section panel moves to the station you clicked and draws the link as a thick blue line. A click on a
link in the cross-section selects the same place at the panel's station, and the 3D view highlights it.

A click on a bridge, a tunnel or a wall selects that structure, and the Inspector shows it with its edit open,
as **Edit** opens it in [chapter 19](19-structures.md). A click on empty ground clears the selection.

Hidden surfaces are not picked: hide **Corridor** or one of its codes on the **Layers** panel to click
through to what lies behind.

---

Previous: [Catalogue packs and layout rules](33-catalogue-packs.md) · [Contents](index.md)
