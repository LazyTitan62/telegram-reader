"""A login has no time limit. When it does end, it ends at Telegram before the key is deleted."""

import json
from datetime import datetime, timedelta, timezone

import pytest
from mcp import Client
from telethon import errors, functions

from telegram_reader import cli
from telegram_reader import config as cfg
from telegram_reader.server import build_server


def set_login_date(value):
    config = cfg.load_config()
    config.logged_in_at = value
    cfg.save_config(config)


def ended_at_telegram(telegram):
    return [type(r) for r in telegram.sent].count(functions.auth.LogOutRequest)


async def test_an_old_login_still_works(telegram):
    set_login_date((datetime.now(timezone.utc) - timedelta(days=400)).isoformat())
    async with Client(build_server()) as client:
        assert not (await client.call_tool("read_messages", {"chat": "Ana"})).is_error
    assert ended_at_telegram(telegram) == 0


async def test_logout_ends_everywhere_and_keeps_approvals(telegram):
    async with Client(build_server()) as client:
        assert not (await client.call_tool("read_messages", {"chat": "Ana"})).is_error
        await cli.logout()  # the same server, still running and connected
        result = await client.call_tool("read_messages", {"chat": "Ana"})
        assert result.is_error and "telegram-reader login" in result.content[0].text
    assert ended_at_telegram(telegram) == 1 and cfg.load_session() is None
    assert [c.name for c in cfg.load_config().chats] == ["Ana", "Team Chat", "Old Team"]


async def test_offline_keeps_the_key_so_it_can_still_be_ended(telegram):
    telegram.fail = ConnectionError("offline")
    with pytest.raises(ConnectionError):
        await cli.logout()
    assert cfg.load_session() is not None
    telegram.fail = None
    await cli.logout()
    assert cfg.load_session() is None and ended_at_telegram(telegram) == 2


async def test_already_ended_from_the_phone(telegram):
    telegram.fail = errors.AuthKeyUnregisteredError(request=None)
    await cli.logout()
    assert cfg.load_session() is None


async def test_a_login_with_no_date_is_not_used(telegram):
    set_login_date(None)
    async with Client(build_server()) as client:
        assert (await client.call_tool("read_messages", {"chat": "Ana"})).is_error
    assert telegram.sent == []


async def test_a_new_login_is_picked_up_without_a_restart(telegram):
    async with Client(build_server()) as client:
        await client.call_tool("read_messages", {"chat": "Ana"})
        await cli.end_login()
        assert (await client.call_tool("read_messages", {"chat": "Ana"})).is_error
        cfg.save_session("")
        set_login_date(cfg.now())
        assert not (await client.call_tool("read_messages", {"chat": "Ana"})).is_error


async def test_settings_from_when_logins_ended_after_7_days_still_work(telegram):
    raw = json.loads(cfg.config_path().read_text())
    del raw["logged_in_at"]
    raw |= {"expires_at": "2026-01-08T10:00:00+00:00", "reminded_for": None}  # long past
    cfg.config_path().write_text(json.dumps(raw))
    assert cfg.load_config().logged_in_at == "2026-01-01T10:00:00+00:00"
    async with Client(build_server()) as client:
        assert not (await client.call_tool("read_messages", {"chat": "Ana"})).is_error
    assert ended_at_telegram(telegram) == 0


@pytest.mark.parametrize("command", ["setup", "login", "chats", "connect"])
def test_approving_needs_a_person_at_a_terminal(command, monkeypatch, home):
    monkeypatch.setattr("sys.argv", ["telegram-reader", command])
    with pytest.raises(SystemExit, match="by a person"):
        cli.main()
