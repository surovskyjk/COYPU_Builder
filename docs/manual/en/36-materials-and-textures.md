# 36. Materials and textures

[Contents](index.md) · [Česky](../cs/36-materials-and-textures.md)

A material of your own puts an image on what the project draws: ballast on the track, paving on a road, bricks on
a wall. It works in both looks of the 3D view, and the images are kept in the project, so it opens elsewhere
without the files.

![A tram crossing with textured ballast and a paved street, with the Materials page of the library open at the left](../img/36-materials.png)

## Importing a texture

1. Open the library (**Model** tab, **Library**) and choose its **Materials** page.
2. Press **Import texture…**, then **Choose image…** for one PNG or JPEG image, or **Choose folder…** for a
   folder. In a folder, the images' names end in `_color`, `_normal` and `_roughness`.
3. Set **Image covers**, the length one image covers on the ground, against the 1 m grid of the preview.
4. Choose the **Mapping**:
   - **Fixed to the ground**: the image runs straight through everything, however the track turns.
   - **Along the track or road**: the image follows the station and the offset.
   - **Fixed to each object**: the image turns and moves with an object.
5. Fill in the **Licence** and the **Source**. Both are required, because the images go with the project.
6. Press **Import**.

An image may have 4096 pixels a side and 16 MB at most. The other fields set the tint, the roughness, the metal,
the opacity and the glow.

The app has six example materials: ballast, concrete, asphalt, grass, paving stones and bricks. On the **Items**
page, press **Import pack…**, then **Bundled ▾** and **Example materials**.

## Using a material

- **For a kind of surface:** choose the material and tick the surfaces under **Use for ▾**. The whole project
  draws them with it. **Slopes** or **Bridges, walls and tunnels** come before **Grass** or **Concrete**, which
  cover the rest.
- **For one object:** select the object and choose the material under **Material** in the Inspector, for the whole
  object or for one of its parts.

Untick the surface, or choose **As it was made**, and the first look is back. Each change is one step of
**Undo**.

The engineering look draws the colour image. The presentation look adds the normals and the roughness. From far
away the image fades to its mean colour, so its repeats do not show.

All images together take at most 256 MB of the graphics card's memory. Above that the largest are drawn smaller,
and the page says how many.

## Editing and removing

Double-click a tile, or press **Edit…**, to change a material. What uses it follows. **Remove** takes it out of the
project, and what used it looks as it did before.

## In an export

A glTF export carries the images of materials that lie along the track and of those fixed to an object. A surface
with a material fixed to the ground keeps its first colour there.

---

Previous: [The Czech heavy-rail pack and where its values come from](35-czech-pack.md) · [Contents](index.md)
· Next: [Cables and their wiring](37-cables.md)
