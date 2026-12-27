# 37. Cables and their wiring

[Contents](index.md) · [Česky](../cs/37-cables.md)

Signals, lamps, rail lubricators and the overhead line are fed by cables. In COYPU Builder you draw where the
cables run, once, and then say which cabinet feeds what. The lengths, the trench in the cross-section, the
quantities and the wiring scheme follow from that, and they follow the track when you move it.

The **Cables** group is on the **Equip** tab: **Draw route**, **Connect…**, **Scheme** and **Cable table**. In
the Sandbox layout, and where the window is too narrow for them, the four are in one **Cables** menu.

## Drawing a route

Press **Draw route** and click the points of the route in the 3D view or in the plan view. The card beside the
Layers panel shows where the pointer is and takes the route's name and its two types.

- Two points beside one track make a piece along it, at the first point's offset. It follows the track.
- Two points on two sides of one track make a crossing under it at the first point, in the type **Crossings**
  names.
- A point farther than 20 m from every track is joined by a straight line over the ground.

**Enter**, a double click or **Finish** makes the route. **Backspace** removes the last point, **Esc** cancels.

![The Cables layer: a trench beside the track, pipes under it and a trough on the other side](../img/37-cables.png)

The built-in types are trenches of three sizes with a sand bed, cover tiles and a warning tape, ducts, a concrete
trough, pipes under a track and a line on poles. Their sizes are examples. In the Inspector each piece of the
route has its **Type**, its **Offset** and **Depth from**: the track's level, for a trench in the track's own
earthworks, or the ground, for one farther out. **Apply** changes the route in one step.

A trench lies in the ground, so you see it, its pipes and its cables only while the **Cables** layer is on in the
Layers panel, or in the **X-ray** view. Drawing a route turns the layer on. Troughs and poles are always shown.
Click a route in the 3D view to select it: the Inspector shows it, and the table marks its row.

## Cabinets, chambers and what they feed

The library has a feeding cabinet, a signalling cabinet, a heating cabinet for switches, a cable chamber, a
marker post, a street lamp and a rail lubricator. Place them as any other item (see
[The library and placement](18-library-and-placement.md)).

## Connecting

**Connect…** makes the cables between one cabinet and a set of objects:

1. Choose the cabinet, the route and the system.
2. Choose what to connect: the signals, the lamps, the lubricators, the masts or other objects, and the range of
   the design they stand on. The dialog counts them.
3. **One to each object** makes a cable for each. **One loop through all** makes a loop from the cabinet through
   every object and back.
4. Give the cable's type as text, its cores, the slack at each end and the extra length in percent.

One **Ctrl+Z** takes them all back. Run it again after placing more objects: a pair already connected on the
route by a cable of the same system gets no second one.

A cable's length is its part of the route, plus the slack at both ends, plus the extra percentage. The current is
the one you state. The app does not compute loads, voltage drops or protection.

## The table, and what the checks find

**Cable table** lists the routes with their cables, their ends, cores and lengths. A click on a row shows the
route or the cable in the Inspector, where you change or delete it. Under the table is what the checks find:

- a cover less than the least depth, in the ground or under a track;
- power and signalling or telecommunication cables too close to each other;
- a route too close to a track, or to the foundation of a mast, a signal or a lamp;
- a cable with an open end, a route whose track was deleted, and a trench through a bridge or a tunnel.

The least depths and distances come from the active rule pack (see [Checking a design](17-checks.md)). Those it
does not give are not checked, and the table says so.

## In the drawings

The cross-section panel and the cross-section views of a sheet show the trench with its bed, tiles, tape and
cables at the station. A plan shows each system of a route in its colour and line type, with a label and a row in
the legend: power red, telecommunication orange, signalling blue.

**Scheme** shows the wiring scheme on a sheet: the cabinets on the left, and from each its cables to what they
feed, with their names, cores and lengths. The first time it makes a sheet for it. To put a scheme on a sheet of
your own, choose **New viewport ▸ Wiring scheme** there.

The quantities (see [Quantities and cost](24-quantities-and-cost.md)) list the excavation, the sand, the tiles,
the tape, the pipes, the troughs and the poles of the routes, and the cables laid by system.

---

Previous: [Materials and textures](36-materials-and-textures.md) · [Contents](index.md)
· Next: [How accurate is it?](38-accuracy.md)
