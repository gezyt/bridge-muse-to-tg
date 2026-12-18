# Deploy jembatan Telegram — urutan siap tempel untuk VPS Ubuntu 24.04

Urutan siap tempel untuk VPS Ubuntu 24.04 (Python 3.12, nginx).
Ganti `bridge.example.com` di semua langkah dengan subdomain Anda sendiri.

Prinsip keamanan yang tidak berubah:

- Token bot, `TELEGRAM_WEBHOOK_SECRET`, dan `BRIDGE_API_KEY` hanya hidup
  di VPS. **Jangan pernah menempel isi `bridge.env` ke chat.**
- Keluaran perintah lain di bawah aman ditempel ke chat bila ada yang macet.

## 0. Dua hal paralel yang paling lama menunggu — mulai duluan

1. **DNS**: buat record A `bridge.example.com` → IP VPS Ubuntu 24.04 ini
   (IP VPS tempat jembatan ini akan berjalan).
2. **BotFather**: di Telegram buka @BotFather → `/newbot`, beri nama
   misalnya “Muse-Brain” dan username berakhiran `bot`. Simpan tokennya
   di tempat aman; token baru dipakai di langkah 4, langsung di VPS.
   Sekalian aktifkan verifikasi dua langkah Telegram bila belum.

## 1. Cek terakhir VPS (aman ditempel ke chat)

```bash
certbot --version
ls /etc/letsencrypt/live/ 2>/dev/null
sudo ss -tlnp | grep -E ':80 |:443 |:8787 '
dig +short bridge.example.com
```

Yang diharapkan: port 80/443 dipegang nginx, port 8787 kosong, dan
`dig` menjawab IP VPS ini. Bila `certbot` belum ada, pasang dulu:

```bash
sudo apt update && sudo apt install -y certbot python3-certbot-nginx
```

## 2. Clone repo dan jalankan tes

```bash
git clone https://github.com/gezyt/bridge-muse-to-tg.git ~/bridge-muse-to-tg
cd ~/bridge-muse-to-tg && python3 test_server.py
```

Tes penyaringan harus lulus semua sebelum lanjut. Untuk update
berikutnya cukup `git pull` dari folder yang sama.

## 3. Pasang kode dan service

```bash
cd ~/bridge-muse-to-tg
id tgbridge >/dev/null 2>&1 || sudo useradd --system --home /opt/telegram-bridge --shell /usr/sbin/nologin tgbridge
sudo install -d -o tgbridge -g tgbridge -m 750 /opt/telegram-bridge
sudo install -o tgbridge -g tgbridge -m 640 server.py deploy/set-webhook.sh /opt/telegram-bridge/
sudo install -m 644 deploy/telegram-bridge.service /etc/systemd/system/
```

Service sudah dibatasi `MemoryMax=128M` dan `CPUQuota=20%`, jadi jembatan
tidak bisa mengganggu layanan lain di VPS.

## 4. Isi rahasia langsung di VPS (token tidak tampil di layar)

Blok ini meminta token bot sekali (ketikan tidak terlihat), lalu membuat
dua kunci acak sendiri. `SETUP_MODE=1` sementara supaya bot bisa memberi
tahu ID numerik Telegram Anda di langkah 7.

```bash
read -rsp "Token bot dari BotFather: " TG_TOKEN; echo
sudo tee /opt/telegram-bridge/bridge.env >/dev/null <<EOF
TELEGRAM_BOT_TOKEN=$TG_TOKEN
TELEGRAM_WEBHOOK_SECRET=$(openssl rand -hex 32)
BRIDGE_API_KEY=$(openssl rand -hex 32)
ALLOWED_USER_IDS=
ALLOWED_CHAT_IDS=
SETUP_MODE=1
PORT=8787
DB_PATH=/opt/telegram-bridge/bridge.db
EOF
unset TG_TOKEN
sudo chown tgbridge:tgbridge /opt/telegram-bridge/bridge.env
sudo chmod 600 /opt/telegram-bridge/bridge.env
```

Nanti `BRIDGE_API_KEY` yang sama perlu Anda masukkan ke Muse lewat
formulir aman (bukan chat) supaya Muse-Brain bisa mengambil antrean;
kuncinya dibaca dari berkas ini saat itu juga, tidak perlu dicatat sekarang.

## 5. Nyalakan service dan uji lokal

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now telegram-bridge
systemctl status telegram-bridge --no-pager
curl -s http://127.0.0.1:8787/health; echo
curl -s http://127.0.0.1:8787/bridge/status; echo
```

Diharapkan `{"ok": true}` dan status `pending: 0`. Bila service gagal,
`sudo journalctl -u telegram-bridge -n 30 --no-pager` aman ditempel ke chat.

## 6. Nginx + HTTPS (urutan ini menghindari ayam-telur sertifikat)

Contoh `deploy/nginx.conf.example` di repo langsung menunjuk berkas
sertifikat, jadi jangan dipakai sebelum sertifikat ada. Mulai dari
server block port 80, biarkan certbot menambahkan HTTPS-nya:

```bash
sudo tee /etc/nginx/sites-available/bridge.example.com >/dev/null <<'EOF'
server {
    listen 80;
    server_name bridge.example.com;

    location / {
        proxy_pass http://127.0.0.1:8787;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}
EOF
sudo ln -sf /etc/nginx/sites-available/bridge.example.com /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d bridge.example.com
curl -s https://bridge.example.com/health; echo
curl -s https://bridge.example.com/bridge/status; echo
```

Syaratnya DNS langkah 0 sudah mengarah ke VPS ini. Bila certbot gagal
karena DNS belum menyebar, tunggu lalu ulangi perintah certbot saja.

## 7. Pasang webhook, ambil ID numerik, lalu kunci penyaringannya

```bash
sudo -u tgbridge bash /opt/telegram-bridge/set-webhook.sh bridge.example.com
```

Harus menjawab `{"ok":true,...}` dari Telegram. Lalu chat pribadi ke bot
dari akun Telegram Anda — bot membalas ID numerik Anda. Masukkan ID
itu dan matikan mode setup (ganti `123456789` dengan ID dari bot):

```bash
sudo sed -i 's/^ALLOWED_USER_IDS=.*/ALLOWED_USER_IDS=123456789/; s/^SETUP_MODE=.*/SETUP_MODE=0/' /opt/telegram-bridge/bridge.env
sudo systemctl restart telegram-bridge
curl -s https://bridge.example.com/bridge/status; echo
```

## 8. Uji penyaringan sebelum Muse-Brain disambungkan

1. Anda chat pribadi ke bot → `pending` naik menjadi 1.
2. Akun Telegram lain chat pribadi ke bot → `pending` tidak berubah
   (dibuang total, bot diam).
3. Kabari Muse-Brain hasil kedua uji itu. Berikutnya sisi Muse:
   Anda memasukkan `BRIDGE_API_KEY` lewat formulir aman, Muse
   memasang pemeriksaan status ±30 detik, lalu uji balasan end-to-end
   (target pilot: 10 pesan, orang lain diabaikan, latensi median < ±2 menit).
4. Grup menyusul setelah chat pribadi terbukti: masukkan bot ke grup,
   lalu Anda mention bot sekali di grup itu. Server mencatat ID grup
   tersebut (pesannya sendiri belum diantrekan); Muse mengambil daftarnya
   lewat `GET /bridge/groups`, Anda mengisi ID-nya ke
   `ALLOWED_CHAT_IDS` lalu restart service. Privacy mode tetap ON dan bot
   jangan dijadikan admin; server juga memeriksa mention/reply/perintah
   ke bot secara eksplisit, jadi pesan grup Anda tanpa mention tidak
   masuk antrean.

## Saklar mati

```bash
sudo systemctl stop telegram-bridge
```

Jembatan berhenti seketika; layanan lain di VPS tidak terpengaruh.
