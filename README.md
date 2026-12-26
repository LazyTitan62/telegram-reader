# telegram-reader

Lets Claude read the Telegram chats you approve, and nothing else. It is a small MCP server that runs on your own Mac. It uses the Telegram API and is unofficial: Telegram did not make it and does not endorse it.

**In short:** through this tool, Claude can read only the chats you pick, and cannot send or change anything. But the login behind it has full access to your account and no time limit, and the messages Claude reads are sent to Anthropic. Read the next section before you log in.

## How safe is it?

### What is protected

- **Approved chats only.** Claude sees no chat until you pick it. Every request for messages is checked against your list before it leaves the Mac.
- **Read only.** Sending, editing, deleting and marking as read are blocked in the program, not just left out. A message that talks Claude into trying still gets nowhere through this tool.
- **Key in the Keychain.** The login key is never written to a file. Your API hash and phone number are kept in the Keychain too. Login codes and your two-step password are not saved.
- **Ends when you say so.** Run `logout`, or end "Telegram Reader (read only)" in Telegram under Settings > Devices, which works from your phone. The login is ended at Telegram, so a copied key stops working too.

### What is not protected

- **What Claude reads leaves your Mac.** Messages Claude reads are sent to Anthropic as part of your conversation and stay in its history. Logging out does not remove them.
- **The program is read only, but the login is not.** Telegram gives it the same access as your other devices. Someone who copied the key could read all your chats and send messages as you, until you end the login.
- **The login has no time limit.** It stays active until you end it, even if you stop using this. Telegram can end logins that have been inactive for a while: see Settings > Devices. That setting covers all your devices.
- **Other programs on your Mac can get the key.** The Keychain lets anything run by the same copy of Python read it without asking. To be asked for your Mac password every time, open Keychain Access, find `telegram-reader`, and under Access Control remove Python from the allowed apps. A new login resets this.
- **Claude Code has a shell on your Mac.** This server holds Claude to the approved chats, but a shell can do anything you can, including editing that list. `login` and `chats` refuse to run without a terminal, and `.claude/settings.json` denies them in this repo. Those are guardrails, not walls, so keep Claude Code's permission prompts on.
- **Messages can try to trick Claude.** Other people write them, and one could hold instructions for Claude. The server tells Claude to treat messages as information only, but that is a request, not a block. The risk is higher when Claude also has tools that can act, such as email or a shell.
- **Chat names are in a plain file.** `~/.config/telegram-reader/config.json` holds the names and ids of your approved chats. Only your Mac user can open it, and it holds no messages.

### Before you log in

- **Turn on two-step verification in Telegram.** Login codes arrive as Telegram messages, so without it someone holding the key could read a code and start a login of their own, which would outlast this one.
- **Think about the other people.** Approving a chat shares their messages with Claude as well as yours. Leave out chats that are confidential.
- **Read Telegram's terms on AI.** Its [content terms](https://telegram.org/tos/content-licensing) prohibit using data from Telegram to develop or deploy AI unless everyone concerned has agreed. They do not say whether an assistant reading your own chats counts, so that is for you to judge. Telegram can cut off API access for [breaking its terms](https://core.telegram.org/api/terms).
- **Read at a normal pace.** Telegram watches accounts that use unofficial apps [for abuse](https://core.telegram.org/api/obtaining_api_id). Bulk downloading is not what this is for.

## Set up

You need [uv](https://docs.astral.sh/uv/) and your own Telegram API id and hash from <https://my.telegram.org> (under "API development tools").

Keep the folder out of Documents, Desktop and Downloads. macOS can stop apps such as Claude from reading those.

```sh
git clone https://github.com/LazyTitan62/telegram-reader.git
cd telegram-reader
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

## Remove it

Log out first, because ending the login needs the key.

```sh
uv run telegram-reader logout
claude mcp remove telegram --scope user
rm -r ~/.config/telegram-reader
```

`logout` deletes the login key only. To remove your API hash and phone number as well, open Keychain Access and delete the entries named `telegram-reader`. If you added the server to `claude_desktop_config.json`, take it out there too.

## Develop

```sh
uv run pytest
```

The tests replace only the network and the Keychain. They need no Telegram account.

## License

[MIT](LICENSE)
