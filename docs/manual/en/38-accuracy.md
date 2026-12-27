# 38. How accurate is it?

[Contents](index.md) · [Česky](../cs/38-accuracy.md)

For engineers who take numbers out of COYPU Builder. Every number below was measured by a second method that
shares no code with the program. The whole list is in
[the accuracy budget](../../data-contracts/accuracy.md).

| What you read | Largest error found | Good enough for |
|---|---|---|
| Coordinates of a track, its stations and heights | under 0.001 mm | setting out |
| Radius, bearing, cant, end of a turnout, platform edge | under 0.001 mm | setting out |
| Height in a vertical curve | the program draws a parabola: up to 0.8 mm from a circle | setting out |
| Contact wire at a support | 0.4 mm across, 7 mm in height on a steep grade | design; the installer adjusts it |
| Parallel track inside a transition | 0.3 mm; 5 mm in a tram curve of R 25 m | laying track |
| Volumes of earthworks and layers | none that matters; the terrain model decides | a bill of quantities |
| LandXML, IFC, DXF, CSV and glTF files | under 1 mm at the rails, mostly under 0.001 mm | handing over |
| What the 3D view shows | under 1 mm within 30 km of the base point | looking and measuring |

## Lengths on the map and on the ground

**Stations and design lengths are lengths on the map**, not on the ground. The map projection stretches or
shrinks them, and so does the height above the sea. Select nothing and the Inspector shows the project's
**Map scale**: −118 mm/km means that a kilometre on the ground is 118 mm shorter on the map. In the Czech
Republic it lies between about −190 and 0 mm/km. A 300 m bridge in Prague is 38 mm longer than its stations say, so
order its steel by the ground length. The [measuring tool](23-measure.md) shows the ground
length beside the map length when they differ by more than 1 mm.

## Heights

The Inspector also names the project's **Height system**. The Czech grid implies Bpv; type another name if your
heights are in another system. The name goes to the files and the sheets, and no height is changed. When a terrain or a
model you import uses another system, or does not say which, the program warns you and says how far apart the two
usually are. A height from a satellite receiver with no conversion is some 45 m too high.

## The setting-out table

**IFC ▾ › Setting-out table…** on the **Model** tab writes a table for the surveyor as a workbook, a CSV or a PDF: the main points
of the plan, the profile and the cant, points at an interval, or both. Choose the axis, the rails or offsets
such as `-2.5; 3` (left is positive), the number of decimals, and whether to write E and N or the positive Y and
X of the Křovák grid. A sheet rounds heights to a centimetre, so give the surveyor this table, not the sheet.

![The Setting-out table window, with the map scale and the height system in the Inspector](../img/38-accuracy.png)

## What to watch

- **Coordinates converted from GPS (WGS 84) are good to about 1 m.** This is the limit of the published
  conversion. Terrain, imagery and surveys for a design should come in the national grid.
- The terrain is as good as its source: a public model is some decimetres off, whatever the program does with
  it.
- A parallel track on a steep grade in a curve follows its main track's height at the same station. On a tram's 60 ‰ it
  can be 0.2 m off the plane of the first track. Give the second track its own profile there.

---

Previous: [Cables and their wiring](37-cables.md) · [Contents](index.md)
