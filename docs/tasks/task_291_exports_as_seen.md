# T-291 — Exports that look like the model: glTF colours, materials, trenches

**Milestone:** Phase 4, exchange. **Findings:** F422, F423, F436, F315, F308 (its glTF part), F402. **Depends on:** T-278, T-282. **ADRs:** 0013, 0024.

## Contract, in this order (cut from the end)

1. **glTF colours (F422).** `baseColorFactor` is linear in glTF: convert every standard colour of `shared/materials.json` from sRGB, as T-278 does for
   project materials. A test compares written factors with the formula for three materials. The Blender path reads the same file: check that
   its picture does not become darker than the client's (its importer converts back), and correct it if it relied on the mistake.
2. **glTF from the app (F308).** The Export dialog offers glTF with what `export.gltf` takes (range, layers, terrain yes or no), as a job with progress and
   Cancel, and says what the file leaves out.
3. **Export issues in the dialog (F315).** After any export the dialog lists the export's issues (message, count, object), and a click selects the object.
4. **Trenches (F436).** An open cable trench gets an IFC earthworks cut with its volume; a wiring scheme prints titles, not names with underscores.
5. **Materials (F423).** An object's own material is written for a swept system too.
6. **Lamps in Blender (F402)** glow as in the client.

## Acceptance criteria

1. Tests per item; the glTF validator checks the project already has still pass; the IFC tests pass with their counts updated by reason.
2. A capture of the Export dialog after an export with issues.
3. A Blender still before and after item 1 if Blender is on this PC (the project's own runner finds it); otherwise say so.

## As built

- **Colours.** `gltf_scene.read_materials` converts the table's sRGB colours to linear; `gltf_textures` uses the same
  function, and so do the colours an imported model brings. The offline renderer read the same mistake: its base colour is
  linear too, so its pictures were too light. They are now darker than before and match the client; the bridge itself did
  not change.
- **Lamps.** `shared/materials.json` has `emissive_strength` (2.0 on the five lamps, the client's energy). The file
  carries it as `KHR_materials_emissive_strength`. There is no bloom round a lamp in the offline renderer.
- **Issues.** `ExportIssueDTO` (key, message, args, count, up to 100 objects by kind, id and name) is in the answers of
  `gltf.export` and `ifc.export`; `export.model_dxf`'s `left_out` rows have `objects`. The client's `ExportIssues` list
  shows them in the IFC, glTF, DXF model and drawing dialogs. A click selects an object; in the drawing dialog it shows the
  sheet. The IFC dialog's lines of unmapped kinds and of notes became rows of this list.
- **glTF dialog.** **Export glTF…** is in the **IFC** menu of the **Model** tab. The range is the whole variant or a
  stretch of one alignment, so `gltf.export` got the extent `along`. The menu button's caption is still "IFC": a longer one
  takes the tab below its 150 px reserve at 1280 px. A polygon and the cameras stay with the MCP server.
- **Junctions.** A junction that does not solve is an issue of a glTF export; before, it refused the whole export.
- **Trenches.** A route's open trenches are one closed `IfcEarthworksCut` (`TRENCH`) that voids the existing ground and
  holds the `cable.trench.*` quantities. A route with no carrier is no longer deferred.
- **Wiring scheme.** An object that still has its item's name is printed with the item's title ("Feeding cabinet 100"); a
  name the user gave is printed as it is.
- **Swept systems** take their object's own materials, by part or for all parts.
- **Left out.** An imported model's own colours are linear in its file, and the app draws them as sRGB, so it shows them
  too dark. The export follows the app; the import is not changed here.
