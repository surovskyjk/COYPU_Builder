# Materials with images (T-278)

A material of the project is a definition `coypu/material/1`: a colour, how it answers light, and up to three
images. The project puts it in place of a material name it draws, such as `ballast`, or on one placed object.
The code is `coypu_design/materials/` (the schema, the images' checks), `coypu_server/material_views.py` and
`material_commands.py` (the methods), and `client/addons/coypu_viewport/view_looks/textured_materials.gd` (what
is drawn).

## The definition

```yaml
schema: coypu/material/1
name: Paving stones
base_colour: [1.0, 1.0, 1.0]
roughness: 0.9
metallic: 0.0
opacity: 1.0
glow: 0.0
images:
  colour: texture:<sha256>
  normal: texture:<sha256>
  roughness: texture:<sha256>
size_m: 1.0
mapping: surface
licence: CC0-1.0
source: where the images are from
```

| Field | Range | Meaning |
|---|---|---|
| `base_colour` | 0 to 1, sRGB | multiplies the colour image; the colour itself without one |
| `roughness`, `metallic`, `opacity` | 0 to 1 | a roughness image multiplies `roughness`, read from its red channel |
| `glow` | 0 to 16 | the light it gives, in its own colour |
| `images` | roles `colour`, `normal`, `roughness` | a normal image has its green upward (OpenGL) |
| `size_m` | 0.01 to 1000 | the length one image covers, both ways |
| `mapping` | `world`, `surface`, `item` | below |
| `licence`, `source` | required | what the images may be used for, and where they are from |

The stored text is canonical (`material_text`), so equal materials have one SHA-256. A pack's file names an image
by its path from the file's folder; the import replaces the path with `texture:<sha256>`.

## The images

An image is a PNG or a JPEG of at most 4096 pixels a side and 16 MB. The backend reads it as far as the checks
need: a PNG's chunks with their checksums and the length of its unpacked data, a JPEG's segments up to its end
marker. A lossless or arithmetic-coded JPEG is refused, because a client may not decode it. Nothing is decoded to
pixels.

The bytes are kept unchanged as the `blob` row `texture:<sha256>`, once however many materials name them, with
the media type as `dtype` and `[height, width, length]` as `shape`. A save keeps an image while a definition or a
step of the history names it. The file's path is stored nowhere, the history included.

## The methods

| Method | What it does |
|---|---|
| `material.list` | the materials with their uses, the override map, and the names to offer |
| `material.inspect {path}` | the images a file or a folder would give, by role, and a name |
| `material.image {sha256, part}` | an image's bytes, in parts of 8 MiB |
| `material.import {path, licence, source, …}` | makes a material of a file or a folder |
| `material.set {sha256, …}` | changes one; its uses move to the changed definition |
| `material.remove {sha256}` | removes one and its uses |
| `material.use {name, sha256}` | puts it in place of a material name; null takes it away |
| `object.set_material {ids, sha256, name}` | gives objects their own, for one of their materials or for all (`*`) |

In a folder, an image's name ends in its role: `_color`, `_normal` or `_roughness`, with a few common spellings.
Each command is one undo step. The override map is the project setting `materials.map`. An object keeps its own
map in its row as `materials`, which an object without one does not have.

## What is drawn

The names are looked up from the specific to the common:

| Drawn thing | Names |
|---|---|
| track, junctions | `ballast`, `sleeper` (also the turnout's bearers, `bearer` first), `rail` |
| roads and paved crossings | `road`, then `asphalt` |
| corridor | the surface's code: `top`, `slope`, `berm`, `ditch`, then `grass`; `formation`, then `gravel` |
| structures | `structure`, then `concrete` |
| placed objects | the object's own, then the item's material name |

A corridor that is out of date keeps its warning colour. The terrain and the context are not dressed.

- **`world`** projects the image along the three axes of the base point's frame. The shader adds the render
  origin modulo `size_m`, worked out in float64, so the image stays on its place when the render origin moves.
- **`surface`** runs along the offset and the station, in metres, that the track, the roads and the corridor carry
  on their vertices. An item has no stations, so there it is `item`; a structure has none either: `world`.
- **`item`** projects along the axes of the item's own frame, so the image moves with the object. The track, the
  roads and the corridor have no such frame, so there it is `world`.

One shared material serves every mesh that uses a definition with one mapping, in both looks. The engineering look
draws the colour image, the presentation look all of them. From 40 to 160 lengths of the image away, its colour
fades to its mean, so the repeats are not seen.

The images' textures are counted with their mipmaps and never exceed 256 MiB. When they would, the largest are
halved until all fit, and the Materials page says how many.

## Exports

[glTF](gltf-export.md) carries the images of `surface` materials on the track, the junctions and the corridor, and
of `surface` and `item` materials on placed objects. A `world` mapping has no coordinates a file could carry, so
such a surface keeps the colour it was made with. The offline renderer reads the same file and table.
