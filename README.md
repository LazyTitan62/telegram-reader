# telegram-reader

Lets Claude read the Telegram chats you approve, and nothing else. It is a small MCP server that runs on your own Mac.

- **Approved chats only.** Claude sees no chat until you pick it. Every request is checked against your list before it leaves the Mac.
- **Read only.** Sending, editing, deleting and marking as read are blocked in the client, not just left out.
- **7-day logins.** Each login ends 7 days after you made it, however much it is used. It is ended at Telegram too, so a copied key stops working.
- **Key in the Keychain.** The login key is never written to a file. Your API hash and phone number are kept there too.

## Set up

You need [uv](https://docs.astral.sh/uv/) and your own Telegram API id and hash from <https://my.telegram.org> (under "API development tools").

Keep the folder out of Documents, Desktop and Downloads. macOS can block background jobs from reading those, and the hourly expiry check is one.

```sh
uv sync
uv run telegram-reader login    # phone number, code, two-step password
uv run telegram-reader chats    # choose what Claude may read
claude mcp add telegram --scope user -- "$PWD/.venv/bin/telegram-reader" serve
```

For the Claude desktop app, add this to `claude_desktop_config.json` with the full path to this folder:

```json
{ "mcpServers": { "telegram": { "command": "/full/path/telegram-reader/.venv/bin/telegram-reader", "args": ["serve"] } } }
```

## Every 7 days

A Mac notification reminds you the day before the login ends, and another tells you when it has ended.

Run `uv run telegram-reader login` again. It replaces the key in the Keychain for you, and your approved chats are kept. Your API id, API hash and phone number are remembered, so you only type the login code and your two-step password.

To do that with a double-click, put a link to the login script on your Desktop, once:

```sh
ln -s "$PWD/telegram-login.command" ~/Desktop/"Telegram login.command"
```

## Commands

| Command | What it does |
|---|---|
| `login` | Log in for 7 days, ending any earlier login first |
| `chats` | Choose which chats Claude may read |
| `status` | Show when the login ends and which chats are approved |
| `logout` | End the login now |
| `expire` | End the login if it is over 7 days old, and remind you the day before. An hourly job runs this for you |

## Tools Claude gets

`list_chats`, `read_messages` and `search_messages`. All three cover approved chats only.

## What this does and does not protect against

- **A copied key** works until the login ends, for 7 days at most. If you think one was taken, run `logout`, or end "Telegram Reader (read only)" in Telegram under Settings > Devices. That works from your phone.
- **If the Mac is off or offline on day 7,** the login ends when it is next on and online. To end it sooner, use your phone.
- **Turn on two-step verification in Telegram.** Login codes arrive as Telegram messages, so without it someone holding the key could read a code and start a login of their own, which would outlast this one.
- **Programs running as you.** The Keychain lets the same copy of Python read the key without asking. To be asked for your Mac password every time, open Keychain Access, find `telegram-reader`, and under Access Control remove Python from the allowed apps. A new login resets this.
- **Claude Code has a shell on your Mac.** This server holds Claude to the approved chats, but a shell can do anything you can. `login` and `chats` refuse to run without a terminal, and `.claude/settings.json` denies them in this repo. Those are guardrails, not walls, so keep Claude Code's permission prompts on.
- **Messages are written by other people.** A message could try to give Claude instructions. The server tells Claude to treat messages as information only.
- **Telegram watches accounts that use unofficial apps** [for abuse](https://core.telegram.org/api/obtaining_api_id). Reading at a normal pace should be fine; bulk downloading is not what this is for.

## Develop

```sh
uv run pytest
```

The tests replace only the network, the Keychain, the hourly job and notifications. They need no Telegram account.
