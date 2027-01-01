# 18. Library and placement

[Česky](../cs/18-library-and-placement.md) · [Contents](index.md)

The **library** holds the objects you can put into a project: equipment such as masts and signal posts,
furniture such as benches and bollards, structure parts, and vegetation. You place one object at a time, a
row of objects along a track, or a scattered group in an area. An object placed on a track keeps its station
and offset, so it follows when you edit the track.

All of it is on the ribbon's **Model** tab:

| Button | Does |
|---|---|
| **Library** | Shows or hides the library panel |
| **Place** | Places the chosen item, one object at a time |
| beside **Place**: **Array** | Places the chosen item along a track at a spacing |
| **Scatter** | Scatters the chosen item in an area |
| **Import…** | Brings a 3D model of your own into the library (see [Importing a model](#importing-a-model)) |
| **Label** | Puts a name into the 3D view (see [chapter 4](04-viewport-and-navigation.md#names-in-the-3d-view)) |
| **Snap ▾**: **Track** | Snaps the pointer to the nearest track within 20 m |
| **Attach** | Snaps to an attach point of a placed object within 0.5 m, such as a mast's bracket |
| **Height** | The height an object is placed at; its tooltip names the current one |

A pack of items, rules and sections comes in with **Import pack…** on the **Project** tab (see [Catalogue packs and layout
rules](33-catalogue-packs.md)).

## The library panel

Beside the 3D view the panel sits below the Layers panel; with the panels over the 3D view it opens under the
**Library** button. It lists every item with a small picture, its title and its licence. The titles are in the
language of the interface, English or Czech. A long title takes two lines and ends in an ellipsis. Point at the
item to read it whole, with the item's own name, such as `platform_lamp_double`, and the pack it comes from. The
name is what rules and assemblies use; the title is only for reading. An item of your own may carry a `title`
with both texts, and without one the library shows its name with spaces.

- **Search the library** keeps the items whose title, name, kind, description, licence, group or search words
  contain every word you type. It reads the titles in both languages, with or without accents: *návěstidlo* or
  *navestidlo*.
- The two lists filter by **kind** (equipment, furniture, structure parts, vegetation) and by **mode**
  (heavy rail, tram, trolleybus, service road).
- The third list, beside **Favourites**, filters by **group**: track, platform, **Signals**, **Signs**, street, vegetation.
- The **star** marks an item as a favourite. Favourites come first, and **Favourites** hides the rest.
  Favourites are kept in your settings, so they are there the next time you start the application.
- Click an item to choose it for the tools; double-click it to choose it and start **Place**.
- **New assembly…** and **Edit assembly…** open the assembly editor (see
  [Building an assembly](#building-an-assembly)).

The pictures are drawn the first time an item is shown and kept, so the list opens quickly afterwards.

## Signs and signals

![The library filtered to the signals, each picture showing the signal's head](../img/18-signals.png)

**Signs** holds speed, distance, gradient, whistle, stop and station name boards; **Signals** holds main, distant
and shunting signals. They are made up for no particular country; the Czech pack brings the Czech set (see
[The Czech heavy-rail pack](35-czech-pack.md)). Their pictures show the face.

- **The words on a sign** are parameters in the Inspector: select the sign, type the new text, such as `80` or
  a station's name, and press Enter. A name too long for its board is narrowed; widen the board to keep its
  letters. A station name board stands along the platform: turn it by 90° when you place it.
- **What a signal shows** is its **Aspect**: choose it from the list, for example *stop*, *clear* or *caution*.
- **While a run plays**, a main signal the train has passed shows stop, and one ahead of it shows clear. It counts
  the signals on the train's own track that face the train. This is only a picture: the signal you select shows
  its own aspect, and at the start of the run they all do. Turn it off with **Signals follow the train** under Objects in the Layers panel.

### The built-in equipment

| Group | Items |
|---|---|
| Track | fixed and friction buffer stops, a wheel stop, a fouling point marker, a point machine, a hand lever, a rail lubricator, heating and signalling cabinets, a section insulator, a tensioning weight |
| Platform | two shelters, a canopy, benches with and without a back, a bin, lights with one and two arms, a clock, a display, a ticket machine, a timetable case, a tactile strip, a railing, steps, a ramp |
| Street | street lamps, a bollard, a fence and its gate, a noise barrier and its escape door, a guard rail, a screen for a bridge over wires, a grit box |
| Vegetation | a spruce, a lime, a birch and a simple tree |

Their sizes are round examples, not standards. Each has a few parameters, such as a length or a height, with a
least and a greatest value; a value outside them is refused with both numbers. A shelter, a bench or a cabinet has its
front on the right of its length, so on the left of a track with no turn it faces the track. To furnish a whole
platform at once, use [Furniture of a platform](20-systems.md#furniture-of-a-platform).

## Importing a model

**Import…** brings a 3D model of your own into the library as a new item: a glTF file (`.gltf` or
`.glb`), an OBJ file with the colours of its MTL file, or the elements of an IFC file.
A model shows the colours of its file.

1. Click **Import…**, then **Choose…** the file, or type its full path.
2. **Up axis** and **Unit** say how the file is drawn. Leave them on *The format's own* unless the model
   comes in lying on its side or at the wrong size: glTF and OBJ files are read y-up in metres, IFC files
   z-up in metres.
3. **Name** is the item's name in the library, in small letters, digits and underscores; left empty, it is
   the file's name. **Kind** files the item under a kind. **Placed** says whether an object of it stays
   where you put it (*Anywhere*) or keeps its station and offset on a track (*Along a track*). **Height** is
   the height it is placed at.
4. Type the **Licence**, such as `CC-BY-4.0`, and the **Attribution**, who made the model. Both are
   required: they go with every object made of the model into the saved project, and the library shows the
   licence beside the item.
5. Click **Import**. A bar shows the import reading the file, then storing it in the project. **Cancel**
   stops it, and nothing is stored.

When it is done, the dialog closes, the library opens, and the new item is chosen in it with its picture,
ready for **Place**, **Array** or **Scatter**. The import and the new item are steps of the history, so
**Undo** takes them back.

When the import is refused, the dialog says why and stays open, so you can correct it. An empty licence or
attribution is marked at its field. A damaged file, a model that needs a glTF compression extension such as
Draco, or a model whose data lies outside its own folder each have their own message. Nothing is stored
when a model is refused.

A model can have up to 5 000 000 triangles, 512 MiB of data and 64 levels of nested parts. Textures are
not drawn: each material keeps its colour.

## Building an assembly

An **assembly** is a group of library items that are placed together, such as a mast on its foundation with
a cantilever and its insulators. You build one in the **assembly editor**: **New assembly…** below the
library list opens it on an empty assembly, and **Edit assembly…** (or a right click on an assembly's row)
opens the chosen assembly.

The editor has three columns:

- **Parts** lists the parts, each under the part it is attached to. Below it, the library's items and
  assemblies; **Search the library** keeps those whose name contains every word you type.
- **Preview** shows the assembly in its own 3D view. Drag with the left mouse button to turn the view,
  with the right or middle button to move it, and use the wheel to zoom. Each **attach point** is drawn as
  three short lines: red x, green y and blue z. Click a part to choose it; it is highlighted in orange.
  **Text** shows the assembly's text (see below).
- The right column shows the chosen part, or the assembly itself when no part is chosen.

To add a part, drag an item or an assembly from the list onto the preview. The first part needs no
point: it becomes the assembly's root. Every later part attaches to an attach point of a part already
there. While you drag, the points are marked, and the one nearest the pointer is highlighted when the
pointer is within 0.5 m of it; the line above the view names the pair, such as *Attach by base to
mast.bracket*. Drop it there. A part attaches by its own point *base*, or *root* when it has no *base*.
Dropped away from every point, the part is not added.

For a chosen part, the right column shows:

- **Name**: type a new name, in small letters, digits and underscores, and press Enter. A new part takes
  its item's name until you rename it.
- **Attached**: the point it is attached to, and its own point.
- **Rotation**: turns the part about the z axis (blue) of its attach point. The two arrow buttons turn it
  by 15°, or by 5° with Shift held; you can also type the angle and press Enter.
- **Parameters passed down**: the parameters of the part's item. Empty, a parameter keeps the item's
  default, shown in grey. Type a value with its unit, such as `8 m`, or an expression of the assembly's
  parameters, such as `mast_height` or `mast_height + 0.5 m`, and press Enter. The arrow menu beside a
  parameter fills in one of the assembly's parameters. A text, such as the name on a board, stands in double
  quotes: `"Praha"`.
- **Remove part** removes the part. A part that others are attached to cannot be removed until they are.

With no part chosen, the right column shows the assembly's own **Parameters**: change a value and press
Enter, or type a name and a value and click **Add**. An empty value removes the parameter.

The **Text** tab shows the assembly as it is saved. Every change in the parts, the preview or the right
column shows there at once, and the lines it did not change are kept exactly as they were, comments
included. You can also type in it: the name, the description, the licence and the attribution are changed
there. **Apply** (or Ctrl+Enter) checks the text and makes it the assembly's; **Revert** shows the
assembly's text again.

When a change is refused, such as an expression that is not valid, a point that is not there, or a part
over the limit of 256 parts, the editor says why under the view and keeps the assembly as it was; the field
shows its old value, and the Text tab marks the line of the part. A text refused on **Apply** is marked at
the line and column that are wrong.

**Undo** and **Redo** (Ctrl+Z and Ctrl+Y) step through the changes made in the editor. **Save to project**
(Ctrl+S) adds the assembly to the project's library, written in its standard form; it is one step of the
project's history, so the project's **Undo** takes it back. The library then shows it, chosen and ready for
**Place**, **Array** or **Scatter**. **Save as file…** writes the same text to a `.yaml` file. Closing the
editor with changes not saved asks first.

Saving the built-in **catenary_mast_assembly** unchanged gives the same assembly, so the library keeps
one; saved with a change, it becomes a new assembly of the project.

## Placing one object

1. Choose an item in the library and click **Place**.
2. Move the pointer over the view. A see-through copy of the object, the **ghost**, shows where it would
   stand. The card beside the pointer says what it snapped to, the station (km), the offset and the height
   on the track, or E, N and H away from a track, and the turn.
3. Press **R** to turn it by 15°, **Shift+R** by 5°. Press **H** to change the height reference.
4. Click to place it. **Ctrl+click** places it and keeps the tool for the next one. **Esc** ends the tool.

The ghost turns orange when the chosen height reference is not available at that point, for example the
ground where no terrain is loaded.

**Height reference.** **H** goes through: the item's own default, the top of rail, the formation, the
ground, and the pointer's height. The Height button's tooltip names the current one.

## An array along a track

1. Choose an item, for example a catenary mast, and click **Array**.
2. Click the start on the track, then the end.
3. Move the pointer to the side the objects go on: the side and the offset follow the pointer. The ghost
   shows every object of the row.
4. Type the **spacing** in the card: a number in metres, such as `60`, or a table by the smallest curve
   radius, such as `0: 45; 2000: 60` (45 m where the radius is under 2000 m, 60 m elsewhere). Press Enter in
   the field to use it.
5. Press **Enter** to place the row. **Esc** ends the tool.

The card shows the stations, the side and offset, and how many objects the row has.

## Scattering in an area

1. Choose an item, for example a tree, and click **Scatter**.
2. Click the corners of the area. **Backspace** removes the last corner.
3. Press **Enter** to close the area (it needs at least three corners).
4. Set the **density** (objects per hectare), the **minimum distance** between them and the **seed** in the
   card. The same seed always gives the same layout.
5. Press **Enter** again to place them.

## Selecting and moving an object

Click a placed object to select it. The Inspector shows its placement, its parameters and, when a row or a
scatter made it, the settings of that row or scatter. Type a value and press Enter to change it; a change of
a row's spacing or a scatter's density places the whole group again. A parameter that is a text, such as the
name on a board, has a text field: type the new text and press Enter, and the letters change.

The selected object has **handles**:

| Handle | Colour | Moves |
|---|---|---|
| Station | red | Along the track; the offset and the height stay |
| Offset | green | Across the track; the station and the height stay |
| Height | blue | Up and down |
| Plane | yellow | An object away from tracks, across the ground |
| Turn | purple | Turns an object away from tracks |

Objects on a track have the station, offset and height handles; objects away from tracks have the plane,
height and turn handles. While you drag, the ghost shows where the object goes; releasing places it there.
**Esc** during a drag puts it back.

## When the track changes

An object on a track keeps its station, offset and height on it. When you drag a PI or change the track in
any other way, those objects move with the track in the same step, and one **Undo** puts the track and the
objects back. Objects away from tracks, such as a fence, stay where they are.

If an object's station is no longer on its track, it is kept where it was and the Inspector says so; move it
onto the track. If its track is deleted, the object is not drawn until you move it onto another track.

## Layers

The Layers panel has an **Objects** group with one row per kind that has objects, such as **Structure parts**
or **Vegetation**. The eye hides or shows them.

## Keyboard

| Key | Where | Does |
|---|---|---|
| R, Shift+R | Place | Turns the object by 15° or 5° |
| H | Place | Changes the height reference |
| Enter | Array, Scatter | Places the row; closes the area, then places the scatter |
| Backspace | Scatter | Removes the last corner |
| Esc | Every tool | Ends the tool, or cancels a handle drag |
| Ctrl+Z, Ctrl+Y | Assembly editor | Undoes or redoes a change of the assembly |
| Ctrl+S | Assembly editor | Saves the assembly to the project |
| Ctrl+Enter | Assembly editor, Text | Applies the typed text |
| Delete | Assembly editor, Parts | Removes the chosen part |

---

Previous: [Checks](17-checks.md) · [Contents](index.md) · Next: [Structures](19-structures.md)
