# 29. Offline rendering with Blender

[Contents](index.md) · [Česky](../cs/29-offline-rendering.md)

The pictures and videos of [chapter 28](28-presentation-and-output.md) are drawn in real time by the 3D view. For
a photoreal picture COYPU Builder can hand the scene to **Blender**, the free and open-source 3D program, and let
its path tracer (Cycles) render it: stills, 360° panoramas and the frames of a camera path. Blender can also turn
a PNG sequence into an MP4 video.

Blender is your own program: COYPU Builder does not include it, does not install it and does not download it.
Without Blender everything else in COYPU Builder works as before.

## Installing Blender

1. Download Blender from the Blender project's own website and install it as its installer suggests. Any
   version from **4.2** on is supported; 4.2 LTS and newer releases, 5.0 included, have been tested. An older
   version is found but not used, and COYPU Builder says which version it found.
2. Start COYPU Builder. It looks for Blender in this order:
   - the Blender path in **Settings…**, if you have set one;
   - the environment variable `COYPU_BLENDER`, if it names Blender's program file;
   - `blender` on the `PATH`;
   - the usual install folders: on Windows `%ProgramFiles%\Blender Foundation\Blender <version>\` (the newest
     version first), the same under `%LOCALAPPDATA%\Programs` and Steam's folder; on macOS `/Applications`; on
     Linux `/usr/bin`, `/usr/local/bin`, Snap, Flatpak and `/opt`.
3. If you installed Blender elsewhere, set its path in **Settings…**, on the page **Other programs**: type it, or press
   **Choose…** beside it and choose the program file itself, `blender.exe` on Windows. A path that names no Blender
   is reported as such; COYPU Builder does not then pick another Blender on its own. Empty the field to let COYPU
   Builder look for Blender again. The path is kept in this computer's settings, never in a project.

COYPU Builder runs only a program whose file is named `blender`, so the setting cannot start another program.

## FFmpeg, if you want it

To encode a video without Blender, COYPU Builder can use **FFmpeg** instead: set its path in **Settings…**, or put
`ffmpeg` on the `PATH`, or name it in the environment variable `COYPU_FFMPEG`. When both are there, Blender is
used unless you choose FFmpeg.

## Rendering

The Output mode's third tab, **Offline**, shows whether Blender was found, its version and its program
file; point at the file's name to read the whole path. When Blender cannot be used, the tab says why: not found,
with the places looked in, too old, or a path in the settings that names no Blender. **Check again** looks once
more; **Settings…** opens the settings at the paths of Blender and FFmpeg. The renders are offered only while a
supported Blender is found; otherwise their tooltips say why.

Choose the quality:
- **Draft**: 64 samples per pixel, for a quick look;
- **Final**: 512 samples, denoised, for the picture you show.

Choose the device: **Automatic** uses a graphics card Blender can use and the processor otherwise; **GPU** and
**CPU** choose one.

Then render:
- a **still** from the current view, at the size you choose: 1920 × 1080, 3840 × 2160 or 7680 × 4320 pixels;
- a **panorama** from the current position: an equirectangular 360° picture twice as wide as it is high, 4096 or
  8192 pixels wide, its centre looking where the view looks;
- a **camera path**, the one chosen on the **Video** tab: its frames at the frame size and rate you choose here,
  **All frames** or the frames from one number to another (counted from 0), as a PNG sequence
  `frame_000000.png`, `frame_000001.png`, ….

The outputs go to the results folder of [chapter 28](28-presentation-and-output.md), which is asked for first if
none is chosen. A still is named `<project>_<variant>_offline-still_<yyyymmdd-hhmmss>.png` and a panorama
`<project>_<variant>_offline-panorama_<yyyymmdd-hhmmss>.png`. A camera path's frames go into the folder
`<project>_<variant>_offline-video_<path>`, the same for each render of the path, so a range rendered later joins
the frames already there.

While Blender works, the progress shows what it is doing (collecting and writing the scene, then loading it,
rendering, writing) and how far it is. It sits under the progress of the real-time outputs, so you see it whichever
tab is open; one offline render runs at a time, and real-time outputs can be made beside it. **Cancel** on its row
stops Blender at once, with any program it started; nothing is written to your results.

Blender renders into a work folder first. COYPU Builder checks every picture (it exists, it has the size asked
for) and only then puts it where you asked, so a failed or cancelled render never leaves a half-written picture
in your results. An existing picture is not replaced unless you allow it.

Rendering takes time: a final still of a large project can take minutes, and a camera path is that for each
frame. If Blender prints nothing for two minutes, COYPU Builder takes it as stuck and stops it.

### What the render shows

The render shows the same scene as COYPU Builder's glTF export: the variant's track, corridor, objects,
structures and context, and the terrain. The sun stands where the presentation look puts it, at the
project's place and sun time, and a physical sky lights the scene. The materials keep their colours; ballast,
concrete, steel, asphalt, grass, gravel, water and timber get a fine variation of their shade, as in the
presentation look.

## Encode to MP4

**Encode to MP4** turns a finished PNG sequence into an MP4 video (H.264) at the sequence's frame rate: the last
one finished in this session, either a camera path's video from chapter 28 or a camera path rendered on the
**Offline** tab. It is on both the **Video** and the **Offline** tab. The video is written beside the frames'
folder, as `<folder>.mp4`. It uses Blender, or FFmpeg when Blender is missing or when you tick **Use FFmpeg**. It
is offered only when one of them is found; otherwise its tooltip says why. The frames must be an unbroken sequence;
a missing frame is named. An existing video is not replaced unless you allow it.

## When something goes wrong

| Message | What to do |
|---|---|
| Blender was not found | Install Blender, or set its path in **Settings…**. The message lists the places looked in. |
| Blender is too old | Install version 4.2 or newer. |
| Blender printed nothing for … seconds | Blender was stuck and was stopped. Try a smaller picture or fewer samples, or the CPU. |
| The Blender script failed | Blender could not render the scene. The last lines Blender wrote are in the job's log (below). |
| An output is invalid | Blender wrote a picture of the wrong size, or none. Render again; if it repeats, keep the log. |

When a render fails, its work folder is kept with its log, `job.log`: on Windows in
`%LOCALAPPDATA%\COYPU Builder\cache\render-jobs\`, on Linux in `~/.cache/coypu-builder/render-jobs/`. The log
holds what Blender printed, with your user name and home folder taken out.

## Privacy

The scene goes to Blender on your own computer, and nowhere else: nothing is uploaded, and Blender is started
with its factory settings, so your own Blender add-ons do not run. The work folder lies in COYPU Builder's cache
on your computer and is deleted after a successful render.

---

Previous: [Presentation and output](28-presentation-and-output.md) · [Contents](index.md) · Next: [Reviewing in
VR](30-vr-review.md)
