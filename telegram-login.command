#!/bin/zsh
# Double-click to log in to Telegram, ending any earlier login. Opens in Terminal.
# Works through a link on the Desktop: ${0:A:h} is the folder this file really lives in.
cd "${0:A:h}" || exit 1
.venv/bin/telegram-reader login
