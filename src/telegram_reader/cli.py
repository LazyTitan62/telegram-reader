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

from . import autoexpire, notify
from . import config as cfg
from .client import LOGIN, PICK_CHATS, GuardedClient, end_login


LOG_IN_AGAIN = "To log in again, open Telegram login on your Desktop, or run telegram-reader login."


def _when(iso: str) -> str:
    return datetime.fromisoformat(iso).astimezone().strftime("%A, %B %d at %H:%M")


def _ask_api_keys() -> tuple[int, str]:
    print("Telegram needs an API id and hash of your own. Get them at https://my.telegram.org")
    print('under "API development tools".\n')
    while not (api_id := input("API id: ").strip()).isdigit():
        print("The API id is a number.")
    # Checked here because Telegram's own error does not say which of the two is wrong. Never print the hash.
    while not re.fullmatch(r"[0-9a-f]{32}", api_hash := getpass("API hash (hidden as you type): ").strip().lower()):
        print(f"The API hash is 32 characters, only 0-9 and a-f. That was {len(api_hash)} characters. Paste it again.")
    return int(api_id), api_hash


def _ask_phone() -> str:
    saved = cfg.load_phone()
    if saved is None:
        return input("Phone number, with country code: ").strip()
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


async def login() -> int:
    if not _drop_orphan_key() and await end_login():
        print("Ended the previous login.")
    config, api_hash = cfg.load_config(), cfg.load_api_hash()
    if config is None or api_hash is None:
        api_id, api_hash = _ask_api_keys()
        config = cfg.Config(api_id, chats=config.chats if config else [], account_id=config and config.account_id)
    cfg.save_api_hash(api_hash)  # first, so a locked keychain stops us before there is a login to lose

    client = GuardedClient(None, config.api_id, api_hash, allowed=LOGIN)
    try:
        await client.start(
            phone=_ask_phone,
            code_callback=lambda: input("Login code from Telegram: ").strip(),
            password=_ask_password,
        )
        me = await client.get_me()
        if config.account_id != me.id:
            config.chats = []  # approvals belong to one account
        config.account_id, config.expires_at = me.id, cfg.new_expiry()
        # The date first: a key with no date would never be used, but never ended either.
        cfg.save_config(config)
        cfg.save_session(client.session.save())
    finally:
        await client.disconnect()

    print(f"\nLogged in until {_when(config.expires_at)}. The key is in your keychain, not in a file.")
    if not autoexpire.install():
        print("The hourly expiry job could not be installed, so the login ends the first time")
        print("telegram-reader runs after that date. To end it sooner: telegram-reader logout")
    if me.phone:
        cfg.save_phone(me.phone)
    if not config.chats:
        print("Claude cannot read anything yet. Next: telegram-reader chats")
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
    if config and config.expires_at and config.expired():
        await end_login()
        config = cfg.load_config()
    session = cfg.load_session()
    if config is None or config.expires_at is None or session is None:
        print("Not logged in. Run: telegram-reader login", file=sys.stderr)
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
    print("Chats marked with * are approved for Claude to read.\n")
    for n, c in enumerate(options, 1):
        print(f"{'*' if (c.peer, c.id) in approved else ' '} {n:>3}  {c.name}  ({c.kind})")
    print("\nType the numbers of ALL the chats Claude may read, e.g. 1 4-6.")
    print("This replaces the current choice. Type none to clear it, or press Enter to keep it.")
    while True:
        answer = input("> ").strip()
        if not answer:
            print("No change.")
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
    if config is None or config.expires_at is None:
        print("Not logged in.")
    elif config.expired():
        print("The login has expired. Run: telegram-reader login")
    else:
        print(f"Logged in until {_when(config.expires_at)}.")
    names = [c.name for c in config.chats] if config else []
    print("Approved chats: " + (", ".join(names) or "none"))
    return 0


async def logout() -> int:
    autoexpire.remove()
    if _drop_orphan_key():
        return 0
    print("Logged out at Telegram, and the key is deleted." if await end_login() else "Not logged in.")
    return 0


async def expire() -> int:
    config = cfg.load_config()
    # Looks at the date first, so the keychain is only opened when there is something to end.
    if config is None or config.expires_at is None:
        return 0
    if config.expired() and await end_login():
        print("The login expired and was ended.")
        notify.send("Telegram login ended", f"Claude can no longer read your chats. {LOG_IN_AGAIN}")
    elif config.reminder_due() and notify.send(
        "Telegram login ends soon", f"It ends {_when(config.expires_at)}. {LOG_IN_AGAIN}"
    ):
        config.reminded_for = config.expires_at
        cfg.save_config(config)
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(prog="telegram-reader", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("login", help="log in to Telegram for 7 days")
    pick = commands.add_parser("chats", help="choose which chats Claude may read")
    pick.add_argument("--limit", type=int, default=60, help="how many recent chats to list (default 60)")
    commands.add_parser("status", help="show when the login expires and which chats are approved")
    commands.add_parser("logout", help="end the login now")
    commands.add_parser("expire", help="end the login if it is more than 7 days old, and remind you the day before (runs hourly by itself)")
    commands.add_parser("serve", help="run the MCP server (Claude starts this itself)")
    args = parser.parse_args()

    if args.command == "serve":
        from .server import build_server

        build_server().run()
        return
    if args.command in ("login", "chats") and not (sys.stdin.isatty() and sys.stdout.isatty()):
        sys.exit(f"`telegram-reader {args.command}` has to be run by a person in a terminal.")

    run = {"login": login, "chats": lambda: chats(args.limit), "status": status, "logout": logout, "expire": expire}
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
