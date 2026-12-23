# T-273 — Richer item geometry and materials: cones, spheres, text, and a palette of paints and lights (backend, client palette)

**Milestone:** Phase 4, assets. **Depends on:** T-270 on the integration branch. **Blocks:** T-280, T-281, T-285.
**ADRs:** 0016 (definition language), 0022 (placement; amended here), 0025 (looks).
**Estimate:** small to medium, S–M.

## Context

A catalogue item is made of boxes, cylinders, extrusions, sweeps and imported models. A sign needs text and
coloured faces, an insulator and a lamp need cones and spheres, and today a name outside a short list draws grey.
Signs, signals, level crossings and street furniture all build on what this task adds.

## Contract

1. **New primitives** in `coypu/item/1` (the schema's major stays 1; the additions are optional):
   - `frustum {radius_bottom, radius_top, height, segments}` about z from z = 0; one of the radii may be 0 (a cone).
     Smooth side normals.
   - `sphere {radius, segments, rings, from, to}`: a part of a sphere about z between two polar angles
     (default the whole sphere), closed by a flat cap where it is cut (a dome, a lens).
   - `tube {radius, inner_radius, height, segments}`: a ring about z (a pipe, a lamp hood, a ring border).
   - `text {value, height, depth, align, max_width}`: raised letters in the (y, z) plane facing −x, `height` the
     capital letter's height, `align` left, centre or right, `max_width` narrowing the text when it is longer. `value`
     is a text, or the name of a **text parameter**.
   - `plate {outline, thickness, corner}`: a board in the (y, z) plane facing −x: a rectangle, circle, triangle,
     diamond or a polygon, with rounded corners.
2. **Text parameters.** An item's `parameters` may hold a text (`station_name: {text: "Praha", max_length: 40}`), so
   a placement can override it like a number. The placement, the mesh key, `object.mesh`, the Inspector's parameter
   form and the export carry it. A text that is not one of the item's is refused as an unknown parameter is.
3. **Glyphs.** The letters come from Noto Sans (already shipped by `io-drawings`, OFL): a tool writes the outlines
   of the Latin letters with Czech diacritics, the digits and common signs, flattened and with their holes, to a
   data file of `coypu_design.placement`, with its licence line. No font is read at run time, and `design` stays
   pure. Triangulation handles holes (letters such as A, O, 8).
4. **Materials.** One documented list of names, the same in the client's `object_meshes.gd`,
   `presentation_materials.json`, `io-render`'s `materials.json` and `shared/materials.json`:
   - paints: `paint_white`, `paint_black`, `paint_red`, `paint_blue`, `paint_yellow`, `paint_green`, `paint_orange`,
     `paint_grey`, `paint_dark_grey`, `paint_brown`;
   - `retro_white`, `retro_yellow`, `retro_red`, `retro_blue` (sign faces, slightly brighter);
   - `galvanised`, `cast_iron`, `aluminium`, `glass` (see-through), `plastic_black`, `porcelain`, `rubber`;
   - lamps: `lamp_red`, `lamp_yellow`, `lamp_green`, `lamp_blue`, `lamp_white` (they glow) and `lamp_off`.

   Every existing name keeps its look.
5. **Volumes and exports.** `volume` holds for every new solid (text included), so the quantities, IFC and glTF
   exports take them with no change of their own; IFC writes them as tessellations.

## Deliverables

`coypu_design/placement` (`item.py`, `primitives.py`, a new `glyphs.py` with its data file), the glyph tool in
`tools/`, the four palettes, `docs/data-contracts/placement.md`, an amendment to ADR 0022, tests.

## Acceptance criteria

1. Each primitive: closed, outward winding, its volume within 1e-9 of the formula of its polyhedron; refused with a
   key for a bad size. The text "ŽĎÁR 8" is closed, has its holes, and its height is the capital height.
2. A text parameter overrides in a placement, changes the mesh key, and round-trips through the project file.
3. The palettes agree (the existing shared-material test, extended to the new names).
4. The library thumbnail of an example item that uses all of them is viewed.
5. `placement.md` shows each primitive with a short example: the asset tasks are written against it.

## Out of scope

Textures on items (T-278), the signs themselves (T-281).

## As built

Everything in the contract is built. `docs/data-contracts/placement.md` holds the exact syntax of each primitive,
the text parameters, the material names and an example item of all of them, which a test loads from the page.

- **Where things are.** The loader and its checks are in `item.py`, the plate's outlines and rounded corners in the
  new `outline.py`, the letters' layout and the triangulation of faces with holes in the new `glyphs.py`, the triangles
  in `primitives.py`. `glyph_data.py` is a Python module and not a file read at run time, because `design` does no I/O.
- **Shapes the contract left open.** `outline` is one key of `rectangle {width, height}`, `circle {radius, segments}`,
  `triangle {width, height}` (point up), `diamond {width, height}` or `polygon [[y, z], ...]`. A plate goes from x = 0 to
  x = thickness and a text from x = 0 to x = -depth, so letters at the plate's own position stand on its face. A sphere's
  `from` and `to` are angles from +z. An arc of a rounded corner has a point every 22.5 degrees at most.
- **Letters.** Noto Sans **Bold**: 338 characters (Latin, Latin-1, Latin Extended-A, common signs), curves flattened to
  7 of 1000 units, 86 KB. A letter has 20 to 330 triangles. `max_width` narrows the letters and keeps their height.
- **Text parameters.** `{text, max_length}`; `ParamValue = float | str` runs through assemblies, the object and generator
  rows, the mesh key and the wire. `catalogue.list` gives `dimension: "text"`, the text in `text` and a new
  `max_length`. `value` naming a number parameter is refused, because it is a mistake and never a text. An assembly
  passes a text by its own parameter's name or as `{text: ...}`; the assembly editor shows a text in double quotes.
- **Materials.** 27 new names. `object_meshes.gd` gained `SURFACES` (metallic, roughness, emission), and the shared table
  an optional `emissive`; the glTF writer writes it, and `alphaMode: BLEND` for glass. `rubber` drew the default grey
  until now and is nearly black, as the contract asks: the starter `crossing_deck` changes its look by it.
- **Fixed on the way.** `item.at()` raised a `TypeError` whenever a refusal passed its `path`, so an expression of the
  wrong dimension came out as a crash; it now comes out as `placement.expression`.

