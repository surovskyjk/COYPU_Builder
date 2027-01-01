# 26. IFC

[Contents](index.md) · [Česky](../cs/26-ifc.md)

COYPU Builder writes the design as an IFC 4.3 file that other BIM programs read: its georeferencing, its spatial
structure, the alignments, the track and its courses, the earthworks, the structures, the junctions and the
placed objects, with their stages and properties. It checks the file offline, so you know it is valid before you
send it. It reads the alignments of an IFC 4.3 file back as alignments you can design from, and it shows another
party's IFC model as context in the view.

## The IFC menu

The menu **IFC ▾** closes the **Model** tab. It has four commands, which are also on the **Project** tab, the exports in
**Export ▾** and the import beside **Import…**:

- **Export IFC…** opens the export dialog.
- **Export glTF…** writes the 3D model for a viewer or another 3D program (see
  [Exporting glTF](#exporting-gltf)).
- **Setting-out table…** writes the points of a track for the surveyor (see [How accurate is it?](40-accuracy.md)).
- **Import IFC alignments…** reads the alignments of an IFC 4.3 file into the project.

## Exporting

**Export IFC…** opens a dialog with these fields:

- **Save to**: the full path of the `.ifc` file, with **Browse…** to pick it. A path without its folder, or a name
  that does not end in `.ifc`, is refused before anything is written. The file must be outside COYPU Builder's
  own source folder.
- **Variant**: one variant per file. The preferred variant is chosen; choose another to export it instead.
- **Terrain**: off by default. When on, the terrain inside the corridor of the tracks is written too, widened by
  the buffer beside it (1 to 5 000 m, 50 m by default), as tiles.
- **Sleepers**: **None** by default. **Each sleeper as an element** writes every sleeper as its own element,
  which makes the file much larger.
- **Validate after export**: on by default; the file is checked as soon as it is written.

Press **Export**. When the file already exists, a second question asks whether to replace it; **Keep the existing
file** stops without writing anything. While the export and the validation run, a line under the fields shows
their progress, and **Cancel** stops them: a cancelled export writes nothing, and a cancelled validation leaves
the file written but not checked.

When the export is refused, for example because the project has no coordinate reference system, the dialog
says why in one sentence and stays open, so you can change a field and try again.

### The result

The dialog stays open with the result:

- the number of products written and the file's path;
- a list of what was left out or changed, when there is anything: each row has its reason, its count and the
  object. Click an object to select it; close the dialog to see it in the view and the Inspector. Kinds of object
  with no IFC class are in this list; without any, the dialog says **Every kind is mapped.** Sheets and sheet sets have no IFC class, so the export leaves them out and says
  so once: drawings are exported as PDF and DXF (see [Drawings](25-drawings.md)). An alignment segment shorter
  than 1 mm, such as the grade left when a design's last VPI stands a micrometre before its end, is merged
  into the segment before it, so the alignment reads back, and a row counts the segments merged;
- the findings of the validation, grouped by layer. Each finding is one sentence, with the GlobalId of the
  element it concerns. Press the copy button beside a GlobalId to copy it, then find that element in another
  program. **No findings: the file is valid.** says the file passed every check.

The status bar repeats the number of products and whether the file is valid.

## Exporting glTF

**Export glTF…** writes one `.glb` file with the colours the app shows. Its fields:

- **Save to** and **Existing file**: the full path; an existing file is replaced only when you tick the box.
- **Variant**: the variant you work in is chosen.
- **Range**: **The whole variant**, or **Along** one alignment, between two stations and widened by a margin on
  every side (200 m by default). Alignments are offered for the variant you work in.
- **Content**: the layers to write. **Terrain** is off by default, because it makes the file much larger.

**Cancel** beside the progress line stops the export, and no file is written. The result lists what the file leaves out
in the same way as the IFC export. A glTF file never holds cables, place labels, trees and shrubs, or the imagery on the
ground.

The exports of the **Drawings** tab list their issues in the same way: **Export…** by sheet, and **Model as DXF…** by
object.

## Validation

The validation reads the file back and checks it in three layers:

1. **The schema's rules**: every entity, attribute and rule of the IFC 4.3 schema.
2. **The structural rules**: every GlobalId is unique, every element is contained once in the spatial structure,
   every property has the type its set expects, and no custom property set uses a prefix the standard reserves.
3. **The alignments read back**: every alignment of the file is read by the same reader as **Import IFC
   alignments…**. After an export, the alignments read back must match the ones written to within 1e-9 m.

The same check runs without the app, on any IFC file:

```text
coypu-builder-backend ifc validate <file> [--json]
```

It prints one line per finding (its layer, its key, the GlobalId and the sentence) and the count of each key, or
with `--json` one JSON object. Its exit code is 0 for a valid file, 3 for a file with findings and 2 when the
file is missing or cannot be read. A file checked from the command line has no project beside it, so its third
layer reports only the alignments the reader refuses.

## The IFC class of an object

Every object the export writes gets an IFC class and, where the class has one, a predefined type. They come
from one of three places, in this order:

1. **Your override**, set in the Inspector.
2. **The item's own class**, which an item of the library declares.
3. **The mapping table**, the class the export gives each kind of object.

Select a placed object, a junction or a design: under **More properties** the Inspector shows its **IFC** section with the class, the
predefined type, where they come from, and the GlobalId the export writes for it, with **Copy**.

To change the class, search the list of IFC 4.3 classes under **Override the class**, pick one, then pick a
predefined type from the class's list, which ends with **USERDEFINED**. **Apply** sets the class and the type on
the selected objects in one step you can undo. **Reset** clears your override, so the item's class or
the mapping table applies again. A class or type the schema does not allow is refused with a sentence that
names it, and nothing changes.

The GlobalId of an object does not change when you move it, change its parameters, put it in a stage or change
its class, so another program can follow it from one export to the next.

## Importing alignments

**Import IFC alignments…** asks for an IFC 4.3 file and reads its alignments into the project, each with its
horizontal and vertical layout, its cant and the chainage breaks of its stations. An imported alignment is like
one imported from LandXML: derive a design from it to edit it.

Importing the same file again asks whether to replace the alignments imported from it before. **Replace and show
the changes** replaces them and opens the change report: one item per segment that was added, changed or removed,
named by its layout and its number, with its type before and after in its tooltip. The designs derived from the
replaced alignments stay as they are.

A new project can also start from an IFC file: in **New project…**, choose **From IFC 4.3 alignments**, pick
the file and the coordinate reference system, and the project starts with a design derived from the alignment
you pick.

## IFC models as context

Another party's IFC model, a station building or a bridge for example, can be shown in the view as context. In
**Import…**, choose **Models** and the IFC file. Each element of the model becomes one context object, keyed by
its GlobalId, placed by the model's map conversion or, when it has none, by an insertion point you give. Context
objects are shown in the view, but never exported.

---

Previous: [Drawings](25-drawings.md) · [Contents](index.md) · Next: [Review topics](27-review-topics.md)
