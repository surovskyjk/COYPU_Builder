"""The backend runs at full speed on Windows (T-400, F703).

Windows 11 runs a process without a window of its own at a saving speed when it takes it for background work.
The backend has no window, but the user waits for its answers: the ghost of a catenary followed the pointer
at 17 updates a second instead of 40. So the backend says that its speed is not to be throttled. An idle
backend costs no more for that.
"""

from __future__ import annotations

import logging
import sys

log = logging.getLogger("coypu_builder.full_speed")

_PROCESS_POWER_THROTTLING = 4  # PROCESS_INFORMATION_CLASS
_STATE_VERSION = 1  # PROCESS_POWER_THROTTLING_CURRENT_VERSION
_EXECUTION_SPEED = 0x1  # PROCESS_POWER_THROTTLING_EXECUTION_SPEED


def keep_full_speed() -> bool:
    """Ask Windows never to throttle this process. True when Windows agreed; False elsewhere, and on a Windows
    that does not know the request, where the backend runs as it would have. Never raises."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    class PowerThrottlingState(ctypes.Structure):
        _fields_ = (
            ("Version", wintypes.ULONG),
            ("ControlMask", wintypes.ULONG),
            ("StateMask", wintypes.ULONG),
        )

    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.GetCurrentProcess.argtypes = ()
        kernel32.SetProcessInformation.restype = wintypes.BOOL
        kernel32.SetProcessInformation.argtypes = (
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
        )
        # the speed is controlled by this process (control mask), and never throttled (state mask 0)
        state = PowerThrottlingState(_STATE_VERSION, _EXECUTION_SPEED, 0)
        done = kernel32.SetProcessInformation(
            kernel32.GetCurrentProcess(), _PROCESS_POWER_THROTTLING, ctypes.byref(state), ctypes.sizeof(state)
        )
        if not done:
            log.warning("Windows may slow the backend down: error %d", ctypes.get_last_error())
        return bool(done)
    except (OSError, AttributeError) as exc:
        log.warning("Windows may slow the backend down: %s", exc)
        return False
