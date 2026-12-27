# 28. Presentation and output

[Contents](index.md) · [Česky](../cs/28-presentation-and-output.md)

COYPU Builder makes pictures and videos of the design from the live 3D view: stills, 360° panoramas and videos
along camera paths. Everything is drawn in real time by the same view you work in, so a picture shows the design
as it is now.

## The presentation look

The view has two looks. The **engineering** look is the working view: plain colours, the editing overlays, a
light that does not change. The **presentation** look draws the scene for showing it: a sky, the sun at the
project's place and time with its shadows, softer edges and the terrain and context drawn farther out. Choose the
look in the view mode menu (the mode button in the **View** group, **Realistic ▾**), under **Look**. **Show editing
overlays** in the same menu adds the handles and labels to either look.

In the presentation look each surface is drawn as what it is: the ballast as stones, grass with its blades and
patches, asphalt with its grit and worn places, concrete with its joints and stains, timber with its grain. Where
the terrain carries no imagery it is grass on flat ground and bare earth on steep faces. The patterns fade into a
plain colour with the distance.

The trees of the context are drawn as several species in either look: limes, oaks, maples, birches and poplars
among the broadleaved trees, spruces, pines and firs among the conifers. The species is only a picture. The data
tell broadleaved trees, conifers and shrubs apart and nothing more, and each tree keeps its shape because it comes
from the tree's place. In the presentation look the trees sway a little in the wind; they stand still in VR, in
the pictures and videos you make, and when Windows is set to show no animations.

![The presentation look: houses and trees of several species beside a track, over ground without imagery](../img/28-trees-and-surfaces.png)

### The surroundings

The presentation look and the VR look ([chapter 30](30-vr-review.md)) draw the land around the line as one would see it:

- **The grass** is dry in one place and fresh in another, and drier on slopes. A steep face, such as the side of a
  cutting, is bare soil. A place keeps its tone however far you travel.
- **A building** has a row of windows to each storey of about 3 m, a plinth and a door in its longest wall. A
  house whose plan is close to a rectangle has a gabled or hipped roof with tiles; every other plan has a flat
  roof with a parapet. The colours and the kind of roof come from the building's own number, so they stay. The
  data hold only the outline and the height: windows, doors, roofs and colours are a picture, and the height of
  the roof's top is the data's. In the evening some windows are lit.
- **Trees** have branches and leaves that let light through. Far trees are pictures of the same trees. A shrub is
  drawn at most 3.5 m high, whatever its source says.
- **Water** mirrors the sky and drifts slowly.

Clicking, measuring, the engineering look and the exports keep the plain blocks of the data.

If the ground lies above the rails and no corridor is built there, it would hide the track. The view then cuts
the ground away along the track, in both looks, and the status bar names the place. The terrain itself, the
profile and the quantities do not change. Ground more than 12 m above the rails stays, since a tunnel is more
likely there. Build a corridor to see the real cutting.

## The sun

In the presentation look the sun stands where it stands at the project's place at the project's sun time. Set
the time in **Settings…**, under **Sun**: write it in UTC as year-month-dayThour:minute:secondZ, for example
2026-06-21T11:00:00Z, and press **Set**. The dialog shows the sun's elevation and grid azimuth at that time.
Leave the field empty for the default, midsummer at 14:00 local time. When the sun is below the horizon, the sky
alone lights the scene and the status bar says so.

## The Output mode

**Output**, on the **Animate** tab after the **Runs** group, opens the Output mode: a panel at the top right of
the 3D view. It has three tabs, **Pictures** (stills and panoramas), **Video** (camera paths and video) and
**Offline** (rendering with Blender, [chapter 29](29-offline-rendering.md)), and below them the results folder
and the progress of the outputs.

The panel keeps clear of the panels over the view. When the Measure panel is open too, the one opened later is
placed beside the other, so they never cover each other.

Every output waits until the view has settled: until the terrain, the imagery, the context, the track, the
corridor, the objects, the structures and the platforms in view have loaded. If the view does not settle within
10 seconds, the output stops and the status line names what was still loading. A place outside the terrain's
extent has nothing of the terrain to wait for.

### The results folder

**Choose…** picks the folder the outputs are written to. It is kept for the next session. The first **Render**
without a folder asks for one. A still or a panorama is named
`<project>_<variant>_<kind>_<yyyymmdd-hhmmss>.png`; a second output in the same second gets `-2`, `-3` after the
time. Files are written under a temporary name and renamed when they are whole, so a cancelled output leaves no
file.

### The queue

The outputs are made one at a time, in the order they were asked for. The bar under the folder shows how many
are done; **Cancel** stops the one being made and drops the ones waiting.

## Stills

On the **Pictures** tab, under **Still**:

- the size: 1920 × 1080, 3840 × 2160 or 7680 × 4320 pixels;
- **Supersample 2×**: the still is drawn at twice the size and reduced, for smoother edges;
- the look the still is drawn in. The view takes that look while the still is made and goes back afterwards.

**Render** makes the still from the current camera. A size the graphics card cannot hold is refused before
anything is drawn, with a message that names the size; on the reference PC a 7680 × 4320 still renders, and the
same still supersampled is refused. Choose a smaller size or no supersampling.

## 360° panoramas

Under **360° panorama**: the size (4096 × 2048 or 8192 × 4096) and the look. **Render** makes a level
equirectangular panorama from the current camera's position, facing its heading. Panorama viewers and most photo
sites read it as a 360° picture.

## Camera paths

A camera path says where the camera goes over time. Paths belong to the variant: each variant has its own, and a
new variant copies them. Open the **Video** tab of the Output mode. The list shows the paths of the active
variant with their length in seconds.

**New** makes a path:

- **Fly-through from the view** — two keyframes at the current view, 5 seconds apart. Move the view and add more
  keyframes.
- **Along the track** — the camera rides along the alignment the playback shows (or the first one), 3 m above the
  track, from the train's place for 1 km at 20 m/s, looking 50 m ahead.
- **With the run, in the cab** — the camera rides in the cab of the run being played, from the run's time for 30
  seconds. The preview and the exported picture show the line without the train.

Choose a path in the list to work on it. Write a new name in the field beside **New** and press Enter to rename
it; **Delete** removes it. Each change is one step in the history, so **Ctrl+Z** takes it back.

### Keyframes and the timeline

The bar under the list is the path's timeline. The marks are its keyframes and the blue line is the playhead;
click or drag on the bar to move the playhead. **Add keyframe** takes the current view (its position, heading,
pitch, roll and field of view) as a keyframe at the playhead, or 5 seconds after the last keyframe when the
playhead is at a keyframe or at the start. **Remove** removes the keyframe nearest the playhead; a path keeps at
least two.

Between keyframes the camera follows a smooth curve through them and turns evenly from one keyframe's direction
to the next.

### Preview

**Preview** shows the view from the path at the playhead. Move the playhead to see the path. The preview shows
the frames the video will show, as the backend computed them. Switch **Preview** off to get your own camera back.

A path whose alignment or run has been deleted stays in the list, but it cannot be previewed or rendered; the
status line says why. Delete it, or make it again.

## Video

Under **Video** on the same tab:

- the frame size: 1280 × 720, 1920 × 1080 or 3840 × 2160 pixels;
- the frame rate: 24, 25, 30, 50 or 60 frames per second;
- the look.

**Render** writes the chosen path as a sequence of PNG pictures, `frame_000000.png`, `frame_000001.png` and so
on, into the folder `<project>_<variant>_video_<path>` in the results folder, with a `manifest.json` that records
the path, its version, the size, the frame rate, the look and the number of frames. A 10-second path at 30 frames
per second gives 301 frames. Each frame is written once the view has settled, so a video is slower than real time;
expect two frames per second or more at 1920 × 1080.

A path that follows a run plays the run with it: in frame `k` the train is where the run has it `k / fps`
seconds after the path's start. With another path, a run being played moves on from where it stood.

**Cancel** stops the video after the frame being made and keeps the frames written. **Render** of the same path
again goes on with the missing frames. If the path has changed since, or the size, frame rate or look differ, the
render is refused; choose another results folder, or delete the old folder.

Turn the PNG sequence into an MP4 video with **Encode to MP4** ([chapter 29](29-offline-rendering.md)), which
uses Blender or FFmpeg, or with a video tool of your choice.

---

Previous: [Review topics](27-review-topics.md) · [Contents](index.md) · Next: [Offline rendering with
Blender](29-offline-rendering.md)
