# telegram-reader

Read-only MCP server for the user's Telegram. See README.md for what it does and the limits it promises.

Rules that must keep holding. Each has tests; do not loosen a test to make a change pass.

- No request that changes the account. `client.py` lists the allowed request types per command. Do not add one that writes, and do not add a send tool.
- Only approved chats. The check is in `GuardedClient._call` as well as in `Reader.find`.
- Logins have no time limit. `logout` and logging in again end the old login at Telegram before its key is deleted.
- The login key goes in the Keychain only. Never print it, log it or write it to a file.
- `setup`, `login`, `chats` and `connect` are for the user to run in their own terminal. Do not run them, answer their prompts, or edit `~/.config/telegram-reader`.

Test with `uv run pytest`.
