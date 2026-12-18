#!/usr/bin/env bash
# Pasang webhook Telegram. Rahasia dibaca dari bridge.env dan tidak dicetak.
# Pakai: bash set-webhook.sh bridge.example.com
set -euo pipefail

DOMAIN="${1:?isi domain, mis. bridge.example.com}"
ENV_FILE="${ENV_FILE:-/opt/telegram-bridge/bridge.env}"

set -a
# shellcheck disable=SC1090
source "$ENV_FILE"
set +a

curl -s -X POST "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/setWebhook" \
  -H 'Content-Type: application/json' \
  -d "{\"url\":\"https://${DOMAIN}/telegram/webhook\",\"secret_token\":\"${TELEGRAM_WEBHOOK_SECRET}\",\"allowed_updates\":[\"message\",\"edited_message\"]}"
echo
