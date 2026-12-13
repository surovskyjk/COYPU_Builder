# 18. Library and placement

[Česky](../cs/18-library-and-placement.md) · [Contents](index.md)

The **library** holds the objects you can put into a project: equipment such as masts and signal posts,
furniture such as benches and bollards, structure parts, and vegetation. You place one object at a time, a
row of objects along a track, or a scattered group in an area. An object placed on a track keeps its station
and offset, so it follows when you edit the track.

All of it is on the ribbon's **Model** tab:

| Group | Button | Does |
|---|---|---|
| Library | **Library** | Shows or hides the library panel |
| | **Place** | Places the chosen item, one object at a time |
| | **Array** | Places the chosen item along a track at a spacing |
| | **Scatter** | Scatters the chosen item in an area |
| | **Import model…** | Brings a 3D model of your own into the library (see [Importing a model](#importing-a-model)) |
| Snap | **Track** | Snaps the pointer to the nearest track within 20 m |
| | **Height** | The height an object is placed at; its tooltip names the current one |
| | **Attach** | Snaps to an attach point of a placed object within 0.5 m, such as a mast's bracket |

## The library panel

In the Engineering layout the panel sits below the Layers panel; in the Sandbox layout it opens under the
**Library** button. It lists every item with a small picture, its name and its licence.

- **Search the library** keeps the items whose name, kind, description or licence contains every word you
  type.
- The two lists filter by **kind** (equipment, furniture, structure parts, vegetation) and by **mode**
  (heavy rail, tram, trolleybus, service road).
- The **star** marks an item as a favourite. Favourites come first, and **Favourites only** hides the rest.
  Favourites are kept in your settings, so they are there the next time you start the application.
- Click an item to choose it for the tools; double-click it to choose it and start **Place**.

The pictures are drawn the first time an item is shown and kept, so the list opens quickly afterwards.

## Importing a model

**Import model…** brings a 3D model of your own into the library as a new item: a glTF file (`.gltf` or
`.glb`), an OBJ file with the colours of its MTL file, or the elements of an IFC file.

1. Click **Import model…**, then **Choose…** the file, or type its full path.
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
a row's spacing or a scatter's density places the whole group again.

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

---

Previous: [Checks](17-checks.md) · [Contents](index.md)
