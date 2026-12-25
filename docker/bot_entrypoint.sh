#!/bin/bash
# Compose restarts the bot always, also after a reboot of the server, so with nothing to do it waits, not exits.
idle() { exec sh -c 'trap "exit 0" TERM; sleep infinity & wait'; }

if [ -z "$TELEGRAM_BOT_TOKEN" ]; then
    echo "[bot] TELEGRAM_BOT_TOKEN is not set — bot service is disabled."
    echo "[bot] The rest of the stack (web, API, nginx) continues to work normally."
    echo "[bot] To enable the bot: add TELEGRAM_BOT_TOKEN to your .env file."
    idle
fi
echo "[bot] updates mode: ${TELEGRAM_UPDATES_MODE:-polling}"
# In the polling mode it works until stopped. It ends by itself with 0 when the updates are not its job:
# the webhook is set (the backend takes them), the bot is switched off or runs as a demo.
python manage.py run_bot &
bot=$!
trap 'stopped=1; kill -TERM "$bot"' TERM INT
wait "$bot"
code=$?
if [ -n "$stopped" ]; then
    wait "$bot"
    exit 0
fi
[ "$code" -eq 0 ] || exit "$code"
idle
