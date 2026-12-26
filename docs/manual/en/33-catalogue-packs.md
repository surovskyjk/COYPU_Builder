# 33. Catalogue packs and layout rules

[Contents](index.md) · [Česky](../cs/33-catalogue-packs.md)

A catalogue pack brings a whole set of definitions into a project at once: sections, items, assemblies, layout
rules and rule packs. This chapter imports one, then uses what packs make possible: platforms of different
heights in one project, a portal over two tracks, catenary masts that keep off a platform, main and shunting
signals with their own approach distances, kilometre and hectometre posts, and a double-track section that
follows the real second track.

The examples use the repository's synthetic pack, `backend/tests/fixtures/synthetic/packs/basic`. Its values
are round numbers made up for the tests, not taken from any standard or catalogue.

The app also comes with packs of real values, the Czech packs: see
[The Czech packs and where their values come from](35-czech-pack.md).

## What a pack holds

A pack is a folder, or a ZIP of one, with any of six subfolders. Each holds definition files of one kind:

| Folder | Kind | Schema |
|---|---|---|
| `sections/` | sections (see [Sections and earthworks](22-sections-and-earthworks.md)) | `coypu/section/1` |
| `items/` | catalogue items (see [Library and placement](18-library-and-placement.md)) | `coypu/item/1` |
| `assemblies/` | assemblies | `coypu/assembly/1` |
| `layouts/` | layout rules (see [Systems by rule](20-systems.md)) | `coypu/layout/1` |
| `rules/` | rule packs (see [Checks](17-checks.md)) | `coypu/rules/1` |
| `materials/` | materials and their images (see [Materials and textures](36-materials-and-textures.md)) | `coypu/material/1` |

Files are `.yaml` or `.yml`. A ZIP may hold the folders at its root or under one top folder. Files
outside the six folders, such as a `README.txt`, are listed as ignored and not read. The pack's own files at
its root, a `README.md` and any `*.recipe.yaml`, are not read and not listed.

## Importing a pack

![The Import pack dialog over the Model tab: the pack's folder name, its counts by kind (1 section, 6 items, 3 assemblies, 7 layout rules and 1 rule pack), the rule packs' mode, no conflicts, and Make its rule packs active ticked](../img/33-pack-summary.png)

1. Press **Import pack…** in the **File** group of the **Home** tab (at 1280 pixels it is in the group's
   **More ▾** menu), in the **Library** group of the **Model** tab, or at the bottom of the library panel.
2. Press **Choose…** and pick the pack's folder or its ZIP. The **Pack** field shows the folder's name; hold
   the pointer over it for the whole path. Click into the field to see or type the whole path, and press Enter.
3. The dialog reads the pack and shows its summary:
   - how many definitions of each kind it holds;
   - the modes its rule packs serve;
   - how many it holds that the project already has, unchanged;
   - the files it ignores;
   - its conflicts.
4. A **conflict** is a definition with the same kind and name as one in the project, but another text. Each
   conflict has its own row, named by its kind and name, with three choices:
   - **Keep the project's**: the pack's definition is left out.
   - **Replace with the pack's**: the project's objects and generators that used the old definition use the new
     one, and keep their GUIDs.
   - **Rename the pack's**: the pack's definition comes in under a free name such as `pack_km_post_2`, and the
     pack's assemblies and rules that use it follow the new name.
5. Tick **Make its rule packs active** to make each of the pack's rule packs the active one of its mode. The
   layout rules of those modes run again.
6. Press **Import**.

The whole import is one command: **Undo** (Ctrl+Z) takes all of it back. The pack is copied into the project, so
the project opens on another computer without the pack.

Every file is checked before anything changes. If one file does not load, nothing is imported, and the dialog
names that file and the reason, for example:

> The pack's file layouts/pack_posts.yaml does not load, so nothing was imported: offset: …

A pack that holds two different definitions of one name, or two rule packs for one mode while **Make its rule
packs active** is ticked, is refused the same way.

## Platforms of different heights

A platform rule can carry its own height and edge offset. Without them it reads the active rule pack's
`platform.height_above_rail_m` and `platform.edge_offset_m`, so all platforms of a mode had one height before.
With them, a low platform and a high one stand in one project:

```yaml
schema: coypu/layout/1
name: pack_platform_high
kind: platform
mode: heavy_rail
parameters:
  width: 4 m
  height_above_rail: 0.76 m
  edge_offset: 1.7 m
places:
  section: pack_platform_canopy      # an assembly: a slab and a canopy
limits: []
```

The pack's `pack_platform_low` is the same with 0.55 m, a 1.65 m edge offset and a plain slab. Place each with
**Platform ▾** and **Platform** in the **Systems** group (see [Systems by rule](20-systems.md)): the dialog lists the pack's rules
beside the built-in one. The `section` role may place an assembly. It gets `length` and `width`, and the height
and edge offset when it declares them.

## A portal over two tracks

A catenary rule that also places a `portal` and runs on two track ranges builds a portal at each support: two
masts and a beam, with droppers to each track. In the **Catenary** dialog, pick one range on each track. The
supports march along the first track by the span rule. Each portal gets:

- `track_offset`, the second track's offset from the first;
- `left_y` and `right_y`, where its masts stand, `mast_offset` beyond the outer track on each side;
- `contact_height` and `system_height` from the rule, and each track's stagger.

The portal definition takes only the parameters it declares. Each track gets its own contact wire.

Two more inputs apply to catenary and portals. The **Catenary** dialog sets them under **Mast offsets by
station range** and **Keep masts off platforms and structures** (see [Systems by rule](20-systems.md)), and
`generator.create` and `generator.set` take them as inputs (see [Command-line tools](08-command-line-tools.md)
and the MCP tools):

- `offsets`: a mast offset per station range, `{design, s_from, s_to, offset}`. Masts outside every range keep
  the rule's `mast_offset`.
- `avoid: true`: a mast that would stand within `clearance` (1 m unless set) of a platform or a structure on
  its track moves, back to just before it when the span allows it, else forward past it. The reply lists each
  move, from where to where.

## Main and shunting signals

A signals rule may name its type, `signal_type: main` or `signal_type: shunting`. It then reads its type's limit,
`signals.main.approach_distance_m` or `signals.shunting.approach_distance_m`, from the active pack in place of
`signals.approach_distance_m`. The synthetic pack's rule pack sets 200 m for main signals and 50 m for shunting
signals, so the two rules place their signals at different distances before the same points.

## Kilometre and hectometre posts

![A kilometre post beside the track: a white board with a black cap on a grey post, its station, 1, written on the board](../img/33-post-kilometre.png)

A `posts` rule places a kilometre post at every 1000 m and a hectometre post at every other 100 m of a track
range, `offset` from the track on the rule's side. The rule's `kilometre_every` and `hectometre_every` change
the spacing, and a rule without a `hectometre` role places kilometre posts only. Each post's board shows its
station in kilometres on both faces: `1` at 1000 m, `1.1` at 1100 m. A post item that declares `station` gets the
station in metres. The station goes with the post into the exports: the IFC export writes it as the post's
`COYPU_Design.Text` property, and the glTF export as `text` in the extras of the post's node.

![A hectometre post: a yellow board with a red cap, its station, 1.1, written on the board](../img/33-post-hectometre.png)

Once a pack with a posts rule is in the project, place the posts with **Posts** in the **Systems** group (see
[Systems by rule](20-systems.md#posts)). The dialog makes the same generator as `generator.create` with the
rule's name:

```json
{"kind": "rule", "ref": "", "spec": {"kind": "rule", "rule": "pack_posts",
 "inputs": {"tracks": [{"design": "<design id>", "s_from": 0, "s_to": 1200}], "side": 1}}}
```

Kilometre posts only add `"roles": ["kilometre"]` to the inputs, and another item for a role
`"places": {"kilometre": "<item>"}`.

## A gauge from a drawing

A rule pack's `gauges` are lists of points, but a gauge is often drawn. **Import gauge…** turns a drawn outline
into a named gauge of a rule pack the project holds (see
[Sections and earthworks](22-sections-and-earthworks.md#a-gauge-outline-from-a-drawing)).

## Sign materials

Items may name four sign materials: `sign_white`, `sign_yellow`, `sign_red` and `sign_black`. The pack's posts
use them: the kilometre board is white with a black cap, the hectometre board yellow with a red cap. The
presentation look (see [Presentation and output](28-presentation-and-output.md)) keeps their colours, as it does
for any material it has no family for.

## A double-track section

A section can name its other track:

```yaml
other_track:
  target: other_track    # the role a component follows
  side: right            # where the other track lies: left, right or either
  spacing: track_spacing # the length parameter that is the spacing
```

- **Side.** On the right, the section is mirrored: every component's left and right swap. One file serves either
  side. With `either`, the section is written for the left and takes the side of the bound track itself.
- **Spacing.** At each station, the section takes `track_spacing` from the bound track's real offset. Every
  parameter that depends on it, such as the bed between the tracks, follows the real track.
- **Where it is missing.** Where the second track begins or ends inside the region, one track is laid on the rest.
- **The check.** The declared spacing, the parameter's value or a region's override, becomes a check: where the
  real offset differs from it by more than 5 mm, **Double-track spacing** (`earthworks.double_track`) gives a
  warning with the station range.

A design that is only bound as another design's other track has no section regions of its own. The earthworks
and drainage checks do not list it separately: the design that owns the regions sweeps its earthworks. If that
design has no corridor build, the checks list it as not checked, by its name, for example "Maximum cut slope:
no corridor of Track 1 is built yet".

---

Previous: [A tram line from a blank project](32-a-tram-line.md) · [Contents](index.md) · Next: [Section
targets and picking the corridor](34-targets-and-picking.md)
