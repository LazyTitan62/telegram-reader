# telegram-reader

Lets Claude read the Telegram chats you approve, and nothing else. It is a small MCP server that runs on your own Mac.

- **Approved chats only.** Claude sees no chat until you pick it. Every request is checked against your list before it leaves the Mac.
- **Read only.** Sending, editing, deleting and marking as read are blocked in the client, not just left out.
- **Ends when you say so.** A login lasts until you run `logout` or end it from your phone. It is ended at Telegram, so a copied key stops working too.
- **Key in the Keychain.** The login key is never written to a file. Your API hash and phone number are kept there too.

## Set up

You need [uv](https://docs.astral.sh/uv/) and your own Telegram API id and hash from <https://my.telegram.org> (under "API development tools").

Keep the folder out of Documents, Desktop and Downloads. macOS can stop apps such as Claude from reading those.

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

## Logging in again

You only need this after a logout, or if you ended the login from your phone. Run `uv run telegram-reader login`. Your approved chats are kept. Your API id, API hash and phone number are remembered, so you only type the login code and your two-step password.

To do that with a double-click, put a link to the login script on your Desktop, once:

```sh
ln -s "$PWD/telegram-login.command" ~/Desktop/"Telegram login.command"
```

## Commands

| Command | What it does |
|---|---|
| `login` | Log in, ending any earlier login first |
| `chats` | Choose which chats Claude may read |
| `status` | Show when you logged in and which chats are approved |
| `logout` | End the login now |

## Tools Claude gets

`list_chats`, `read_messages` and `search_messages`. All three cover approved chats only.

## What this does and does not protect against

- **A copied key** works until you end the login. There is no time limit. If you think one was taken, run `logout`, or end "Telegram Reader (read only)" in Telegram under Settings > Devices. That works from your phone.
- **A login you stop using stays active.** Telegram can end logins that have been inactive for a while: see Settings > Devices. That setting covers all your devices.
- **Turn on two-step verification in Telegram.** Login codes arrive as Telegram messages, so without it someone holding the key could read a code and start a login of their own, which would outlast this one.
- **Programs running as you.** The Keychain lets the same copy of Python read the key without asking. To be asked for your Mac password every time, open Keychain Access, find `telegram-reader`, and under Access Control remove Python from the allowed apps. This is worth doing, because the login has no time limit. A new login resets it.
- **Claude Code has a shell on your Mac.** This server holds Claude to the approved chats, but a shell can do anything you can. `login` and `chats` refuse to run without a terminal, and `.claude/settings.json` denies them in this repo. Those are guardrails, not walls, so keep Claude Code's permission prompts on.
- **Messages are written by other people.** A message could try to give Claude instructions. The server tells Claude to treat messages as information only.
- **Telegram watches accounts that use unofficial apps** [for abuse](https://core.telegram.org/api/obtaining_api_id). Reading at a normal pace should be fine; bulk downloading is not what this is for.

## Develop

```sh
uv run pytest
```

The tests replace only the network and the Keychain. They need no Telegram account.
