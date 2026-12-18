#!/usr/bin/env bash
# Draf skrip polling sisi Muse: hanya membaca status antrean (tanpa isi pesan,
# tanpa rahasia). Domain diganti setelah server jembatan Anda siap.
set -euo pipefail
source "$HATCH_HOOK_RUNTIME"

STATUS_URL="https://bridge.example.com/bridge/status"
STATE_FILE="$HATCH_HOOK_STATE_DIR/telegram-bridge-state.json"

resp="$(curl --fail --silent --show-error --max-time 10 "$STATUS_URL" || echo '')"
if [ -z "$resp" ]; then
  log "status-fetch-failed" '{}'
  silent "status antrean tidak terjangkau" '{}'
  exit 0
fi

pending="$(printf '%s' "$resp" | jq -r '.pending // 0')"
latest="$(printf '%s' "$resp" | jq -r '.latest_seq // 0')"
now="$(date +%s)"

last_seq=0
last_wake=0
if [ -f "$STATE_FILE" ]; then
  last_seq="$(jq -r '.last_seq // 0' "$STATE_FILE")"
  last_wake="$(jq -r '.last_wake // 0' "$STATE_FILE")"
fi

if [ "$pending" -eq 0 ]; then
  silent "antrean kosong" "{\"pending\":0}"
  exit 0
fi

# Bangun bila ada pesan baru, atau antrean masih menunggu >3 menit
# (pekerja sebelumnya mungkin gagal/sibuk).
if [ "$latest" -gt "$last_seq" ] || [ $((now - last_wake)) -gt 180 ]; then
  if [ "${HATCH_HOOK_DRY_RUN:-0}" != "1" ]; then
    printf '{"last_seq":%s,"last_wake":%s}\n' "$latest" "$now" > "$STATE_FILE"
  fi
  wake "pesan Telegram Anda menunggu" "{\"pending\":$pending,\"latest_seq\":$latest}"
  exit 0
fi

silent "sudah dibangunkan, menunggu pekerja" "{\"pending\":$pending}"
