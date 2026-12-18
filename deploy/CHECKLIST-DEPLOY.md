# Checklist Deploy Jembatan Telegram di VPS Anda

## 0. Cek dulu — kemungkinan Python sudah terpasang

Di VPS (SSH), jalankan:

```bash
python3 --version
cat /etc/os-release | head -2
free -h | head -2
nginx -v 2>&1 || caddy version 2>&1 || apache2 -v 2>&1
```

- Python **3.10+** → langsung lanjut, tidak perlu install apa-apa.
  (Tidak perlu pip, tidak perlu venv — kode hanya standard library.)
- Python belum ada di Ubuntu/Debian:

  ```bash
  sudo apt update && sudo apt install -y python3
  ```

- Python belum ada di AlmaLinux/Rocky/RHEL:

  ```bash
  sudo dnf install -y python3.11
  ```

Kirim hasil cek di atas ke Muse-Brain (aman, hanya versi) supaya langkah
berikutnya disesuaikan dengan OS & web server yang ada.

## 1. DNS + HTTPS

- Buat record A: `bridge.example.com` → IP VPS.
- Pastikan sertifikat HTTPS untuk subdomain itu terbit
  (Let's Encrypt lewat panel/certbot/Caddy yang sudah dipakai layanan lain).
  Webhook Telegram wajib HTTPS yang valid.

## 2. Pasang kode

```bash
sudo useradd --system --home /opt/telegram-bridge --shell /usr/sbin/nologin tgbridge
sudo mkdir -p /opt/telegram-bridge
sudo cp server.py /opt/telegram-bridge/
sudo chown -R tgbridge:tgbridge /opt/telegram-bridge
```

## 3. Isi rahasia (hanya di server, jangan kirim ke chat)

Buat `/opt/telegram-bridge/bridge.env` dari `env.example`, isi:

- `TELEGRAM_BOT_TOKEN` dari @BotFather
- `TELEGRAM_WEBHOOK_SECRET` — buat acak: `openssl rand -hex 32`
- `BRIDGE_API_KEY` — buat acak lain: `openssl rand -hex 32`
- `ALLOWED_USER_IDS` — ID numerik Telegram Anda
  (belum tahu? nyalakan `SETUP_MODE=1` sementara, chat pribadi ke bot,
  bot membalas ID-nya, lalu matikan lagi dan isi ID tersebut)
- `ALLOWED_CHAT_IDS` — ID grup, diisi belakangan setelah bot masuk grup

```bash
sudo chown tgbridge:tgbridge /opt/telegram-bridge/bridge.env
sudo chmod 600 /opt/telegram-bridge/bridge.env
```

## 4. Jalankan sebagai service

```bash
sudo cp telegram-bridge.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now telegram-bridge
systemctl status telegram-bridge
curl -s http://127.0.0.1:8787/health
```

Harus menjawab `{"ok": true}`.

## 5. Reverse proxy

- Nginx: pakai `nginx.conf.example` (sesuaikan path sertifikat).
- Caddy: pakai `Caddyfile.example`.

Lalu uji dari luar:

```bash
curl -s https://bridge.example.com/health
curl -s https://bridge.example.com/bridge/status
```

## 6. Pasang webhook Telegram

Jalankan di server (membaca rahasia dari bridge.env, tidak tampil di layar):

```bash
sudo -u tgbridge bash set-webhook.sh bridge.example.com
```

Harus menjawab `{"ok":true,...}` dari Telegram.

## 7. Uji dari Telegram

1. Chat pribadi ke bot: pesan harus masuk antrean
   (`/bridge/status` menunjukkan `pending: 1`).
2. Akun lain chat pribadi ke bot: status tetap `pending: 0` — diabaikan.
3. Kabari Muse-Brain; sisi Muse memasang pemeriksaan status dan
   koneksi berkunci, lalu uji balasan end-to-end.

## Saklar mati

```bash
sudo systemctl stop telegram-bridge
```

Jembatan berhenti; layanan lain tidak terpengaruh sama sekali.
