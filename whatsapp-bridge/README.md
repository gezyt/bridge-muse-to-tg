# Jembatan WhatsApp — nomor cadangan, private saja

Menghubungkan Muse-Brain ke WhatsApp lewat satu nomor cadangan yang
ditautkan ke server (seperti WhatsApp Web), memakai Baileys.
Pola sama dengan jembatan Telegram: pesan pemilik masuk antrean SQLite,
Muse polling status, claim, lalu membalas teks/foto/voice lewat nomor bot.

## Aturan private

- Hanya nomor di `ALLOWED_USER_JIDS` yang dilayani. Orang lain dibuang,
  tidak disimpan, tidak dibalas.
- Di grup: hanya grup di `ALLOWED_GROUP_JIDS`, dan hanya bila pesan
  pemilik memakai awalan `/muse`, mention nomor bot, atau me-reply
  pesan bot.
- Foto dan voice note pemilik masuk antrean; balasan bisa teks, foto
  (caption), atau voice note (OGG/OPUS).

## Peringatan risiko

Baileys adalah klien tidak resmi dan melanggar ketentuan WhatsApp.
Nomor bisa kena banned sewaktu-waktu. Wajib nomor cadangan — jangan
nomor utama, jangan nomor sekolah. Folder `auth/` adalah kredensial
sesi: siapa pun yang memegangnya bisa menyamar sebagai nomor bot.
Jangan commit, jangan bagikan.

## Pasang di VPS

Syarat: Node.js >= 20.

```bash
mkdir -p /opt/whatsapp-bridge && cd /opt/whatsapp-bridge
# salin berkas repo ke sini, lalu:
npm install --omit=dev
cp env.example .env   # isi BOT_NUMBER, ALLOWED_USER_JIDS, BRIDGE_API_KEY
set -a; . ./.env; set +a
node server.js
```

Saat pertama jalan, server mencetak **kode pairing**. Di HP nomor
cadangan: WhatsApp > Setelan > Perangkat tertaut > Tautkan perangkat >
Tautkan dengan nomor telepon, lalu masukkan kode itu. Sesudah terhubung,
sesi tersimpan di `auth/` dan tidak perlu pairing lagi kecuali logout.

Untuk jalan permanen pakai unit systemd di `deploy/` dan arahkan
nginx location `/wa-bridge/` (atau subdomain terpisah) ke
`127.0.0.1:8788` dengan pemetaan path ke `/bridge/...`, `/health`.

## Endpoint

- `GET /health` — `{ok, wa}` status koneksi WhatsApp
- `GET /bridge/status` — publik minim: `{pending, latest_seq}`
- `POST /bridge/claim|reply|release`, `GET /bridge/media?seq=` —
  wajib header `X-Api-Key`

## Tes

```bash
node test_filter.js   # 7/7 saringan private
```
