from datetime import datetime, timedelta, timezone

import pytest
from mcp import Client
from telethon import errors, functions

from telegram_reader import autoexpire, cli
from telegram_reader import config as cfg
from telegram_reader.server import build_server


def age(days):
    """Pretend the login was made this many days ago."""
    config = cfg.load_config()
    config.expires_at = (datetime.now(timezone.utc) + cfg.LOGIN_LIFETIME - timedelta(days=days)).isoformat()
    cfg.save_config(config)


def ended_at_telegram(telegram):
    return [type(r) for r in telegram.sent].count(functions.auth.LogOutRequest)


def test_lifetime_is_seven_days():
    left = datetime.fromisoformat(cfg.new_expiry()) - datetime.now(timezone.utc)
    assert timedelta(days=6, hours=23) < left <= timedelta(days=7)


async def test_works_until_day_seven_then_ends_everywhere(telegram):
    async with Client(build_server()) as client:
        age(6.99)
        assert not (await client.call_tool("read_messages", {"chat": "Ana"})).is_error
        age(7.01)  # the same server, still running and connected
        result = await client.call_tool("read_messages", {"chat": "Ana"})
        assert result.is_error and "expired" in result.content[0].text
        assert ended_at_telegram(telegram) == 1
        assert cfg.load_session() is None
        result = await client.call_tool("read_messages", {"chat": "Ana"})
        assert result.is_error and "telegram-reader login" in result.content[0].text
    assert [c.name for c in cfg.load_config().chats] == ["Ana", "Team Chat", "Old Team"]  # approvals are kept


async def test_offline_keeps_the_key_so_it_can_still_be_ended(telegram):
    age(8)
    telegram.fail = ConnectionError("offline")
    async with Client(build_server()) as client:
        assert (await client.call_tool("read_messages", {"chat": "Ana"})).is_error
    assert cfg.load_session() is not None
    telegram.fail = None
    await cli.expire()
    assert cfg.load_session() is None and ended_at_telegram(telegram) == 2


async def test_hourly_job(telegram):
    await cli.expire()
    assert cfg.load_session() is not None and telegram.sent == []
    age(7.01)
    await cli.expire()
    assert cfg.load_session() is None and ended_at_telegram(telegram) == 1
    await cli.expire()
    assert ended_at_telegram(telegram) == 1


async def test_one_reminder_the_day_before_and_one_notice_at_the_end(telegram, notifications):
    age(5.9)
    await cli.expire()
    assert notifications == []
    age(6.1)
    await cli.expire()
    await cli.expire()
    assert notifications == ["Telegram login ends soon"]
    assert telegram.sent == [] and not cfg.load_config().expired()  # a reminder neither ends nor extends the login
    age(7.01)
    await cli.expire()
    await cli.expire()
    assert notifications == ["Telegram login ends soon", "Telegram login ended"]


async def test_already_ended_from_the_phone(telegram):
    age(8)
    telegram.fail = errors.AuthKeyUnregisteredError(request=None)
    await cli.expire()
    assert cfg.load_session() is None


async def test_a_login_with_no_date_is_not_used(telegram):
    config = cfg.load_config()
    config.expires_at = None
    cfg.save_config(config)
    async with Client(build_server()) as client:
        assert (await client.call_tool("read_messages", {"chat": "Ana"})).is_error
    assert telegram.sent == []


async def test_a_new_login_is_picked_up_without_a_restart(telegram):
    async with Client(build_server()) as client:
        await client.call_tool("read_messages", {"chat": "Ana"})
        await cli.end_login()
        assert (await client.call_tool("read_messages", {"chat": "Ana"})).is_error
        cfg.save_session("")
        age(0)
        assert not (await client.call_tool("read_messages", {"chat": "Ana"})).is_error


def test_job_runs_this_install_hourly():
    job = autoexpire.job()
    assert job["StartInterval"] == 3600 and job["RunAtLoad"]
    assert job["ProgramArguments"][1:] == ["-m", "telegram_reader.cli", "expire"]


@pytest.mark.parametrize("command", ["login", "chats"])
def test_approving_needs_a_person_at_a_terminal(command, monkeypatch, home):
    monkeypatch.setattr("sys.argv", ["telegram-reader", command])
    with pytest.raises(SystemExit, match="by a person"):
        cli.main()
