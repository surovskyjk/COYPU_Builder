# Example materials

Six materials with seamless images to try on ballast, concrete, roads, grass, paving and walls. Released as
CC0.

**Import pack…** in the Library lists the pack. After the import, open its **Materials** page and choose
**Use for** on a material.

| Material | Image covers | Mapping |
|---|---|---|
| Example ballast | 1 m | world |
| Example concrete | 2 m | world |
| Example asphalt | 1 m | world |
| Example grass | 1 m | world |
| Example paving stones | 1 m | along the surface |
| Example bricks | 1 m | world |

`tools/make_example_textures.py` makes the images from noise with a fixed seed: 512 x 512 pixels, the same
bytes on every machine. Its `--check` fails when an image here differs.
