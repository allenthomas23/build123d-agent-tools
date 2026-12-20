"""Check for a macOS display before AppKit can abort inside VTK."""

import os
import sys


def needs_software():
    if sys.platform != "darwin":
        return False
    if os.environ.get("CODEX_SANDBOX") == "seatbelt":
        return True
    import ctypes

    try:
        graphics = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        return graphics.CGMainDisplayID() == 0
    except (OSError, AttributeError):
        return True
