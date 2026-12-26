"""An hourly macOS job that ends the login on time even when Claude is not in use."""

from __future__ import annotations

import os
import plistlib
import subprocess
import sys
from pathlib import Path

LABEL = "local.telegram-reader.expire"


def plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def job() -> dict:
    return {
        "Label": LABEL,
        "ProgramArguments": [sys.executable, "-m", "telegram_reader.cli", "expire"],
        "RunAtLoad": True,
        "StartInterval": 3600,  # a run missed while the Mac sleeps happens when it wakes
        "ProcessType": "Background",
    }


def _launchctl(*args: str) -> bool:
    return subprocess.run(["launchctl", *args], capture_output=True).returncode == 0


def install() -> bool:
    """Install or refresh the job. False where it cannot run, such as off macOS."""
    if sys.platform != "darwin":
        return False
    path = plist_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(plistlib.dumps(job()))
    _launchctl("bootout", f"gui/{os.getuid()}/{LABEL}")
    return _launchctl("bootstrap", f"gui/{os.getuid()}", str(path))


def remove() -> None:
    if sys.platform == "darwin" and plist_path().exists():
        _launchctl("bootout", f"gui/{os.getuid()}/{LABEL}")
        plist_path().unlink(missing_ok=True)
