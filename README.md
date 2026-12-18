# Jembatan Telegram → Muse-Brain (Jalur 2, Eksperimental)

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
   Muse-Brain memeriksa status antrean ─────┘  (polling ±30 detik, tanpa isi pesan)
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

## Perkiraan rasa chatnya (belum terbukti, ini target pilot)

- Polling status tiap ±30 detik + waktu Muse bangun & berpikir:
  balasan diperkirakan tiba **±30 detik sampai 2 menit** untuk pertanyaan
  ringan. Bukan real-time seperti WhatsApp.
- Pesan beruntun dari chat yang sama digabung jadi satu batch.
- Satu batch diproses pada satu waktu supaya urutan balasan tidak kacau.

## Yang belum terbukti dan harus diuji di pilot

1. Apakah pengambilan pesan (claim) dan pengiriman balasan (reply) lewat
   koneksi API berkunci memicu prompt persetujuan setiap kali? Kalau iya,
   chat akan tersendat — ini risiko terbesar jalur 2.
2. Keandalan & latensi nyata mekanisme bangun-berkala di Muse.
3. Perilaku bila Anda mengirim pesan lanjutan selagi Muse masih berpikir.

Pilot dinyatakan berhasil bila: 10 pesan uji (pribadi + grup) terbalas
tanpa prompt persetujuan berulang, orang lain benar-benar diabaikan,
dan latensi median di bawah ±2 menit.

## Keamanan & batasan yang disepakati sejak awal

- Penyaringan berdasarkan **ID numerik** Telegram Anda + daftar grup.
  Di grup terdaftar pun hanya pesan Anda yang berupa mention
  `@usernamebot`, reply ke pesan bot, atau perintah `/cmd@usernamebot`
  yang masuk antrean — diperiksa di server, tidak bergantung pada
  privacy mode Telegram (tetap disarankan ON dan bot jangan jadi admin).
  Grup tempat Anda terlihat dicatat server; ID-nya bisa diambil Muse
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
- CPU saat diam: **0%** (proses menunggu koneksi). Polling status 2×/menit
  dan webhook sesekali nyaris tidak terasa.
- Disk: kode ±12 KB, database SQLite belasan KB.
- Bandwidth polling: sekitar 1–2 MB per hari.
- Tanpa paket pip sama sekali (standard library saja).

VPS 512 MB RAM pun lebih dari cukup, dan menumpang di VPS yang sudah menjalankan layanan lain dan
sudah ada hanya menambah ±24 MB. Bagian “berat” jalur ini bukan Python-nya,
melainkan kuota/waktu bangun di sisi Muse.

## Isi folder ini

- `server.py` — server jembatan (Python standard library saja, tanpa pip).
- `test_server.py` — uji penyaringan & antrean. Sudah lolos:
  orang lain di grup/pribadi dibuang, grup tak terdaftar dibuang
  (ID-nya tercatat untuk didaftarkan), pesan grup tanpa mention/reply
  ke bot dibuang, mention/reply/perintah ke bot masuk antrean,
  duplikat tidak menggandakan, claim tunggal, reply idempoten.
- `hook-poll.sh` — draf skrip pemeriksaan status untuk sisi Muse
  (domain diganti setelah server Anda siap).

## Langkah pilot

1. Anda buat bot lewat @BotFather (nama + username bebas).
   Token jangan dikirim ke chat.
2. Tentukan server: subdomain di server example.com yang sekarang,
   atau VPS kecil. Server harus bisa menjalankan Python 3.10+ di belakang
   HTTPS (reverse proxy), atau kodenya saya port ke PHP bila hosting
   bersama hanya mendukung PHP.
3. Deploy `server.py` dengan environment:
   `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET` (acak panjang),
   `BRIDGE_API_KEY` (acak panjang), `ALLOWED_USER_IDS`, `ALLOWED_CHAT_IDS`.
   Belum tahu ID numerik sendiri? Nyalakan `SETUP_MODE=1` sebentar,
   chat pribadi ke bot, bot membalas ID Anda — lalu matikan lagi.
4. Pasang webhook Telegram ke `https://<domain>/telegram/webhook`
   dengan `secret_token` yang sama.
5. Anda masukkan `BRIDGE_API_KEY` ke Muse lewat formulir aman
   (koneksi API khusus), supaya Muse bisa claim/reply tanpa melihat kuncinya.
6. Muse pasang pemeriksaan status ±30 detik, uji kering, lalu aktifkan.
7. Uji berurutan: chat pribadi Anda → akun lain chat pribadi (harus diam)
   → Anda mention di grup → anggota lain mention (harus diam)
   → ukur latensi & prompt persetujuan.
8. Putuskan: lanjut dipakai, perbaiki, atau matikan dan pindah jalur 1.
