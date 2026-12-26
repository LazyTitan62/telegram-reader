"""Read-only access to the Telegram chats you approve."""

from __future__ import annotations

import argparse
import asyncio
import re
import sys
from datetime import datetime
from getpass import getpass

from keyring.errors import KeyringError
from telethon import errors, types, utils

from . import config as cfg
from .client import LOGIN, PICK_CHATS, BlockedRequest, GuardedClient, end_login
from .connect import connect


def _when(iso: str) -> str:
    return datetime.fromisoformat(iso).astimezone().strftime("%A, %B %d, %Y at %H:%M")


def _ask_api_keys() -> tuple[int, str]:
    print("You need an API id and hash of your own. They are free:")
    print("  1. Open https://my.telegram.org and log in with your phone number.")
    print("     The code comes as a message in your Telegram app.")
    print('  2. Open "API development tools" and fill in the form. A title such as My Reader is fine.')
    print("  3. Copy the api_id and api_hash it shows, and paste them here.\n")
    while not (api_id := input("api_id: ").strip()).isdigit():
        print("The api_id is a number.")
    # Checked here because Telegram's own error does not say which of the two is wrong. Never print the hash.
    while not re.fullmatch(r"[0-9a-f]{32}", api_hash := getpass("api_hash (hidden as you type): ").strip().lower()):
        print(f"The api_hash is 32 characters, only 0-9 and a-f. That was {len(api_hash)} characters. Paste it again.")
    return int(api_id), api_hash


def _ask_phone() -> str:
    saved = cfg.load_phone()
    if saved is None:
        return input("Phone number with country code, e.g. +1 555 0142: ").strip()
    return input(f"Phone number (press Enter for the one ending {saved[-2:]}): ").strip() or saved


def _ask_password() -> str:
    password = getpass("Two-step verification password (hidden as you type): ")
    # Telethon waits out short rate limits and dropped connections in silence, which looks like a hang.
    print("Checking with Telegram. This can take a minute or two.", flush=True)
    return password


def _drop_orphan_key() -> bool:
    """Without config.json the old login cannot be ended from here, so only delete its key."""
    if cfg.load_config() is not None or cfg.load_session() is None:
        return False
    cfg.delete_session()
    print("The settings file is missing, so an earlier login could not be ended. Its key is deleted.")
    print('Also end "Telegram Reader (read only)" in Telegram, under Settings > Devices.\n')
    return True


async def _sign_in(client: GuardedClient) -> None:
    while True:
        try:
            await client.start(
                phone=_ask_phone,
                code_callback=lambda: input("Login code, sent to your Telegram app: ").strip(),
                password=_ask_password,
            )
            return
        except errors.PhoneNumberInvalidError:
            print("Telegram does not know that number. Start with + and the country code.")


async def login() -> int:
    if not _drop_orphan_key() and await end_login():
        print("Ended the previous login.")
    config, api_hash = cfg.load_config(), cfg.load_api_hash()
    if config is None or api_hash is None:
        api_id, api_hash = _ask_api_keys()
        config = cfg.Config(api_id, chats=config.chats if config else [], account_id=config and config.account_id)
    cfg.save_api_hash(api_hash)  # first, so a locked keychain stops us before there is a login to lose
    cfg.save_config(config)  # so another try after a wrong code does not ask for the API id and hash again

    client = GuardedClient(None, config.api_id, api_hash, allowed=LOGIN)
    try:
        await _sign_in(client)
        me = await client.get_me()
        if config.account_id != me.id:
            config.chats = []  # approvals belong to one account
        config.account_id, config.logged_in_at = me.id, cfg.now()
        # The date first, so there is never a key that the settings say nothing about.
        cfg.save_config(config)
        cfg.save_session(client.session.save())
    except (errors.ApiIdInvalidError, errors.ApiIdPublishedFloodError):
        cfg.delete_api_hash()  # so the next try asks for both again
        print("\nTelegram did not accept that API id and hash. Run this again and copy both once more.")
        return 1
    except BlockedRequest:
        raise
    except RuntimeError:  # how Telethon says that the code was wrong three times
        print("\nThat code was wrong three times. Run this again to get a new one.")
        return 1
    finally:
        await client.disconnect()

    print("\nLogged in until you run: telegram-reader logout. The key is in your keychain, not in a file.")
    if me.phone:
        cfg.save_phone(me.phone)
    return 0


def _step(n: int, title: str) -> None:
    print(f"\n--- Step {n} of 3: {title} ---\n")


async def setup(limit: int) -> int:
    """Everything a new user needs, in order. Safe to run again: it keeps a login that still works."""
    _step(1, "Log in to Telegram")
    config = cfg.load_config()
    kept = config is not None and config.logged_in_at is not None and cfg.load_session() is not None
    if kept:
        print(f"Already logged in, since {_when(config.logged_in_at)}.")
    elif code := await login():
        return code

    _step(2, "Choose the chats Claude may read")
    try:
        code = await chats(limit)
    except errors.UnauthorizedError:
        if not kept:
            raise
        print("Telegram has ended that login, so log in again first.\n")
        code = await login() or await chats(limit)
    if code:
        return code

    _step(3, "Connect Claude")
    connected = connect()
    approved = cfg.load_config().chats
    if connected and approved:
        print(f"\nAll set. Open a new Claude session and ask: What's new in my Telegram chat with {approved[0].name}?")
    elif not approved:
        print("\nClaude cannot read any chat yet. To choose some, run: telegram-reader chats")
    return 0


def _to_chat(dialog) -> cfg.Chat | None:
    entity = dialog.entity
    if isinstance(entity, types.User):
        name = "Saved Messages" if entity.is_self else utils.get_display_name(entity) or "Deleted account"
        return cfg.Chat(entity.id, entity.access_hash or 0, "person", "user", name)
    if isinstance(entity, types.Channel):
        kind = "channel" if entity.broadcast else "group"
        return cfg.Chat(entity.id, entity.access_hash or 0, kind, "channel", entity.title)
    if isinstance(entity, types.Chat):
        return cfg.Chat(entity.id, 0, "group", "chat", entity.title)
    return None  # a chat this account can no longer open


def parse_picks(text: str, count: int) -> list[int]:
    """'1, 4-6' -> [0, 3, 4, 5]. Raises ValueError on anything out of range."""
    picks: list[int] = []
    for part in text.replace(",", " ").split():
        first, _, last = part.partition("-")
        start, end = int(first), int(last or first)
        if not 1 <= start <= end <= count:
            raise ValueError(part)
        picks += range(start - 1, end)
    return list(dict.fromkeys(picks))


async def chats(limit: int) -> int:
    config = cfg.load_config()
    session = cfg.load_session()
    if config is None or config.logged_in_at is None or session is None:
        print("Not logged in. Run: telegram-reader setup", file=sys.stderr)
        return 1
    client = GuardedClient(session, config.api_id, allowed=PICK_CHATS)
    try:
        await client.connect()
        options = [c async for d in client.iter_dialogs(limit=limit) if (c := _to_chat(d))]
    finally:
        await client.disconnect()

    # Keep approved chats that are too old to be in the recent list.
    listed = {(c.peer, c.id) for c in options}
    options += [c for c in config.chats if (c.peer, c.id) not in listed]
    approved = {(c.peer, c.id) for c in config.chats}
    if approved:
        print("Claude can read the chats marked with *.\n")
    for n, c in enumerate(options, 1):
        print(f"{'*' if (c.peer, c.id) in approved else ' '} {n:>3}  {c.name}  ({c.kind})")
    if approved:
        print("\nType the numbers of ALL the chats Claude may read, such as 1 4-6. This replaces the current choice.")
        print("Press Enter to keep it as it is, or type none to clear it.")
    else:
        print("\nType the numbers of the chats Claude may read, such as 1 4-6. Press Enter to choose none for now.")
    while True:
        answer = input("> ").strip()
        if not answer:
            print("No change." if approved else "None chosen.")
            return 0
        try:
            picks = [] if answer.lower() == "none" else parse_picks(answer, len(options))
            break
        except ValueError:
            print(f"Use numbers from 1 to {len(options)}, such as 1 4-6.")
    config.chats = [options[i] for i in picks]
    cfg.save_config(config)
    print("Claude can now read: " + (", ".join(c.name for c in config.chats) or "nothing"))
    return 0


async def status() -> int:
    config = cfg.load_config()
    if config is None or config.logged_in_at is None:
        print("Not logged in. To start, run: telegram-reader setup")
    else:
        print(f"Logged in since {_when(config.logged_in_at)}.")
    names = [c.name for c in config.chats] if config else []
    print("Approved chats: " + (", ".join(names) or "none"))
    return 0


async def logout() -> int:
    if _drop_orphan_key():
        return 0
    print("Logged out at Telegram, and the key is deleted." if await end_login() else "Not logged in.")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(prog="telegram-reader", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    first = commands.add_parser("setup", help="start here: log in, choose chats and connect Claude")
    pick = commands.add_parser("chats", help="change which chats Claude may read")
    for command in (first, pick):
        command.add_argument("--limit", type=int, default=60, help="how many recent chats to list (default 60)")
    commands.add_parser("status", help="show when you logged in and which chats are approved")
    commands.add_parser("logout", help="end the login now")
    commands.add_parser("login", help="log in again, ending any earlier login")
    commands.add_parser("connect", help="add this to Claude Code or the Claude desktop app")
    commands.add_parser("serve", help="run the MCP server (Claude starts this itself)")
    args = parser.parse_args()

    if args.command == "serve":
        from .server import build_server

        build_server().run()
        return
    if args.command in ("setup", "login", "chats", "connect") and not (sys.stdin.isatty() and sys.stdout.isatty()):
        sys.exit(f"`telegram-reader {args.command}` has to be run by a person in a terminal.")

    async def login_only() -> int:
        code = await login()
        if code == 0 and not cfg.load_config().chats:
            print("Claude cannot read any chat until you choose some. Next, run: telegram-reader chats")
        return code

    async def connect_only() -> int:
        return 0 if connect() else 1

    run = {
        "setup": lambda: setup(args.limit),
        "login": login_only,
        "chats": lambda: chats(args.limit),
        "connect": connect_only,
        "status": status,
        "logout": logout,
    }
    try:
        sys.exit(asyncio.run(run[args.command]()))
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nStopped.")
    except errors.UnauthorizedError:
        sys.exit("Telegram ended this login. Run: telegram-reader login")
    except errors.RPCError as e:
        sys.exit(f"Telegram refused: {e}")
    except KeyringError as e:
        sys.exit(f"Could not use the system keychain: {e}")
    except OSError as e:
        sys.exit(f"Could not reach Telegram: {e}")


if __name__ == "__main__":
    main()
