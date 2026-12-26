"""Settings on disk, secrets in the system keychain.

    ~/.config/telegram-reader/config.json   approved chats and when you logged in
    Keychain, service "telegram-reader"     the login key, the API hash and your phone number

The login key is never written to a file.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

import keyring

SERVICE = "telegram-reader"


@dataclass(frozen=True)
class Chat:
    id: int  # raw Telegram id, without the -100 prefix
    access_hash: int  # 0 for basic groups, which do not have one
    kind: str  # "person", "group" or "channel"
    peer: str  # "user", "chat" or "channel": how Telegram addresses it
    name: str


@dataclass
class Config:
    api_id: int
    account_id: int | None = None
    logged_in_at: str | None = None  # None means logged out
    chats: list[Chat] = field(default_factory=list)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def home() -> Path:
    override = os.environ.get("TELEGRAM_READER_HOME")
    return Path(override).expanduser() if override else Path.home() / ".config" / "telegram-reader"


def config_path() -> Path:
    return home() / "config.json"


def load_config() -> Config | None:
    try:
        raw = json.loads(config_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    # Logins used to end after 7 days, and older files hold that end date.
    raw.pop("reminded_for", None)
    if ended := raw.pop("expires_at", None):
        raw["logged_in_at"] = (datetime.fromisoformat(ended) - timedelta(days=7)).isoformat(timespec="seconds")
    return Config(**{**raw, "chats": [Chat(**c) for c in raw.get("chats", [])]})


def save_config(config: Config) -> None:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.parent.chmod(0o700)
    tmp = path.with_name(path.name + ".tmp")
    tmp.unlink(missing_ok=True)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(asdict(config), f, indent=2, ensure_ascii=False)
        f.write("\n")
    tmp.replace(path)


def _get(name: str) -> str | None:
    return keyring.get_password(SERVICE, name)


def load_session() -> str | None:
    return _get("login")


def save_session(session: str) -> None:
    keyring.set_password(SERVICE, "login", session)


def delete_session() -> None:
    if _get("login") is not None:
        keyring.delete_password(SERVICE, "login")


def load_api_hash() -> str | None:
    return _get("api-hash")


def save_api_hash(api_hash: str) -> None:
    keyring.set_password(SERVICE, "api-hash", api_hash)


def delete_api_hash() -> None:
    if _get("api-hash") is not None:
        keyring.delete_password(SERVICE, "api-hash")


def load_phone() -> str | None:
    return _get("phone")


def save_phone(phone: str) -> None:
    keyring.set_password(SERVICE, "phone", phone)
