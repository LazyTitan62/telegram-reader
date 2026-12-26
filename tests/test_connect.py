"""Telethon's own connect step, which the other tests replace. It sends requests too, so they have to be allowed."""

import asyncio

import pytest
from telethon import functions, types
from telethon.network import MTProtoSender

from telegram_reader import config as cfg
from telegram_reader.client import PICK_CHATS, READ, GuardedClient, end_login

from conftest import ME, T0, user

WRAPPERS = (functions.InvokeWithLayerRequest, functions.InvokeWithoutUpdatesRequest, functions.InitConnectionRequest)
CONNECT = [functions.help.GetConfigRequest, functions.users.GetUsersRequest]


@pytest.fixture
def wire(home, monkeypatch):
    """A logged-in account at the far end of the connection. Returns the types of the requests that reach it."""
    sent = []

    async def connect(self, connection):
        self._user_connected = True
        return True

    async def disconnect(self):
        self._user_connected = False

    def send(self, request, ordered=False):
        while isinstance(request, WRAPPERS):
            request = request.query
        sent.append(type(request))
        answer = asyncio.get_running_loop().create_future()
        if isinstance(request, functions.users.GetUsersRequest):
            answer.set_result([user(ME, "Me", me=True)])
        elif isinstance(request, functions.auth.LogOutRequest):
            answer.set_result(types.auth.LoggedOut())
        elif isinstance(request, functions.updates.GetStateRequest):
            answer.set_result(types.updates.State(pts=1, qts=0, date=T0, seq=1, unread_count=0))
        else:
            answer.set_result(None)
        return answer

    async def never():
        await asyncio.Event().wait()

    monkeypatch.setattr(MTProtoSender, "disconnected", property(lambda self: never()))
    monkeypatch.setattr(MTProtoSender, "connect", connect)
    monkeypatch.setattr(MTProtoSender, "disconnect", disconnect)
    monkeypatch.setattr(MTProtoSender, "send", send)
    return sent


@pytest.mark.parametrize("allowed", [READ, PICK_CHATS], ids=["read", "chats"])
async def test_connecting_asks_only_who_is_logged_in(wire, allowed):
    client = GuardedClient(None, 1, allowed=allowed)
    await client.connect()
    await client.disconnect()
    assert wire == CONNECT  # in particular no GetDifference, which returns messages from any chat


async def test_a_real_connection_can_end_the_login(wire):
    cfg.save_config(cfg.Config(1, ME, cfg.new_expiry()))
    cfg.save_session("")
    assert await end_login()
    assert wire == [*CONNECT, functions.auth.LogOutRequest]
    assert cfg.load_session() is None
