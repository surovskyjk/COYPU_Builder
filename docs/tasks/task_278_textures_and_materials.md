# T-278 — Materials with textures: import an image, make a material, put it on surfaces and assets (backend, client)

**Milestone:** Phase 4, presentation. **Depends on:** T-273, T-277. **ADRs:** 0014 (blobs), 0016, 0022, 0025.
**Estimate:** medium, M.

## Contract

1. **A material definition** `coypu/material/1`: name, base colour, roughness, metallic, opacity, glow, and optional
   images: colour, normal, roughness (PNG or JPEG, up to 4096 px a side, 16 MB, stored once as blobs by content), the
   **size in metres** one image covers, a mapping (`world` triplanar, `surface` along a corridor's station and offset,
   `item` in the item's frame), a licence and a source line. Imported from a file or a folder (images named like
   `*_color`, `*_normal`, `*_roughness` are recognised), listed, edited, removed; part of catalogue packs.
2. **Where it goes.** An override map in the project, `material name → material definition`, for the names the items,
   corridor surfaces, track, structures and roads already use ("ballast", "concrete", "asphalt", "grass", "sleeper", …),
   and an override on one placed object. One undo step each. Without an override, all looks as today.
3. **Drawing.** The client builds one shared material per definition for both looks: the Engineering look takes the colour
   image and size, the Presentation look all images with the normal and roughness. Triplanar mapping stays still when the
   render origin shifts (float64 anchor taken modulo the image's size). Mipmaps, anisotropic filtering, a colour that
   fades to the image's mean with distance. Texture memory counted, at most 256 MB, images above that scaled down with a
   message.
4. **Interface.** A "Materials" page in the Library: tiles rendered as a lit sphere, "Import texture…" with a preview
   where the size in metres and the mapping are set against a 1 m grid, "Use for ▾" with the surface names, and "Material…"
   in the Inspector of an object.
5. **Built-in set.** Six small seamless images made by a tool in the repository from noise (ballast, concrete, asphalt,
   grass, paving stones, brick), each under 200 KB, CC0, as an example pack, so that the feature shows at once.
6. **Exports.** glTF carries the images and factors of `item` and `surface` mapped materials; others keep the colour. The
   offline renderer reads the same table where its material format allows it, else the colour.

## Acceptance criteria

1. Backend: the definition's refusals (size, type, a broken image), blobs shared, the override's undo, the project file and
   pack round trips, the exact-set tests.
2. Client: the mapping does not move over an origin shift; the memory cap; the shared material count.
3. A capture `materials_1280`: the page, the import preview, a corridor with textured ballast and paving at a crossing.

## Out of scope

Downloading textures; UV editing; textures on terrain (imagery does that).

## As built

Everything in the contract is built. `docs/data-contracts/materials.md` holds the definition, the methods, the names
and the mappings.

- **Where things are.** The schema and the images' checks are `coypu_design/materials/`, the methods
  `material_views.py` and `material_commands.py`, the exports' table `gltf_textures.py`. In the client,
  `view_looks/textured_materials.gd` chooses every surface's material in one place, `texture_store.gd` holds the
  textures, and `textured_surface.gdshaderinc` is the one shader (opaque and clear).
- **How it is drawn.** A mesh keeps the material it was built with in a meta, and the definition's shared material
  stands in for it, so taking an override away gives the same object back. Without an override nothing is touched.
- **Images are checked, not decoded.** PNG chunks with checksums and the unpacked length; JPEG segments to the end
  marker. A lossless or arithmetic JPEG is refused, because Godot cannot decode it. No new dependency.
- **Identity.** A definition is its text's SHA-256, so an edit makes a new one and moves every use of the old one to
  it, in all variants, in the same undo step.
- **Mapping falls back.** An item has no stations, so `surface` is `item` there; a track, a road or a corridor has no
  frame of its own, so `item` is `world` there; a structure has neither. The roads and the corridor carry offset and
  station as UVs now.
- **Names.** `road` comes before `asphalt`, `bearer` before `sleeper`, a slope's code before `grass`, `structure` before
  `concrete`. A stale corridor keeps its warning colour. Terrain and context are not dressed.
- **Presentation look.** T-277's patterned surfaces are found by the metas it leaves, and a definition's material is
  drawn over the pattern.
- **Private parameters.** `command()` has a `private` set: `material.import`'s path is left out of the history, which is
  saved with the project.
- **Exports.** glTF writes images of `surface` and `item` mappings with `KHR_texture_transform`; a `world` one with
  images keeps the built colour, because the file has no coordinates for it. The offline renderer reads that file and
  the same table. The definitions' colours are written in linear RGB, as glTF asks.
- **Example pack.** `tools/make_example_textures.py` makes the six images from noise, 132 KB each, and `--check`
  compares them. `packs/example_materials` is listed under Import pack…, Bundled.
- **Left out.** An object's own material on a swept system is drawn in the client but not written to glTF. Thumbnails
  of the library's items show the materials as built, because they are kept for other projects too.
