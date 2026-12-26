from types import SimpleNamespace

import pytest
from telethon import TelegramClient, functions

from telegram_reader import cli
from telegram_reader import config as cfg

from conftest import ME


@pytest.fixture
def sign_in(telegram, monkeypatch):
    """Replace the phone and code prompts; `who` is the account that logs in."""
    who = SimpleNamespace(id=ME, phone="15550142")

    async def start(self, **prompts):
        self.session.save = lambda: "new-key"

    async def get_me(self):
        return who

    monkeypatch.setattr(TelegramClient, "start", start)
    monkeypatch.setattr(TelegramClient, "get_me", get_me)
    cfg.save_api_hash("hash")
    return who


async def test_weekly_login_replaces_the_key_and_keeps_approvals(telegram, sign_in):
    before = cfg.load_config()
    assert await cli.login() == 0
    after = cfg.load_config()
    assert [type(r) for r in telegram.sent] == [functions.auth.LogOutRequest]  # the old key is dead
    assert cfg.load_session() == "new-key"
    assert after.chats == before.chats and not after.expired()


async def test_another_account_starts_with_nothing_approved(telegram, sign_in):
    sign_in.id = 12345
    await cli.login()
    assert cfg.load_config().chats == []


async def test_lost_settings_file_does_not_block_a_new_login(telegram, sign_in, monkeypatch, capsys):
    cfg.config_path().unlink()
    monkeypatch.setattr(cli, "_ask_api_keys", lambda: (1, "hash"))
    assert await cli.login() == 0
    assert "Settings > Devices" in capsys.readouterr().out
    assert cfg.load_session() == "new-key"


def test_a_bad_api_hash_is_asked_for_again_and_never_shown(monkeypatch, capsys):
    good = "0123456789abcdef" * 2
    entered = iter(["", good[:-1], "z" * 32, f" {good.upper()} "])
    monkeypatch.setattr("builtins.input", lambda _: "123")
    monkeypatch.setattr(cli, "getpass", lambda _: next(entered))
    assert cli._ask_api_keys() == (123, good)
    out = capsys.readouterr().out
    assert "That was 0 characters" in out and "That was 31 characters" in out
    assert good[:-1] not in out and "z" * 32 not in out


def test_password_step_says_it_is_working_and_never_shows_the_password(monkeypatch, capsys):
    monkeypatch.setattr(cli, "getpass", lambda _: "my-password")
    assert cli._ask_password() == "my-password"
    out = capsys.readouterr().out
    assert "Checking with Telegram" in out and "my-password" not in out


async def test_phone_number_is_offered_next_time_and_not_shown(telegram, sign_in, monkeypatch, capsys):
    await cli.login()
    asked = []
    monkeypatch.setattr("builtins.input", lambda prompt: asked.append(prompt) or "")
    assert cli._ask_phone() == "15550142"
    assert "ending 42" in asked[0] and "15550142" not in asked[0] + capsys.readouterr().out
    assert "15550142" not in cfg.config_path().read_text()
    monkeypatch.setattr("builtins.input", lambda _: "+1 555 0199")
    assert cli._ask_phone() == "+1 555 0199"


async def test_logout(telegram, capsys):
    await cli.logout()
    assert cfg.load_session() is None
    await cli.logout()
    assert "Not logged in" in capsys.readouterr().out


async def test_choosing_chats_saves_only_the_picks(telegram, monkeypatch):
    async def dialogs(self, limit):
        return
        yield

    monkeypatch.setattr(TelegramClient, "iter_dialogs", dialogs)
    monkeypatch.setattr("builtins.input", lambda _: "2")
    await cli.chats(60)
    assert [c.name for c in cfg.load_config().chats] == ["Team Chat"]
    monkeypatch.setattr("builtins.input", lambda _: "none")
    await cli.chats(60)
    assert cfg.load_config().chats == []
