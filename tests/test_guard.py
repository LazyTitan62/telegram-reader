"""Nothing that changes the account may reach the network."""

import pytest
from telethon import functions, types
from telethon.tl.tlobject import TLRequest

from telegram_reader import config as cfg
from telegram_reader.client import LOGIN, LOGOUT, PICK_CHATS, READ, READ_CHAT, BlockedRequest, GuardedClient

PEER = types.InputPeerUser(5, 6)
CHANNEL = types.InputPeerChannel(5, 6)


class Sender:
    """Records anything that would have gone out."""

    def __init__(self):
        self.sent = []

    def send(self, request, ordered=False):
        self.sent.append(request)
        raise AssertionError("a request reached the network")


@pytest.fixture
async def client(home):
    cfg.save_config(cfg.Config(1, 1, cfg.new_expiry(), [cfg.Chat(5, 6, "person", "user", "Ana")]))
    c = GuardedClient(None, 1, "hash", allowed=READ)
    c._sender = Sender()
    c._mb_entity_cache.set_self_user(1, False, 1)  # known account, so no lookup comes first
    return c


@pytest.mark.parametrize(
    "act",
    [
        lambda c: c.send_message(PEER, "hi"),
        lambda c: c.edit_message(PEER, 1, "changed"),
        lambda c: c.delete_messages(PEER, [1]),
        lambda c: c.delete_messages(CHANNEL, [1]),
        lambda c: c.forward_messages(PEER, [1], PEER),
        lambda c: c.send_read_acknowledge(PEER, max_id=1),
        lambda c: c.send_read_acknowledge(CHANNEL, max_id=1),
        lambda c: c.pin_message(PEER, 1),
        lambda c: c.delete_dialog(PEER),
        lambda c: c.edit_folder(PEER, 1),
        lambda c: c.log_out(),
        lambda c: c(functions.account.UpdateProfileRequest(first_name="x")),
        lambda c: c([functions.updates.GetStateRequest(), functions.contacts.GetContactsRequest(0)]),
        lambda c: c(functions.InvokeWithoutUpdatesRequest(functions.account.DeleteAccountRequest("x"))),
    ],
)
async def test_writes_never_leave(client, act):
    with pytest.raises(BlockedRequest):
        await act(client)
    assert client._sender.sent == []


async def test_approved_chat_does_leave(client):
    with pytest.raises(AssertionError, match="reached the network"):
        await client.get_messages(PEER, limit=1)


@pytest.mark.parametrize("peer", [CHANNEL, types.InputPeerUser(9, 9), types.InputPeerChat(5), types.InputPeerSelf()])
@pytest.mark.parametrize("query", [{}, {"search": "x"}])
async def test_unapproved_chats_never_leave(client, peer, query):
    with pytest.raises(BlockedRequest):
        await client.get_messages(peer, limit=1, **query)
    assert client._sender.sent == []


async def test_searching_everything_never_leaves(client):
    with pytest.raises(BlockedRequest):
        await client.get_messages(None, limit=1, search="x")
    assert client._sender.sent == []


def test_lists_hold_only_reads_and_sign_in_steps():
    names = {r.__name__ for r in READ | PICK_CHATS}
    assert all(n.startswith(("Get", "Search")) for n in names)
    assert not READ_CHAT & (PICK_CHATS | LOGIN | LOGOUT)
    assert {r.__name__ for r in LOGIN - READ} == {
        "CheckPasswordRequest", "GetDifferenceRequest", "GetPasswordRequest",
        "ResendCodeRequest", "SendCodeRequest", "SignInRequest",
    }  # fmt: skip
    assert {r.__name__ for r in LOGOUT - READ} == {"LogOutRequest"}
    assert all(issubclass(r, TLRequest) for r in LOGIN | LOGOUT | PICK_CHATS)
