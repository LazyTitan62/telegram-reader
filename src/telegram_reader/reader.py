"""Reads messages from the approved chats and turns them into plain data."""

from __future__ import annotations

import asyncio
import re
from datetime import datetime, timedelta

from keyring.errors import KeyringError
from telethon import errors, types, utils

from . import config as cfg
from .client import READ, GuardedClient, end_login


class ReaderError(Exception):
    """A problem the person can fix; the message says how."""


NOT_LOGGED_IN = "Not logged in to Telegram. Run `telegram-reader login` in a terminal."
EXPIRED = "The 7-day Telegram login has expired. Run `telegram-reader login` in a terminal to start a new one."
NO_CHATS = "No chats are approved yet. Run `telegram-reader chats` in a terminal to choose some."

_DATE_ONLY = re.compile(r"\d{4}-\d{2}-\d{2}")


def parse_time(value: str | None, *, end_of_day: bool = False) -> datetime | None:
    """Parse an ISO date or time. No time zone means this computer's own."""
    if value is None or not value.strip():
        return None
    value = value.strip()
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise ReaderError(f"Could not read {value!r} as a date. Use 2026-12-24 or 2026-12-24T15:30.") from None
    if end_of_day and _DATE_ONLY.fullmatch(value):
        parsed += timedelta(days=1)
    return parsed.astimezone()


def input_peer(chat: cfg.Chat):
    if chat.peer == "user":
        return types.InputPeerUser(chat.id, chat.access_hash)
    if chat.peer == "channel":
        return types.InputPeerChannel(chat.id, chat.access_hash)
    return types.InputPeerChat(chat.id)


def describe_media(message) -> str | None:
    media = message.media
    if media is None:
        return None
    if isinstance(media, types.MessageMediaWebPage):
        return None  # a link preview; the link is already in the text
    if isinstance(media, types.MessageMediaPhoto):
        return "photo"
    if isinstance(media, types.MessageMediaDocument):
        if message.sticker:
            return "sticker"
        if message.voice:
            return "voice message"
        if message.video_note:
            return "video message"
        name = message.file.name if message.file else None
        kind = "video" if message.video else "audio" if message.audio else "file"
        return f"{kind}: {name}" if name else kind
    if isinstance(media, types.MessageMediaPoll):
        question = media.poll.question
        return f"poll: {getattr(question, 'text', question)}"
    return type(media).__name__.removeprefix("MessageMedia").lower()


def to_dict(message) -> dict:
    sender = "You" if message.out else utils.get_display_name(message.sender)
    out = {
        "id": message.id,
        "date": message.date.astimezone().isoformat(timespec="seconds"),
        "from": sender or message.post_author or "Unknown",
        "text": message.message or "",
    }
    if media := describe_media(message):
        out["media"] = media
    if message.reply_to_msg_id:
        out["reply_to"] = message.reply_to_msg_id
    if message.fwd_from:
        out["forwarded"] = True
    return out


class Reader:
    def __init__(self, client_factory=GuardedClient):
        self._factory = client_factory
        self._client = None
        self._login = None  # the expiry date of the login in use, which is unique to it
        self._lock = asyncio.Lock()

    def chats(self) -> list[cfg.Chat]:
        """The approved chats, read fresh so a change applies without a restart."""
        config = cfg.load_config()
        return config.chats if config else []

    def find(self, wanted: str) -> cfg.Chat:
        chats = self.chats()
        if not chats:
            raise ReaderError(NO_CHATS)
        key = wanted.strip().casefold()
        matches = [c for c in chats if str(c.id) == key]
        matches = matches or [c for c in chats if c.name.casefold() == key]
        matches = matches or [c for c in chats if key and key in c.name.casefold()]
        if len(matches) == 1:
            return matches[0]
        listing = ", ".join(f"{c.name} ({c.id})" for c in matches or chats)
        if matches:
            raise ReaderError(f"More than one approved chat matches {wanted!r}: {listing}. Use the id.")
        raise ReaderError(f"{wanted!r} is not an approved chat. Approved: {listing}.")

    async def _connected(self):
        """A connected client. Checks the login's age every time, so a server left running cannot outlive it."""
        async with self._lock:
            config = cfg.load_config()
            if config is None or config.expires_at is None:
                await self.close()
                raise ReaderError(NOT_LOGGED_IN)
            if config.expired():
                await self.close()
                await end_login(self._factory)
                raise ReaderError(EXPIRED)
            if config.expires_at != self._login:  # first use, or a new login since
                await self.close()
            if self._client is None:
                session = cfg.load_session()
                if session is None:
                    raise ReaderError(NOT_LOGGED_IN)
                self._client = self._factory(session, config.api_id, allowed=READ)
                self._login = config.expires_at
            if not self._client.is_connected():
                await self._client.connect()
            return self._client

    async def close(self) -> None:
        if self._client is not None:
            await self._client.disconnect()
            self._client = None

    async def _collect(self, chat: cfg.Chat, limit: int, since: datetime | None, **query) -> tuple[list[dict], bool]:
        """Up to `limit` messages, newest first, and whether older ones remain."""
        try:
            client = await self._connected()
            found: list[dict] = []
            async for message in client.iter_messages(input_peer(chat), **query):
                if since and message.date < since:
                    return found, False
                if message.action:  # "X joined the group" and the like
                    continue
                if len(found) == limit:
                    return found, True
                found.append(to_dict(message))
            return found, False
        except errors.UnauthorizedError:
            await self.close()
            raise ReaderError(NOT_LOGGED_IN) from None
        except errors.FloodWaitError as e:
            raise ReaderError(f"Telegram asked for a pause. Try again in {e.seconds} seconds.") from None
        except (errors.ChannelInvalidError, errors.ChannelPrivateError, errors.ChatIdInvalidError, errors.PeerIdInvalidError):
            raise ReaderError(
                f"Telegram no longer gives access to {chat.name!r}. Run `telegram-reader chats` to choose chats again."
            ) from None
        except KeyringError as e:
            raise ReaderError(f"Could not open the system keychain: {e}") from None
        except OSError:
            raise ReaderError("Could not reach Telegram. Check the internet connection and try again.") from None

    async def read(
        self, chat: str, limit: int, since: str | None = None, until: str | None = None, before_id: int | None = None
    ) -> dict:
        target = self.find(chat)
        after, before = parse_time(since), parse_time(until, end_of_day=True)
        messages, more = await self._collect(target, limit, after, offset_date=before, offset_id=before_id or 0)
        result = {"chat": target.name, "messages": messages[::-1], "older_messages": more}
        if more:
            result["next_before_id"] = messages[-1]["id"]
        return result

    async def search(self, query: str, chat: str | None, limit: int, since: str | None = None) -> dict:
        if not query.strip():
            raise ReaderError("Give a word or phrase to search for.")
        targets = [self.find(chat)] if chat else self.chats()
        if not targets:
            raise ReaderError(NO_CHATS)
        after = parse_time(since)
        hits: list[dict] = []
        more = False
        for target in targets:
            found, remaining = await self._collect(target, limit, after, search=query)
            more = more or remaining
            hits += [{"chat": target.name, **m} for m in found]
        hits.sort(key=lambda m: datetime.fromisoformat(m["date"]), reverse=True)
        return {"query": query, "messages": hits[:limit], "more_matches": more or len(hits) > limit}
