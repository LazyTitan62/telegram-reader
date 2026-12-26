# telegram-reader

Ask Claude about your Telegram chats. You choose which ones it can read, and it can't send or change anything. It runs on your own Mac.

This is unofficial. It uses the Telegram API, but Telegram did not make it and does not endorse it.

**Know this before you start:**

- What Claude reads is sent to Anthropic, like anything else you show Claude.
- The login has full access to your Telegram account and lasts until you end it. If someone copied its key, they could use your account.
- Telegram's terms restrict using its data with AI.

[How safe is it?](#how-safe-is-it) explains each of these.

## Get started

You need a Mac, a Telegram account, and [uv](https://docs.astral.sh/uv/getting-started/installation/), which installs the tool. With Homebrew, that is `brew install uv`.

**1. Install.** Open Terminal and run:

```sh
uv tool install git+https://github.com/LazyTitan62/telegram-reader
```

**2. Set up.** This one command asks you for everything else:

```sh
telegram-reader setup
```

You can stop at any point with Control-C and run it again later.

## What setup asks you

### Step 1: Log in to Telegram

| It asks for | What to type |
|---|---|
| `api_id` and `api_hash` | Your own keys from Telegram, see below. The hash stays hidden as you paste it. |
| Phone number | The one you use for Telegram, starting with + and the country code. |
| Login code | The code Telegram sends as a message in your Telegram app. |
| Two-step password | Only if you have one. It stays hidden as you type, and is not saved. |

To get your `api_id` and `api_hash`, which are free:

1. Open <https://my.telegram.org> and log in with your phone number. The code comes as a message in your Telegram app.
2. Open **API development tools** and fill in the form. A title such as "My Reader" is fine. Telegram does not allow its own name in the title.
3. Copy the `api_id` and `api_hash` it shows.

Treat the hash like a password, and don't share it.

### Step 2: Choose the chats

You get a numbered list of your recent chats. Type the numbers Claude may read:

```
    1  Ana  (person)
    2  Team Chat  (group)
    3  Saved Messages  (person)
    4  City News  (channel)

Type the numbers of the chats Claude may read, such as 1 4-6. Press Enter to choose none for now.
> 1-2
Claude can now read: Ana, Team Chat
```

### Step 3: Connect Claude

Setup looks for Claude Code and the Claude desktop app on your Mac and asks before adding itself to each one:

```
Add it to Claude Code? [Y/n] y
Added to Claude Code.
Add it to the Claude desktop app? [Y/n] y
Added to the Claude desktop app. Quit the app fully and open it again.

All set. Open a new Claude session and ask: What's new in my Telegram chat with Ana?
```

## Use it

Ask in your own words. Claude may ask your permission the first time it reads Telegram.

- "What's new in my Telegram chat with Ana?"
- "Summarize Team Chat since Monday. What do people need from me?"
- "Find where we talked about the budget."

Claude reads the text of messages. For photos, voice messages and files it sees only what kind they are and any file name.

## Change things later

| To do this | Run |
|---|---|
| Change which chats Claude can read | `telegram-reader chats` |
| See your login and approved chats | `telegram-reader status` |
| End the login | `telegram-reader logout` |
| Log in again, keeping your chats | `telegram-reader login` |
| Add it to a Claude app you installed later | `telegram-reader connect` |
| Get the latest version | `uv tool upgrade telegram-reader` |

You can also end the login from your phone: in Telegram, open Settings > Devices and end "Telegram Reader (read only)".

## If something goes wrong

- **`command not found: telegram-reader`.** Run `uv tool update-shell`, then open a new Terminal window.
- **No login code arrives.** Look in the Telegram app, in the chat named "Telegram". It normally does not come by SMS.
- **It says the API id and hash were not accepted.** Run setup again and copy both again from my.telegram.org.
- **Claude doesn't see Telegram.** Open a new Claude session, or quit the desktop app fully and reopen it. Then try `telegram-reader connect`.
- **A chat isn't in the list.** Only your 60 most recent chats are shown. For more, run `telegram-reader chats --limit 200`.
- **Your Mac asks to let Python use the Keychain.** That is this tool reading its login key. It can happen after an update.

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
- **Claude Code has a shell on your Mac.** This server holds Claude to the approved chats, but a shell can do anything you can, including editing that list. The commands that log in, choose chats or connect Claude refuse to run without a terminal, and `.claude/settings.json` denies them to Claude Code in this repo. Those are guardrails, not walls, so keep Claude Code's permission prompts on.
- **Messages can try to trick Claude.** Other people write them, and one could hold instructions for Claude. The server tells Claude to treat messages as information only, but that is a request, not a block. The risk is higher when Claude also has tools that can act, such as email or a shell.
- **Chat names are in a plain file.** `~/.config/telegram-reader/config.json` holds the names and ids of your approved chats. Only your Mac user can open it, and it holds no messages.

### To stay safer

- **Turn on two-step verification in Telegram.** Login codes arrive as Telegram messages, so without it someone holding the key could read a code and start a login of their own, which would outlast this one.
- **Think about the other people.** Approving a chat shares their messages with Claude as well as yours. Leave out chats that are confidential.
- **Read Telegram's terms on AI.** Its [content terms](https://telegram.org/tos/content-licensing) prohibit using data from Telegram to develop or deploy AI unless everyone concerned has agreed. They do not say whether an assistant reading your own chats counts, so that is for you to judge. Telegram can cut off API access for [breaking its terms](https://core.telegram.org/api/terms).
- **Read at a normal pace.** Telegram watches accounts that use unofficial apps [for abuse](https://core.telegram.org/api/obtaining_api_id). Bulk downloading is not what this is for.

## Remove it

Log out first, because ending the login needs the key.

```sh
telegram-reader logout
uv tool uninstall telegram-reader
claude mcp remove telegram --scope user
rm -r ~/.config/telegram-reader
```

Then open Keychain Access and delete the entries named `telegram-reader`, which hold your API hash and phone number. If you added it to the Claude desktop app, open Settings > Developer > Edit Config there and take out the `telegram` entry.

## Develop

```sh
git clone https://github.com/LazyTitan62/telegram-reader.git
cd telegram-reader
uv sync
uv run pytest
```

The tests replace only the network, the Keychain and the Claude apps. They need no Telegram account.

To run it from this folder, put `uv run` in front of the commands above. Keep the folder out of Documents, Desktop and Downloads, because macOS can stop apps such as Claude from reading those. `telegram-login.command` starts a new login from this folder with a double-click.

Claude gets three tools: `list_chats`, `read_messages` and `search_messages`. To add the server to another MCP app, `telegram-reader connect` shows the settings if you answer no to both questions.

## License

[MIT](LICENSE)
