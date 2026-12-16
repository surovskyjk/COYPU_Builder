# 30. Reviewing in VR

[Contents](index.md) · [Česky](../cs/30-vr-review.md)

COYPU Builder can show its 3D view in a VR headset, so you can stand beside the track at its true scale. This
build has the foundation of VR review: the headset's view of the 3D scene, the controllers, the comfort settings
and a frame-timing log. Riding in the cab, walking along the line and the table-top model come in a later build.
Nothing in the project changes when you review it in VR, and the 2D panels stay on the desktop.

## What you need

- A PC VR headset with an **OpenXR runtime**, the software that comes with the headset or its PC app. Builder
  works with any runtime that follows the OpenXR standard, wired or streamed over Wi-Fi. Make that runtime the
  system's active OpenXR runtime, in the runtime's own settings.
- A graphics card that can draw the view twice, once per eye, about 2,000 × 2,000 pixels each, at the headset's
  refresh rate.

## Starting in VR mode

VR is a way of starting the application, not a setting: OpenXR starts with the application or not at all.

1. Start the headset's OpenXR runtime and put the headset where it can see you.
2. Start Builder in VR mode. From `<checkout>`, run `tools\run_dev.ps1 -VR`. It starts the backend and the client
   as usual, and adds Godot's `--xr-mode on` to the client's command line. If you start the client yourself, put
   `--xr-mode on` before the `--` that starts Builder's own arguments.
3. Open your project as usual, on the desktop.
4. Put the headset on, then press **Enter VR** at the end of the **View** group on the **Home** tab.

**Enter VR** is greyed out while VR cannot start, and its tooltip says why:

| The tooltip says | What to do |
|---|---|
| VR needs the app started in VR mode | Close Builder and start it again with `-VR` (or `--xr-mode on`). |
| No OpenXR runtime started | Start the headset's OpenXR runtime, make it the active one, and start Builder in VR mode again. |
| The headset is not ready | Put the headset on and wake it. The button comes on as soon as the headset is ready. |

Started without VR mode, Builder does not look for a headset at all and starts no OpenXR runtime.

## In VR

When you enter VR, you stand where the desktop camera was, facing the way it looked: your eyes are at the
camera's place, and the floor is 1.6 m below it. The 3D view on the desktop shows what your left eye sees, so
whoever sits at the PC can follow. The desktop look changes to the VR look, which keeps the lines and edges of
the engineering look and draws them at the headset's frame rate. Your own look choice is kept for the desktop.

Press **Leave VR**, on the same place on the ribbon, to return. The desktop camera, its view and your look are
as they were before you entered. Taking the headset off, or quitting the OpenXR runtime, leaves VR by itself.

## The controllers

Builder reads both controllers: their place in your hands, the triggers, the grips, the buttons and the
thumbsticks. In this build the right thumbstick turns the view (below); drawing the controllers, pointing,
picking and moving along the line come with the review modes of a later build.

## Comfort

Builder never turns or moves the view without you: only your head and your thumbstick turn it.

- **Snap turn** (the default): push the right thumbstick to the side to turn by a fixed angle, 30° unless you
  choose 15° or 45°. You turn about your own head, so you stay where you stand. Let the stick come back to the
  middle before the next turn.
- **Smooth turn**: the right thumbstick turns you steadily, 90° a second, while you hold it to the side. It is
  off by default; some people find it less comfortable.
- **The vignette**: while the view speeds up or slows down along the ground, the edges of the view darken, more
  for a stronger change of speed. At a steady speed, and at rest, there is no vignette. It is on by default.

The comfort settings are kept with the client's other settings, in the `[xr]` section of `settings.cfg` (see
[Getting it running from source](01-installation.md) for where it is). This build has no page for them in
**Settings** yet: to change them, close Builder and edit these lines.

```ini
[xr]
snap_deg=30
smooth_turn=false
vignette=true
```

`snap_deg` is 15, 30 or 45. A value that is not one of these, or a damaged line, gives the default.

## The frame-timing log

VR is comfortable only when every frame is ready in time. The frame-timing monitor records, for every frame, the
time the graphics card took, the time the render thread and the main thread took, the time between frames, the
draw calls, the primitives and the video memory in use. At the end of a recorded route it writes a log,
`xr_timing\<route>-<date>-<time>.json`, next to `settings.cfg`. The log gives each figure's median (p50), p90,
p99 and maximum, the number of frames, the frames over 22.2 ms (two refreshes at 90 Hz) and the frames over the
budget, with the look's switches, the size of each eye's image, the headset's refresh rate and the build's version.
In this build the monitor is started by the test tools; its panel in the headset comes with the review modes.

## Without a headset

For development, `--xr-mock` among Builder's own arguments (after `--`) puts a simulated headset in place of
OpenXR: it reports two eyes of 2,064 × 2,208 pixels and a running session, so **Enter VR** works and the desktop
shows the left eye as a headset would get it. It needs no OpenXR runtime.

```powershell
tools\godot\Godot_v4.7.2-stable_win64.exe --path client -- --xr-mock
```
