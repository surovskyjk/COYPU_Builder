# 23. Measuring

[Contents](index.md) · [Česky](../cs/23-measure.md)

The measure tool reads distances, paths, areas and a point's place on a design, in the 3D view and in the plan
view. Every value comes from the backend in full precision: the station, the offset and the height above the
top of rail are read on the design's track with its cant, and lengths are given to the millimetre. Measuring
changes nothing in the project, and the results are not saved with it.

## Starting the tool

Press **M**, or **Measure** on the **Model** or the **Review** tab. A panel opens in a free corner of the 3D view, and the status
bar says what to click. Press **Measure** again, or Esc twice, to leave the tool. M works wherever the file
shortcuts do (see [Keyboard](11-keyboard.md)).

## The four modes

| Mode | What you click | What it gives |
|---|---|---|
| **Distance** | two points | the length, the horizontal length, the rise and the grade (‰) |
| **Path** | a polyline; Enter or a double click ends it | the length and the horizontal length of all its sides |
| **Area** | the corners of a polygon; Enter or a double click closes it | the horizontal area (m²) and the perimeter |
| **Offset** | one point | its station, its offset from the design's axis and its height above the top of rail, with the cant there |

Offset reads the point on the design chosen in the panel's **Design** list; the selected design is chosen when
the tool starts. In the other modes each point is read on the nearest design within 20 m, when there is one.

While you move the pointer, a cross follows it, a line joins the points placed so far to the point under the
pointer, and a card beside the pointer shows the running value: the backend's reply for that point, about
thirty times a second or more. The card's title says what the point snapped to.

## Snapping

The panel's boxes choose what the point under the pointer snaps to, in this order:

1. **Attach**: an attach point of a placed object within 0.5 m.
2. **Ends**: the start or the end of a bridge, tunnel, culvert or wall within 3 m. The point lies on the
   design's axis at the top of rail at that station.
3. **Track**: the nearest track within 20 m. Its station is rounded to **Step** (0 keeps it); with **Axis** the
   point moves onto the axis, offset 0.

A point that snaps to nothing stays where the pointer is. **Height** chooses the height a snapped point takes:
the pointer's, the top of rail (on the canted rail plane), the formation, or the ground. Where that height is
not available, for example where no terrain covers the point, the pointer's height is kept and the card says
why.

The pointer is read on a level plane at the height of the camera's focus, which in the 3D view is usually on
the track.

## Typing a length or an angle

With a point placed, in Distance, Path and Area, type a number to set the length of the next side (horizontal,
in metres). Tab switches to the angle (degrees clockwise from north) and back. The next point lies at that
length along the pointer's direction, or along the typed angle, level with the last point; with only an angle
it lies at the pointer's distance along it. Enter takes the point. Backspace removes the last typed character,
then the last point.

## The results

Each finished measurement is added to the panel, newest first, with its main value in its title and the
station, offset and height of its points on the design. **Copy** puts one result on the clipboard as text,
**Copy all** every result, and **Clear** removes them. The results stay until you clear them or open another
project.

## Keys

| Key | Does |
|---|---|
| M | Starts or ends the measure tool |
| Enter | Ends a path or closes an area; with a typed value, takes that point |
| Double click | Ends a path or closes an area |
| Backspace | Removes the last typed character, then the last point |
| Tab | Switches between the typed length and the typed angle |
| Esc | Cancels the measurement in progress; a second Esc leaves the tool |

---

Previous: [Sections and earthworks](22-sections-and-earthworks.md) · [Contents](index.md) · Next: [Quantities and
cost](24-quantities-and-cost.md)
