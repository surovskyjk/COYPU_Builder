"""The Blender bridge (ADR 0025 §7 and §8, T-236): discovery of Blender and FFmpeg (`discovery`), the render
job file and its poses file (`job`), the child process with its progress, its silence timer and its cancel
(`process`), the output checks (`outputs`), the encode to MP4 (`encode`), the material families (`families`,
`materials.json`) and the bridge script Blender runs (`bridge/coypu_blender_bridge.py`).

Blender is the user's own program: nothing is bundled, and the scene and the job stay on the user's
machine."""
