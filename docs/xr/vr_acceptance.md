# The VR acceptance record (T-240, contract 4)

The measurements of ADR 0026 §6: the proxy gate first, then the headset sessions of
[headset_sessions.md](headset_sessions.md). Each run gives the date, the build's version, the runtime path in generic
words, the rate and the per-eye size, the monitor's numbers against each threshold, and, in the headset, the
overlay's counts and the comfort answers. The hardware is described generically. No device serials, no account names,
and no screenshot that shows either.

**The target PC:** a laptop with an 8 GB mobile GPU, an 8-core CPU and 32 GB of memory, on mains power.

**The budget** (ADR 0026 §5) and **the proxy gate** (T-240, contract 2), checked on the whole route:

| Figure | Budget | Proxy gate |
|---|---|---|
| GPU time, p99 | 9.0 ms | 8.0 ms |
| CPU time of the render thread, p99 | 9.0 ms | 8.0 ms |
| CPU time of the main thread, p99 | 9.0 ms | 8.0 ms |
| Longest frame | 22.2 ms | 22.2 ms |
| Draw calls, most in a frame | 2 500 | 2 500 |
| Triangles, most in a frame | 4 million | 4 million |
| Video memory, most in use | 5 GB (4 768 MiB) | 5 GB (4 768 MiB) |
| Streaming time of the main thread, p99 | 2.0 ms | 2.0 ms |

## The proxy gate

**The runs:** `tools\run_vr_proxy.ps1 -Screen 0`, the route `client/addons/coypu_xr/route/vr_route_scenario1.json`
(a 120 s cab ride, 60 s of walking with five teleports and a full turn in snap turns, 30 s of table-top, after a
10 s warm-up), on scenario 1 built on real terrain under `${COYPU_DATA}/Scenarios/scenario_1/`. The simulated headset
(`--xr-mock`) gives two views of 2 064 × 2 208 pixels each, in the VR look. The network is closed (loopback only);
the terrain was fetched into the provider cache by one earlier run with `-AllowNetwork`.

**The frame cap:** the display the proxy's window is on refreshes at 60 Hz, so the frames are paced by the app, not by
the display. The app starts with Godot's `--disable-vsync` and `--max-fps 90`: vsync off, and the engine's frame
limiter at 90 frames a second. Each route log records the cap it ran with (`frame_cap`: `max_fps` 90, `vsync`
disabled, physics at 60 ticks a second). A graphics driver that forces vsync on is not overridden by
`--disable-vsync`; the frame times of the runs (p50 11.11 ms, the limiter's 1/90 s) show it was not forced here.

**The refresh rate:** the simulated headset lists 72, 80, 90 and 120 Hz; the session asked for 90 Hz and read back
90 Hz in every run.

**Build:** app 0.1.0, engine 4.7.2-stable: commit `bcb391a` with T-240 Part A's changes, not yet committed when
measured.

### The three gate runs, 2026-12-22

The whole route, in each run (the gate's checks). The median run by GPU p99 is run 2; the three runs' GPU p99 lie
within 1 % of each other.

| Figure | Gate | Run 1 | Run 2 | Run 3 | Met |
|---|---|---|---|---|---|
| Frames | | 18 902 | 18 899 | 18 902 | |
| GPU time, p99 | 8.0 ms | 4.71 ms | 4.69 ms | 4.68 ms | yes |
| CPU render thread, p99 | 8.0 ms | 1.20 ms | 1.12 ms | 1.14 ms | yes |
| CPU main thread, p99 | 8.0 ms | 5.04 ms | 5.38 ms | 5.19 ms | yes |
| Longest frame | 22.2 ms | 12.02 ms | 14.14 ms | 12.08 ms | yes |
| Frames over 22.2 ms | 0 | 0 | 0 | 0 | yes |
| Draw calls, most | 2 500 | 699 | 699 | 699 | yes |
| Triangles, most | 4 million | 2 326 587 | 2 326 587 | 2 326 587 | yes |
| Video memory, most | 4 768 MiB | 766 MiB | 770 MiB | 766 MiB | yes |
| Streaming, p99 | 2.0 ms | 1.68 ms | 1.74 ms | 1.69 ms | yes |

The median run's parts (run 2):

| Part | Frames | GPU p99 | Render p99 | Main p99 | Longest frame | Draws, most | Triangles, most | Video memory | Streaming p99 |
|---|---|---|---|---|---|---|---|---|---|
| Cab, 120 s | 10 799 | 4.68 ms | 1.14 ms | 5.43 ms | 12.74 ms | 576 | 2 186 375 | 728 MiB | 1.76 ms |
| Walk, 60 s | 5 400 | 4.70 ms | 1.11 ms | 3.94 ms | 11.70 ms | 699 | 2 326 587 | 770 MiB | 1.65 ms |
| Table-top, 30 s | 2 700 | 5.25 ms | 0.66 ms | 5.61 ms | 14.14 ms | 298 | 1 339 135 | 770 MiB | 1.71 ms |
| Whole route | 18 899 | 4.69 ms | 1.12 ms | 5.38 ms | 14.14 ms | 699 | 2 326 587 | 770 MiB | 1.74 ms |

The five teleports landed on the ground the pointing collision gives, 0.0 mm from their targets, the farthest at
station 17 550 m, 14 523 m from the base point. The twelve snap turns of 30° came back to the starting heading.

### The tuning

The first run missed the gate on the main thread and the GPU, both in the table-top: it ran at about 30 frames a
second. The cause was on the main thread: the pointer's pick tested every placed object's instance each frame, and
in the table-top it cast its reach in pieces of 200 m, one pick each. The look's switches and the LOD tables were not
the cause and were left as they were (`vr_look.json`: MSAA 2×, a 2 048 px shadow, vegetation to 200 m; the LOD scales
at 1.0). The draw calls were never near their limit (699 at most).

The changes, in the order made, each measured on a short diagnostic route (a 15 s cab ride, a 10 s walk with one
teleport, and four table-top parts: 1:500, a 90° sweep, 1:2 000, 1:500), with timing probes in the build:

| Change | GPU p99 | Main p99 | Render p99 | Draws, most | Longest frame | Streaming p99 |
|---|---|---|---|---|---|---|
| Before, the full route (run 0) | 9.76 ms | 29.73 ms | 1.02 ms | 699 | 88.0 ms | 1.75 ms |
| Before, a first diagnostic route (20 s cab, 15 s walk, 25 s table-top) | 14.29 ms | 76.23 ms | 1.18 ms | 576 | 97.4 ms | 2.81 ms |
| 1. A pick with a reach tests only the objects near the ray (an index of 64 m cells) | 5.11 ms | 9.98 ms | 1.25 ms | 576 | 42.5 ms | 2.33 ms |
| 2. The route's segment summaries made once the route ends, not on a frame of it | 4.73 ms | 9.13 ms | 1.07 ms | 576 | 18.7 ms | 2.23 ms |
| 3. The table-top's pointer asks the scene's pick once for its whole reach | 4.97 ms | 6.52 ms | 1.45 ms | 576 | 18.9 ms | 2.29 ms |
| 4. The pointing collision's upkeep shares the frame's 2 ms with the other streaming | 4.87 ms | 5.94 ms | 1.14 ms | 576 | 13.9 ms | 2.02 ms |
| After all four, the full route (the gate's run 2) | 4.69 ms | 5.38 ms | 1.12 ms | 699 | 14.1 ms | 1.74 ms |

Changes 1 to 4 were measured on that diagnostic route; the second row is an earlier, shorter one, before any change.
The table-top's main thread went from a p99 of 83 ms to 6 to 9 ms with changes 1 to 3; at 1:2 000 the pointer had
asked for 18 picks a frame.

**MSAA 4×**, measured once after the gate (not adopted; the look stays at 2×): the whole route's GPU p99 was
4.73 ms (2×: 4.69 ms), main p99 5.30 ms, longest frame 13.1 ms, streaming p99 1.65 ms and video memory 1 044 MiB
(2×: 770 MiB); every gate figure was met. The GPU time barely moved, so the headset's own GPU time should be compared
with the proxy's in session 1 before 4× is considered.

**A check run after T-268** (one run of the whole route on 2026-12-22, not a gate run): GPU p99 4.72 ms, render thread 1.13 ms,
main thread 5.32 ms (table-top 5.96 ms), longest frame 11.72 ms, 699 draw calls, 763 MiB of video memory, streaming
1.65 ms, and teleports that land within 0.0 mm. Every gate figure was met.

**Check runs after T-287** (three runs of the whole route on 2026-12-23, not gate runs). The PC was short of memory: 11 to 414 MB
were free, and it read about 10,000 pages a second back from the disk. The third run is the code of T-271, before the features of
that night, as a control.

| Run | GPU p99 | Render p99 | Main p99 | Longest frame | Frames over 22.2 ms | Draw calls | Triangles | Video memory | Streaming p99 |
|---|---|---|---|---|---|---|---|---|---|
| T-287, first | 4.65 ms | 1.02 ms | 5.34 ms | **113.64 ms** | 4 | 699 | 2.98 M | 806 MiB | 1.75 ms |
| T-287, second | 4.64 ms | 0.99 ms | 5.23 ms | **87.91 ms** | 6 | 699 | 2.98 M | 801 MiB | 1.71 ms |
| T-271, control | 4.69 ms | 0.97 ms | 4.91 ms | **61.76 ms** | 3 | 697 | 2.32 M | 771 MiB | 1.70 ms |

The longest frame misses its gate of 22.2 ms in all three; every other figure is met. The control misses it too, so most of it comes
from the PC's state and not from the features. Three runs are too few to say that the features add nothing: repeat the check after
the PC is restarted, before the headset session.

## Session 1, the setup

To be filled in during the session.

- Date:
- Build:
- Runtime path (generic words) and link:
- Rate reported (the console's `XrSession: refresh rate` line) and the rate the overlay shows:
- Per-eye size:
- Route run: the monitor's numbers against each threshold:

| Figure | Threshold | Value | Met |
|---|---|---|---|
| GPU time, p99 | 9.0 ms | | |
| CPU render thread, p99 | 9.0 ms | | |
| CPU main thread, p99 | 9.0 ms | | |
| Longest frame | 22.2 ms | | |
| Draw calls, most | 2 500 | | |
| Triangles, most | 4 million | | |
| Video memory, most | 4 768 MiB | | |
| Streaming, p99 | 2.0 ms | | |

- The overlay's reprojected, synthesized and dropped frames, as the user read them out:
- The table-top's limits (F227), as seen:
- The PC VR platform's runtime over its wireless link (not gated): rate, and the monitor's numbers:
- Fixes found:

## Session 2, the acceptance

To be filled in during the session.

- Date:
- Build:
- Runtime path (generic words) and link: the headset vendor's runtime, over the cable link
- Rate: 90 Hz (the console line and the overlay)
- Per-eye size:

| Run | GPU p99 | Render p99 | Main p99 | Longest frame | Draws | Triangles | Video memory | Streaming p99 | Reprojected | Synthesized | Dropped | All met |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | | | | | | | | | | | | |
| 2 | | | | | | | | | | | | |
| 3 | | | | | | | | | | | | |

- The review of scenario 1 (cab ride, walk to a junction and to the bridge, table-top, two measurements):
- The markup on a mast, exported to BCF and opened in a fresh project:
- The PC VR platform's runtime (not gated): rate, and the monitor's numbers of one shorter run:
- Comfort, in the user's words:
  - Did the view ever turn without your input?
  - Was the table level?
  - Could you use the panel?
- The rate accepted, and, if it is not 90 Hz, the user's agreement word for word:

## Session 3, only if needed

To be filled in during the session, as session 2.
