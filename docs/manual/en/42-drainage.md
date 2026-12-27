# 42. Drainage

[Contents](index.md) · [Česky](../cs/42-drainage.md)

The ditches of a section, the pipes, the drains, the manholes and the outfalls make one network. You draw it in the
direction the water runs. Its lengths, falls and depths follow from the track, the corridor and the ground, and they
follow the track when you move it. The app does not compute how much water runs through it.

The **Drainage** group is on the **Model** tab: **Draw…**, **From the sections** and **Drainage table**. In the Sandbox
layout, and where the window is too narrow for them, the three are in one **Drainage** menu.

## Taking the ditches of a corridor

Build the corridor of a track whose section has a ditch (see
[Sections and earthworks](22-sections-and-earthworks.md)), select the track and press **From the sections**. Each side
gets a link from every high point of its ditch to the next low point. Such a link has no size of its own: when the
section changes, build the corridor again and the link follows. Run it again at any time. It adds only what is new.

## Drawing pipes, drains and ditches

Press **Draw…** and click the points from the upper end to the lower one. The card beside the Layers panel says what you
draw: a pipe, a drain, a ditch, a covered channel, or a culvert that the project has. It also has the part, what stands
at each point, and what the last point is. A blue ghost shows the result before you finish, with the length and the fall
of the last stretch.

- Near a track a point takes a station and an offset, and moves with the track. Its **Depth** is measured from the track's
  level. Elsewhere it is measured from the ground, so a point there needs a terrain or a corridor. You can change the
  depth before each click. An outfall keeps the height it was drawn at, for the stream does not move with the track.
- A point near a manhole, or near the end or a low point of a ditch, snaps to it. At a ditch it takes the ditch's level.
- The corners of a ditch over open ground are not separate points of the network.
- A click on a pipe or a ditch that is there already puts a point on it. Its line and its levels do not change, and you
  can go on drawing from it. The new point has the same kind of level as the two beside it.

A pipe or a ditch has at most 10 km between two points.

**Enter**, a double click or **Finish** makes the path. **Backspace** removes the last point, **Esc** cancels. Each path is
one step for **Undo**.

![A collector beside the track with its manholes, a drain between the tracks, and the drainage table](../img/42-drainage.png)

## What you see

Ditches, channels, gratings and headwalls are always shown. What lies in the ground is shown while the **Drainage** layer
is on in the Layers panel, or in the **X-ray** view: pipes in blue, drains in green, manholes in grey, and white arrows in
the direction of flow. Drawing turns the layer on. Inside the train it is not drawn. The cross-section shows each ditch, trench, pipe and manhole at its
station.

## Changing it

Click a pipe, a ditch or a manhole in the 3D view, or its row in the table. The Inspector shows its levels, its fall and
its depth, and takes its name, its part with its dimensions, its place, and how its levels are set:

- **Height above sea level**: the height itself.
- **Over the track's level**: it follows the track. A value below the track is negative.
- **Over the section's ditch**: it follows the ditch of the corridor.
- **Over the ground**, for the top of a manhole: the cover stays level with the ground.

A pipe may end above the bottom of its manhole: that is its **Drop**. While you type, the ghost and the values show the
result. **Apply** makes the change in one step. **Delete** on a manhole between two pipes joins them into one. A pipe has no
corner between two manholes, so when the manhole stood at a corner, the joined pipe leaves that place and the status bar
says so. A ditch over open ground keeps its corner.

**Kind** makes one point another: water that stands at a low point goes away when its joint becomes an inlet or an
outfall. **Course** lets a pipe between two points of one track run beside the track instead of straight.

## The table, and what the checks find

**Drainage table** lists the pipes and the ditches with the level of both ends, the length, the fall and the part, and the
points with their top, bottom and depth. The rows stand under their kind and part. A dash means that the value is not known, for example without a corridor or
without ground. **Copy as a table** puts both lists on the clipboard for a spreadsheet.

Under the table is what the checks find:

- water that has no way out, or that runs in a circle;
- a pipe or a ditch that rises in the direction of flow, and a low point where water stands;
- a pipe or a manhole that comes out of the ground;
- a ditch or a pipe that a bridge, a tunnel or a retaining wall cuts;
- a point that lost its track, and a ditch whose corridor is not built.

**Run checks** has the same under **Drainage network** (see [Checking a design](17-checks.md)). None of them needs a rule
pack.

The dimensions of the built-in parts are examples. The quantities, the sheets, the IFC file and the glTF file do not have
the drainage yet. Both exports say so and name what they left out.

---

Previous: [Walkthrough](41-walkthrough.md) · [Contents](index.md)
