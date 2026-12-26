"""A stand-in for Telegram: real Telethon code, with only the network replaced."""

from datetime import datetime, timedelta, timezone

import keyring
import pytest
from keyring.backend import KeyringBackend
from telethon import TelegramClient, functions, types

from telegram_reader import autoexpire, notify
from telegram_reader import config as cfg

T0 = datetime(2026, 12, 20, 9, 0, tzinfo=timezone.utc)
ME, ANA, TEAM, OLD = 1, 50, 900, 77


def user(id, name, me=False):
    return types.User(id=id, first_name=name, is_self=me, access_hash=id * 10)


def message(id, peer, text, sender=None, out=False, **extra):
    return types.Message(
        id=id,
        peer_id=peer,
        date=T0 + timedelta(hours=id),
        message=text,
        from_id=types.PeerUser(sender) if sender else None,
        out=out,
        **extra,
    )


class MemoryKeychain(KeyringBackend):
    priority = 1

    def __init__(self):
        super().__init__()
        self.items = {}

    def get_password(self, service, username):
        return self.items.get((service, username))

    def set_password(self, service, username, password):
        self.items[service, username] = password

    def delete_password(self, service, username):
        del self.items[service, username]


class FakeTelegram:
    def __init__(self):
        dm, team, old = types.PeerUser(ANA), types.PeerChannel(TEAM), types.PeerChat(OLD)
        self.sent = []
        self.fail = None
        self.history = {
            ("user", ANA): [
                message(1, dm, "Lunch on Friday?"),
                message(2, dm, "Yes, noon works", out=True),
            ],
            ("channel", TEAM): [
                message(i, team, f"Update {i}" + (" budget" if i % 2 else ""), sender=ANA) for i in range(1, 251)
            ],
            ("chat", OLD): [message(1, old, "Budget from the old group", sender=ANA)],
        }

    async def call(self, client, sender, request, *args, **kwargs):
        self.sent.append(request)
        if self.fail:
            raise self.fail
        if isinstance(request, functions.auth.LogOutRequest):
            return types.auth.LoggedOut()
        if not isinstance(request, (functions.messages.GetHistoryRequest, functions.messages.SearchRequest)):
            raise AssertionError(f"unexpected request {type(request).__name__}")
        peer = request.peer
        key = {
            types.InputPeerUser: lambda: ("user", peer.user_id),
            types.InputPeerChannel: lambda: ("channel", peer.channel_id),
            types.InputPeerChat: lambda: ("chat", peer.chat_id),
        }[type(peer)]()
        rows = sorted(self.history[key], key=lambda m: -m.id)
        if isinstance(request, functions.messages.SearchRequest):
            rows = [m for m in rows if request.q.lower() in (m.message or "").lower()]
            before = request.max_date
        else:
            before = request.offset_date
        if before:
            rows = [m for m in rows if m.date < before]
        if request.offset_id:
            rows = [m for m in rows if m.id < request.offset_id]
        return types.messages.MessagesSlice(
            count=len(rows),
            messages=rows[: request.limit],
            chats=[],
            users=[user(ME, "Me", me=True), user(ANA, "Ana")],
            topics=[],
        )


@pytest.fixture(autouse=True)
def notifications(tmp_path, monkeypatch):
    """Keep every test away from this Mac's real expiry job, and collect notifications instead of showing them."""
    shown = []
    monkeypatch.setattr(autoexpire, "plist_path", lambda: tmp_path / "LaunchAgents" / "expire.plist")
    monkeypatch.setattr(autoexpire, "_launchctl", lambda *args: True)
    monkeypatch.setattr(notify, "send", lambda title, text: shown.append(title) or True)
    return shown


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("TELEGRAM_READER_HOME", str(tmp_path / "home"))
    before = keyring.get_keyring()
    keyring.set_keyring(MemoryKeychain())
    yield tmp_path / "home"
    keyring.set_keyring(before)


@pytest.fixture
def telegram(home, monkeypatch):
    """Logged in, with three approved chats."""
    fake = FakeTelegram()

    async def call(self, sender, request, *args, **kwargs):
        return await fake.call(self, sender, request, *args, **kwargs)

    async def nothing(self):
        return None

    monkeypatch.setattr(TelegramClient, "_call", call)
    monkeypatch.setattr(TelegramClient, "connect", nothing)
    monkeypatch.setattr(TelegramClient, "is_connected", lambda self: True)
    chats = [
        cfg.Chat(ANA, 500, "person", "user", "Ana"),
        cfg.Chat(TEAM, 9000, "group", "channel", "Team Chat"),
        cfg.Chat(OLD, 0, "group", "chat", "Old Team"),
    ]
    cfg.save_config(cfg.Config(1, ME, cfg.new_expiry(), chats))
    cfg.save_session("")  # an empty session string is valid; the network is fake
    return fake
