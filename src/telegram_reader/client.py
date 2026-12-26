"""A Telegram client that refuses every request not on a short list.

Telethon funnels all of its high-level methods (send_message, delete_dialog,
send_read_acknowledge and so on) through `_call`. Checking there means a blocked
request never leaves this machine, whichever method it came from.
"""

from __future__ import annotations

from telethon import TelegramClient, errors, functions, types, utils
from telethon.sessions import StringSession

from . import config as cfg

# Requests that return the messages of one chat. Each is checked against the
# approved chats as well.
READ_CHAT = frozenset({functions.messages.GetHistoryRequest, functions.messages.SearchRequest})

# What the MCP server may ask Telegram for. None of these change anything,
# and none of them mark messages as read.
READ = READ_CHAT | {
    functions.help.GetConfigRequest,
    functions.updates.GetStateRequest,
    functions.users.GetUsersRequest,
}

# `telegram-reader chats` needs the list of chats to choose from, but not their messages.
PICK_CHATS = (READ - READ_CHAT) | {functions.messages.GetDialogsRequest}

# `telegram-reader login` needs the sign-in steps, and nothing else.
LOGIN = (READ - READ_CHAT) | {
    functions.account.GetPasswordRequest,
    functions.auth.CheckPasswordRequest,
    functions.auth.ResendCodeRequest,
    functions.auth.SendCodeRequest,
    functions.auth.SignInRequest,
    functions.updates.GetDifferenceRequest,
}

# Connecting asks who is logged in, so ending a login needs that too.
LOGOUT = frozenset(
    {functions.help.GetConfigRequest, functions.users.GetUsersRequest, functions.auth.LogOutRequest}
)


class BlockedRequest(RuntimeError):
    """The request is not allowed, so it was not sent."""


def approved_peers() -> set[tuple[str, int]]:
    config = cfg.load_config()
    return {(c.peer, c.id) for c in config.chats} if config else set()


def _peer_key(peer) -> tuple[str, int] | None:
    match peer:
        case types.InputPeerUser():
            return "user", peer.user_id
        case types.InputPeerChannel():
            return "channel", peer.channel_id
        case types.InputPeerChat():
            return "chat", peer.chat_id
    return None


class GuardedClient(TelegramClient):
    def __init__(self, session: str | None, api_id: int, api_hash: str | None = None, *, allowed: frozenset):
        self._allowed = allowed
        super().__init__(
            StringSession(session),
            api_id,
            # Telegram only asks for the hash while logging in.
            api_hash or "only-needed-to-log-in",
            # The name shown in Telegram under Settings > Devices.
            device_model="Telegram Reader (read only)",
            app_version="0.1.0",
            receive_updates=False,
        )

    async def _on_login(self, user):
        """Telethon calls this on every connect, and its version also fetches the account's updates.

        Those can hold messages from any chat, and nothing here uses them, so remember only who is logged in.
        """
        self._mb_entity_cache.set_self_user(user.id, user.bot, user.access_hash)
        self._authorized = True
        return user

    async def _call(self, sender, request, *args, **kwargs):
        for r in request if utils.is_list_like(request) else [request]:
            # Exact type, so a wrapper such as InvokeWithoutUpdates cannot carry
            # a blocked request through.
            if type(r) not in self._allowed:
                raise BlockedRequest(f"{type(r).__name__} is not allowed: this client is read only")
            if type(r) in READ_CHAT and _peer_key(r.peer) not in approved_peers():
                raise BlockedRequest("That chat is not approved")
        return await super()._call(sender, request, *args, **kwargs)


async def end_login(client_factory=GuardedClient) -> bool:
    """End the saved login at Telegram, then delete the key. False if there was none.

    Ending it at Telegram is what makes a stolen copy of the key useless. If
    Telegram cannot be reached this raises and keeps the key, because the key is
    needed to end the login on the next try.
    """
    config, session = cfg.load_config(), cfg.load_session()
    if session is None:
        return False
    if config is None:
        raise ConnectionError("config.json is missing. End the login in Telegram under Settings > Devices.")
    client = client_factory(session, config.api_id, allowed=LOGOUT)
    try:
        await client.connect()
        await client(functions.auth.LogOutRequest())
    except errors.UnauthorizedError:
        pass  # Telegram had already ended it
    finally:
        await client.disconnect()
    cfg.delete_session()
    config.logged_in_at = None
    cfg.save_config(config)
    return True
