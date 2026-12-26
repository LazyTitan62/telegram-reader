import os
import stat
import sys

import pytest
from mcp import Client, StdioServerParameters
from telethon import errors, types

from telegram_reader import config as cfg
from telegram_reader.cli import _to_chat, parse_picks
from telegram_reader.server import build_server

from conftest import ANA, TEAM, message


async def call(name, **args):
    async with Client(build_server()) as client:
        result = await client.call_tool(name, args)
    if result.is_error:
        return result.content[0].text
    return result.structured_content


async def test_only_reading_tools_exist(telegram):
    async with Client(build_server()) as client:
        tools = (await client.list_tools()).tools
    assert {t.name for t in tools} == {"list_chats", "read_messages", "search_messages"}
    assert all(t.annotations.read_only_hint for t in tools)


async def test_list_chats(telegram):
    chats = (await call("list_chats"))["chats"]
    assert [c["name"] for c in chats] == ["Ana", "Team Chat", "Old Team"]
    assert "access_hash" not in chats[0]


async def test_direct_chat_names_both_sides(telegram):
    got = await call("read_messages", chat="ana")
    assert [(m["from"], m["text"]) for m in got["messages"]] == [
        ("Ana", "Lunch on Friday?"),
        ("You", "Yes, noon works"),
    ]
    assert got["older_messages"] is False


async def test_paging_covers_everything_once(telegram):
    seen, before = [], None
    while True:
        got = await call("read_messages", chat="Team Chat", limit=120, **({"before_id": before} if before else {}))
        seen = [m["id"] for m in got["messages"]] + seen
        if not got["older_messages"]:
            break
        before = got["next_before_id"]
    assert seen == list(range(1, 251))


async def test_since_and_until(telegram):
    got = await call("read_messages", chat="Team Chat", since="2026-12-20T12:00+00:00", until="2026-12-20T15:00+00:00")
    assert [m["id"] for m in got["messages"]] == [3, 4, 5]
    whole_day = await call("read_messages", chat="Team Chat", since="2026-12-22", until="2026-12-22")
    assert {m["date"][:10] for m in whole_day["messages"]} == {"2026-12-22"}
    assert len(whole_day["messages"]) == 24


async def test_search_one_and_all(telegram):
    one = await call("search_messages", query="budget", chat="Team Chat", limit=5)
    assert [m["id"] for m in one["messages"]] == [249, 247, 245, 243, 241]
    assert one["more_matches"] is True
    every = await call("search_messages", query="budget from")
    assert [m["chat"] for m in every["messages"]] == ["Old Team"]


async def test_other_chats_are_refused(telegram):
    assert "not an approved chat" in await call("read_messages", chat="Bank")
    assert "not an approved chat" in await call("read_messages", chat="@someone")
    assert "not an approved chat" in await call("search_messages", query="x", chat="999")
    assert "More than one" in await call("read_messages", chat="team")
    assert telegram.sent == []


async def test_removing_a_chat_applies_at_once(telegram):
    async with Client(build_server()) as client:
        assert not (await client.call_tool("read_messages", {"chat": "Ana"})).is_error
        config = cfg.load_config()
        config.chats = [c for c in config.chats if c.id != ANA]
        cfg.save_config(config)
        assert (await client.call_tool("read_messages", {"chat": "Ana"})).is_error


async def test_media_events_and_replies(telegram):
    dm = types.PeerUser(ANA)
    telegram.history[("user", ANA)] += [
        message(3, dm, "", media=types.MessageMediaPhoto()),
        message(
            4, dm, "the deck",
            media=types.MessageMediaDocument(document=types.Document(
                id=1, access_hash=1, file_reference=b"", date=None, mime_type="application/pdf", size=9, dc_id=1,
                attributes=[types.DocumentAttributeFilename("deck.pdf")])),
            reply_to=types.MessageReplyHeader(reply_to_msg_id=2),
        ),
        types.MessageService(id=5, peer_id=dm, date=message(5, dm, "").date, action=types.MessageActionPinMessage()),
    ]  # fmt: skip
    got = (await call("read_messages", chat="Ana"))["messages"]
    assert [m["id"] for m in got] == [1, 2, 3, 4]
    assert got[2]["media"] == "photo"
    assert (got[3]["media"], got[3]["reply_to"]) == ("file: deck.pdf", 2)


async def test_clear_errors(telegram):
    assert "Could not read" in await call("read_messages", chat="Ana", since="yesterday")
    telegram.fail = errors.FloodWaitError(request=None, capture=30)
    assert "30 seconds" in await call("read_messages", chat="Ana")
    telegram.fail = errors.AuthKeyUnregisteredError(request=None)
    assert "telegram-reader login" in await call("read_messages", chat="Ana")
    cfg.delete_session()
    assert "telegram-reader login" in await call("read_messages", chat="Ana")


async def test_real_process_over_stdio(home):
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "telegram_reader.cli", "serve"], env={**os.environ}
    )
    async with Client(params) as client:
        assert len((await client.list_tools()).tools) == 3
        result = await client.call_tool("list_chats", {})
    assert result.is_error and "telegram-reader chats" in result.content[0].text


async def test_the_key_never_touches_disk(home):
    cfg.save_session("secret-key")
    cfg.save_api_hash("secret-hash")
    cfg.save_config(cfg.Config(1))
    assert stat.S_IMODE(home.stat().st_mode) == 0o700
    assert {stat.S_IMODE(p.stat().st_mode) for p in home.iterdir()} == {0o600}
    assert all("secret" not in p.read_text() for p in home.iterdir())


def test_choosing_chats():
    assert parse_picks("1, 4-6 4", 9) == [0, 3, 4, 5]
    for bad in ("0", "10", "3-1", "x", "-2"):
        with pytest.raises(ValueError):
            parse_picks(bad, 9)

    class D:
        def __init__(self, entity):
            self.entity = entity

    group = types.Channel(id=TEAM, title="Team Chat", photo=None, date=None, megagroup=True, access_hash=3)
    assert _to_chat(D(group)) == cfg.Chat(TEAM, 3, "group", "channel", "Team Chat")
    assert _to_chat(D(types.User(id=1, is_self=True, access_hash=2))).name == "Saved Messages"
    assert _to_chat(D(types.ChatForbidden(id=1, title="gone"))) is None
