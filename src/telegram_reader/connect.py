"""Adds this server to Claude Code and the Claude desktop app, asking before each one."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

NAME = "telegram"


def server() -> dict:
    """How Claude starts this server: by the full path, since apps do not use the terminal's PATH."""
    return {"command": str(Path(sys.prefix) / "bin" / "telegram-reader"), "args": ["serve"]}


def desktop_config() -> Path:
    return Path.home() / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"


def ask(question: str, *, default: bool = True) -> bool:
    while True:
        answer = input(f"{question} [{'Y/n' if default else 'y/N'}] ").strip().lower()
        if answer in ("", "y", "yes", "n", "no"):
            return answer[0] == "y" if answer else default
        print("Type y or n.")


def _claude(*args: str) -> tuple[bool, str]:
    done = subprocess.run([shutil.which("claude") or "claude", "mcp", *args], capture_output=True, text=True)
    return done.returncode == 0, (done.stdout + done.stderr).strip()


def _add_to_claude_code() -> bool:
    here = server()
    add = ("add", NAME, "--scope", "user", "--", here["command"], *here["args"])
    ok, said = _claude(*add)
    if not ok and "already exists" in said:
        if not ask(f'Claude Code already has a server named "{NAME}". Replace it with this one?'):
            print("Left as it was.")
            return True
        ok, said = _claude("remove", NAME, "--scope", "user")
        if ok:
            ok, said = _claude(*add)
    print("Added to Claude Code." if ok else f"Claude Code could not add it: {said}")
    return ok


def _add_to_desktop_app() -> bool:
    path = desktop_config().resolve()  # so a linked file is changed, not replaced
    try:
        settings = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        servers = settings.setdefault("mcpServers", {})
        current = servers.get(NAME)
    except (ValueError, AttributeError):
        print(f"Could not make sense of {path}, so it was left alone.")
        return False
    if current == server():
        print("The Claude desktop app already has it.")
        return True
    if current and not ask(f'The Claude desktop app already has a server named "{NAME}". Replace it with this one?'):
        print("Left as it was.")
        return True
    servers[NAME] = server()
    tmp = path.with_name(path.name + ".tmp")
    try:
        if path.exists():
            shutil.copy2(path, path.with_name("claude_desktop_config.before-telegram-reader.json"))
            shutil.copy2(path, tmp)  # keeps who may read it
        tmp.write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(path)
    except OSError as e:
        print(f"Could not change the Claude desktop app's settings: {e}")
        return False
    print("Added to the Claude desktop app. Quit the app fully and open it again.")
    return True


def connect() -> bool:
    """True if at least one Claude app has the server."""
    done = []
    if shutil.which("claude") and ask("Add it to Claude Code?"):
        done.append(_add_to_claude_code())
    if desktop_config().parent.is_dir() and ask("Add it to the Claude desktop app?"):
        done.append(_add_to_desktop_app())
    if not any(done):
        print("\nTo add it to Claude yourself, use these settings:\n")
        print(json.dumps({"mcpServers": {NAME: server()}}, indent=2))
    return any(done)
