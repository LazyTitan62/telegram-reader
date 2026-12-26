"""Mac notifications, sent by the hourly job."""

from __future__ import annotations

import subprocess
import sys

_SCRIPT = "on run argv\ndisplay notification (item 2 of argv) with title (item 1 of argv)\nend run"


def send(title: str, text: str) -> bool:
    """Show a notification. False where that is not possible, such as off macOS."""
    if sys.platform != "darwin":
        return False
    return subprocess.run(["/usr/bin/osascript", "-e", _SCRIPT, title, text], capture_output=True).returncode == 0
