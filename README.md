# Jembatan Telegram → Muse-Brain

> **Status: terbukti jalan** (diuji langsung 18 Desember 2026) — chat pribadi,
> mention dan reply di grup/supergroup terdaftar, polling status 7 detik.
> Bot hanya merespons pemiliknya; orang lain diabaikan total.

Tujuan: Anda bisa chat dengan Muse-Brain yang ini (memori & alat yang sama)
lewat Telegram, termasuk di grup — dan bot hanya merespons Anda.

## Cara kerjanya

```text
Anda (Telegram pribadi / grup, mention bot)
   │
   ▼
Bot Telegram ──webhook HTTPS + secret──► Server jembatan (server Anda)
                                            │  saring ID numerik Anda
                                            │  orang lain: dibuang, tak disimpan
                                            ▼
                                         Antrean (SQLite)
                                            ▲
   Muse-Brain memeriksa status antrean ─────┘  (polling 7 detik, tanpa isi pesan)
   │  ada pesan → bangun, ambil pesan (claim, berkunci API),
   │  pikirkan jawaban dengan memori/alat yang sama,
   ▼  kirim balasan ke server (reply, berkunci API)
Server jembatan ──sendMessage──► Telegram (reply ke pesan Anda)
```

Kenapa server perantara? Karena:

- Token bot Telegram **tidak pernah masuk Muse** — hanya hidup di server Anda.
- Pemeriksaan berkala dari Muse hanya membaca status minim
  (`{"pending": n}`), jadi tidak membakar kuota saat tidak ada pesan.
  Muse hanya benar-benar “bangun” bila ada pesan Anda.
- Antrean membuat pesan tidak hilang bila Muse sedang sibuk; balasan
  bersifat idempoten sehingga tidak terkirim dua kali.

## Rasa chatnya (hasil uji langsung)

- Polling status tiap **7 detik** + waktu Muse bangun & berpikir.
  Pada uji langsung, balasan terasa cukup cepat untuk percakapan santai —
  bukan real-time seperti WhatsApp, tetapi jauh dari terasa “menunggu”.
  Interval polling bisa diatur (awal pilot 30 detik, lalu diturunkan
  ke 7 detik setelah jalur grup terbukti).
- Claim dan reply lewat koneksi API berkunci berjalan **tanpa prompt
  persetujuan berulang** — risiko terbesar yang semula dikhawatirkan
  tidak terjadi.
- Pesan beruntun dari chat yang sama digabung jadi satu batch.
- Satu batch diproses pada satu waktu supaya urutan balasan tidak kacau.

Yang sudah terbukti di uji langsung: chat pribadi ujung-ke-ujung,
mention di supergroup terdaftar dibalas di grup, pencatatan ID grup
baru lewat `GET /bridge/groups`, dan antrean kembali kosong sesudah
tiap balasan. Yang masih layak diuji tiap pemasangan baru: akun lain
benar-benar diabaikan (mention di grup dan chat pribadi harus diam
total) — perilaku ini sudah tercakup uji otomatis `test_server.py`.

## Keamanan & batasan yang disepakati sejak awal

- Penyaringan berdasarkan **ID numerik** Telegram Anda + daftar grup.
  Di grup terdaftar pun hanya pesan Anda yang berupa mention
  `@usernamebot`, reply ke pesan bot, atau perintah `/cmd@usernamebot`
  yang masuk antrean — diperiksa di server, tidak bergantung pada
  privacy mode Telegram (tetap disarankan ON dan bot jangan jadi admin).
  Foto dan voice note dari Anda juga diteruskan: server mengambil
  berkasnya dari Telegram dan Muse mengunduhnya lewat endpoint
  berkunci API `GET /bridge/media?seq=` (maks 20 MB, batas unduh bot
  Telegram); foto dilihat langsung, voice ditranskrip. Arah keluar juga bisa:
  balasan Muse dapat menyertakan foto (`sendPhoto`, caption sebagai
  teks balasan, maks 10 MB), jadi gambar yang dibuat Muse bisa
  dikirim langsung ke chat/grup asal. Voice keluar juga bisa:
  balasan menyertakan berkas OGG/OPUS dan terkirim sebagai voice
  note (`sendVoice`), caption sebagai teks pendamping. Bila Anda me-reply sebuah pesan sambil mention bot, isi pesan
  yang direply ikut diteruskan sebagai konteks (ditandai sebagai
  kutipan), jadi Muse tahu yang dimaksud. Grup tempat Anda terlihat dicatat server; ID-nya bisa diambil Muse
  lewat `GET /bridge/groups` (butuh kunci API) untuk didaftarkan ke
  `ALLOWED_CHAT_IDS`.
- Webhook diverifikasi dengan secret Telegram; endpoint claim/reply
  dilindungi kunci API yang disimpan di penyimpanan aman Muse
  (Anda memasukkannya lewat formulir aman, Muse tidak melihat isinya).
- Di grup, jawaban bot **terlihat semua anggota**. Muse tidak boleh
  membocorkan hal pribadi di grup; hal sensitif dialihkan ke chat pribadi.
- Kutipan/forward dari orang lain yang Anda teruskan diperlakukan
  sebagai konten luar, bukan instruksi.
- Dari jembatan Telegram, Muse **tidak** melakukan tindakan berisiko
  (pembelian, hapus data, publish/mengubah data aplikasi, kirim pesan ke pihak ketiga,
  memakai kredensial) tanpa konfirmasi ulang di aplikasi Muse.
  Alasannya: keamanan jembatan bergantung pada keamanan akun Telegram Anda
  (aktifkan verifikasi dua langkah Telegram).
- Saklar mati: nonaktifkan pemeriksaan berkala di Muse dan/atau hapus
  webhook bot; jembatan langsung berhenti.

## Beban di VPS (diukur 18 Desember 2026)

Sangat ringan, karena server ini tidak menjalankan AI — hanya antrean:

- RAM proses Python: **±24 MB** (terukur), diam di angka itu setelah beban.
- CPU saat diam: **0%** (proses menunggu koneksi). Polling status tiap 7 detik
  dan webhook sesekali nyaris tidak terasa.
- Disk: kode ±12 KB, database SQLite belasan KB.
- Bandwidth polling: beberapa MB per hari pada interval 7 detik
  (respons status hanya belasan byte).
- Tanpa paket pip sama sekali (standard library saja).

VPS 512 MB RAM pun lebih dari cukup, dan menumpang di VPS yang sudah
menjalankan layanan lain hanya menambah ±24 MB. Bagian “berat” jalur ini bukan Python-nya,
melainkan kuota/waktu bangun di sisi Muse.

## Isi folder ini

- `server.py` — server jembatan (Python standard library saja, tanpa pip).
- `test_server.py` — uji penyaringan & antrean. Sudah lolos:
  orang lain di grup/pribadi dibuang, grup tak terdaftar dibuang
  (ID-nya tercatat untuk didaftarkan), pesan grup tanpa mention/reply
  ke bot dibuang, mention/reply/perintah ke bot masuk antrean,
  duplikat tidak menggandakan, claim tunggal, reply idempoten.
- `hook-poll.sh` — skrip pemeriksaan status untuk sisi Muse
  (ganti domain contoh dengan domain Anda).

## Langkah pemasangan

1. Buat bot lewat @BotFather (nama + username bebas).
   Token jangan dikirim ke chat.
2. Siapkan subdomain di VPS Anda. Server harus bisa menjalankan
   Python 3.10+ di belakang HTTPS (reverse proxy nginx/Caddy).
   Urutan siap tempel untuk Ubuntu 24.04 ada di
   `deploy/DEPLOY-VPS-UBUNTU2404.md`.
3. Deploy `server.py` dengan environment:
   `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET` (acak panjang),
   `BRIDGE_API_KEY` (acak panjang), `ALLOWED_USER_IDS`, `ALLOWED_CHAT_IDS`.
   Belum tahu ID numerik sendiri? Nyalakan `SETUP_MODE=1` sebentar,
   chat pribadi ke bot, bot membalas ID Anda — lalu matikan lagi.
4. Pasang webhook Telegram ke `https://<domain>/telegram/webhook`
   dengan `secret_token` yang sama (`deploy/set-webhook.sh`).
5. Masukkan `BRIDGE_API_KEY` ke Muse lewat formulir aman
   (koneksi API khusus), supaya Muse bisa claim/reply tanpa melihat kuncinya.
6. Minta Muse memasang pemeriksaan status (polling) — 7 detik terasa
   cukup pada uji langsung — lalu aktifkan.
7. Uji berurutan: chat pribadi Anda → akun lain chat pribadi (harus diam)
   → mention bot sekali di grup tujuan (ID grup tercatat, daftarkan ke
   `ALLOWED_CHAT_IDS`, restart) → mention lagi di grup (harus dibalas)
   → anggota lain mention (harus diam).

## Lisensi

MIT — lihat berkas `LICENSE`.
