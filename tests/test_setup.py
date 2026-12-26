"""The guided setup, and adding the server to Claude. Never touches the real Claude settings."""

import json
from types import SimpleNamespace

import pytest
from telethon import TelegramClient, errors
from telethon.crypto import AuthKey
from telethon.sessions import StringSession

from telegram_reader import cli, connect
from telegram_reader import config as cfg

from conftest import ME

GOOD_HASH = "0123456789abcdef" * 2


def _made_up_key() -> str:
    session = StringSession()
    session.set_dc(2, "127.0.0.1", 443)
    session.auth_key = AuthKey(b"x" * 256)
    return session.save()


NEW_KEY = _made_up_key()


@pytest.fixture
def answers(monkeypatch):
    """What the person types, in order. Running out means something asked one question too many."""
    typed, asked = [], []

    def answer(prompt=""):
        asked.append(prompt)
        return typed.pop(0)

    monkeypatch.setattr("builtins.input", answer)
    monkeypatch.setattr(cli, "getpass", answer)
    return SimpleNamespace(typed=typed, asked=asked)


@pytest.fixture
def claude(monkeypatch, tmp_path):
    """Stand-ins for both Claude apps."""
    config = tmp_path / "Claude" / "claude_desktop_config.json"
    config.parent.mkdir()
    app = SimpleNamespace(config=config, code={}, calls=[], on_path=True)

    def run(command, **_):
        app.calls.append(command[1:])
        action, name = command[2:4]
        if action == "add" and name in app.code:
            return SimpleNamespace(returncode=1, stdout="", stderr=f"MCP server {name} already exists in user config")
        if action == "add":
            app.code[name] = command[command.index("--") + 1 :]
        else:
            del app.code[name]
        return SimpleNamespace(returncode=0, stdout="ok", stderr="")

    monkeypatch.setattr(connect, "desktop_config", lambda: config)
    monkeypatch.setattr(connect.shutil, "which", lambda _: "/bin/claude" if app.on_path else None)
    monkeypatch.setattr(connect.subprocess, "run", run)
    return app


@pytest.fixture
def account(telegram, monkeypatch):
    """Signing in asks for the phone number and a code, like the real thing. One chat to choose from."""
    who = SimpleNamespace(starts=[], ended_from_phone=False)

    async def start(self, phone, code_callback, password):
        phone()
        if who.starts:
            raise who.starts.pop(0)
        code_callback()
        self.session.save = lambda: NEW_KEY

    async def get_me(self):
        return SimpleNamespace(id=ME, phone="15550142")

    async def dialogs(self, limit):
        if who.ended_from_phone:
            who.ended_from_phone = False
            raise errors.AuthKeyUnregisteredError(request=None)
        return
        yield

    monkeypatch.setattr(TelegramClient, "start", start)
    monkeypatch.setattr(TelegramClient, "get_me", get_me)
    monkeypatch.setattr(TelegramClient, "iter_dialogs", dialogs)
    return who


def never_set_up():
    cfg.delete_session()
    cfg.config_path().unlink()


async def test_setup_from_nothing(account, claude, answers, capsys):
    never_set_up()
    answers.typed += ["123", GOOD_HASH, "+1 555 0142", "11111", "", "y", "y"]
    assert await cli.setup(60) == 0
    assert answers.typed == []
    assert cfg.load_session() == NEW_KEY and cfg.load_config().api_id == 123
    assert claude.code["telegram"][1:] == ["serve"]
    assert json.loads(claude.config.read_text())["mcpServers"]["telegram"] == connect.server()
    out = capsys.readouterr().out
    assert out.index("Step 1 of 3") < out.index("Step 2 of 3") < out.index("Step 3 of 3")
    assert "cannot read any chat yet" in out and "All set" not in out  # none were chosen
    assert GOOD_HASH not in out


async def test_setup_again_keeps_the_login_and_the_chats(account, claude, answers, telegram, capsys):
    answers.typed += ["", "y", "n"]
    before = cfg.load_config()
    assert await cli.setup(60) == 0
    assert cfg.load_config() == before and cfg.load_session() == "" and telegram.sent == []
    assert "All set" in capsys.readouterr().out and not claude.config.exists()


async def test_setup_logs_in_again_if_the_login_was_ended_from_the_phone(account, claude, answers):
    cfg.save_api_hash(GOOD_HASH)
    account.ended_from_phone = True
    answers.typed += ["+1 555 0142", "11111", "", "n", "n"]
    assert await cli.setup(60) == 0
    assert cfg.load_session() == NEW_KEY


async def test_a_wrong_phone_number_is_asked_for_again(account, claude, answers, capsys):
    never_set_up()
    account.starts = [errors.PhoneNumberInvalidError(request=None)]
    answers.typed += ["123", GOOD_HASH, "555", "+1 555 0142", "11111"]
    assert await cli.login() == 0
    assert "Start with +" in capsys.readouterr().out


async def test_after_too_many_wrong_codes_the_api_keys_are_remembered(account, claude, answers):
    never_set_up()
    account.starts = [RuntimeError("3 consecutive sign-in attempts failed. Aborting")]
    answers.typed += ["123", GOOD_HASH, "+1 555 0142"]
    assert await cli.login() == 1
    assert cfg.load_session() is None and cfg.load_config().logged_in_at is None
    answers.typed += ["+1 555 0142", "11111"]
    assert await cli.login() == 0


async def test_refused_api_keys_are_asked_for_again(account, claude, answers):
    never_set_up()
    account.starts = [errors.ApiIdInvalidError(request=None)]
    answers.typed += ["123", GOOD_HASH, "+1 555 0142"]
    assert await cli.login() == 1
    assert cfg.load_api_hash() is None
    answers.typed += ["456", GOOD_HASH, "+1 555 0142", "11111"]
    assert await cli.login() == 0
    assert cfg.load_config().api_id == 456


def test_connecting_keeps_other_desktop_settings(claude, answers):
    mine = {"mcpServers": {"other": {"command": "x"}}, "preferences": {"theme": "dark"}}
    claude.config.write_text(json.dumps(mine))
    claude.config.chmod(0o600)
    claude.on_path = False
    answers.typed += ["y"]
    assert connect.connect()
    after = json.loads(claude.config.read_text())
    assert after["mcpServers"].pop("telegram") == connect.server() and after == mine
    assert claude.config.stat().st_mode & 0o777 == 0o600
    assert json.loads((claude.config.parent / "claude_desktop_config.before-telegram-reader.json").read_text()) == mine


@pytest.mark.parametrize("broken", ["{not json", "[]", '{"mcpServers": []}'])
def test_unreadable_desktop_settings_are_left_alone(claude, answers, capsys, broken):
    claude.config.write_text(broken)
    claude.on_path = False
    answers.typed += ["y"]
    assert not connect.connect()
    assert claude.config.read_text() == broken
    assert '"mcpServers"' in capsys.readouterr().out  # shows what to add by hand


@pytest.mark.parametrize("answer, replaced", [("n", False), ("y", True)])
def test_a_server_with_the_same_name_is_replaced_only_if_asked(claude, answers, answer, replaced):
    old = {"command": "/old", "args": []}
    claude.code["telegram"] = ["/old"]
    claude.config.write_text(json.dumps({"mcpServers": {"telegram": old}}))
    answers.typed += ["y", answer, "y", answer]
    assert connect.connect()
    assert (claude.code["telegram"] != ["/old"]) == replaced
    assert (json.loads(claude.config.read_text())["mcpServers"]["telegram"] != old) == replaced


def test_saying_no_changes_nothing(claude, answers, capsys):
    answers.typed += ["n", "maybe", "n"]
    assert not connect.connect()
    assert claude.calls == [] and not claude.config.exists()
    assert "Type y or n" in capsys.readouterr().out
