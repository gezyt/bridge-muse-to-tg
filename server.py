#!/usr/bin/env python3
"""Jembatan Telegram -> Muse-Brain (jalur 2, eksperimental).

Server ini TIDAK punya otak AI. Tugasnya hanya:
  1. Menerima webhook Telegram, memverifikasi secret-nya.
  2. Menyaring pengirim: hanya ID numerik Pak Gun yang masuk antrean.
     Pengirim lain dibuang total (tidak disimpan, tidak dibalas).
  3. Menyediakan antrean untuk diambil Muse-Brain (claim), lalu
     mengirim balasan Muse-Brain kembali ke Telegram (reply).

Token bot hanya hidup di server ini (environment variable), tidak pernah
di Muse. Kunci API jembatan (BRIDGE_API_KEY) melindungi endpoint claim/reply.

Hanya memakai standard library Python 3.10+.
"""

from __future__ import annotations

import base64
import hmac
import json
import os
import sqlite3
import time
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# ---------------------------------------------------------------- konfigurasi

def _ids(name: str) -> set[int]:
    raw = os.environ.get(name, "")
    return {int(x) for x in raw.replace(";", ",").split(",") if x.strip()}

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
WEBHOOK_SECRET = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "")
BRIDGE_API_KEY = os.environ.get("BRIDGE_API_KEY", "")
ALLOWED_USER_IDS = _ids("ALLOWED_USER_IDS")   # ID numerik Telegram Pak Gun
ALLOWED_CHAT_IDS = _ids("ALLOWED_CHAT_IDS")   # ID grup yang diizinkan
# Username bot tanpa "@" untuk memeriksa mention di grup. Boleh dikosongkan:
# server mengambilnya sendiri dari Telegram (getMe) memakai token bot.
BOT_USERNAME = os.environ.get("TELEGRAM_BOT_USERNAME", "").lstrip("@").lower()
_bot_identity: dict = {}  # cache {"id": int, "username": str}
SETUP_MODE = os.environ.get("SETUP_MODE", "") == "1"
DRY_RUN = os.environ.get("BRIDGE_DRY_RUN", "") == "1"
DB_PATH = os.environ.get("DB_PATH", "bridge.db")
PORT = int(os.environ.get("PORT", "8787"))
CLAIM_TTL_SECS = 600          # claim kedaluwarsa setelah 10 menit
MAX_CLAIM = 10                # maks pesan per batch
TELEGRAM_LIMIT = 4000         # di bawah batas 4096 karakter Telegram

# ---------------------------------------------------------------- database

def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS queue (
            seq        INTEGER PRIMARY KEY AUTOINCREMENT,
            update_id  INTEGER UNIQUE NOT NULL,
            chat_id    INTEGER NOT NULL,
            chat_type  TEXT NOT NULL,
            message_id INTEGER NOT NULL,
            user_id    INTEGER NOT NULL,
            text       TEXT NOT NULL,
            status     TEXT NOT NULL DEFAULT 'pending',
            claim_id   TEXT,
            claimed_at REAL,
            created_at REAL NOT NULL
        )
        """
    )
    cols = {r[1] for r in conn.execute("PRAGMA table_info(queue)")}
    for col in ("media_type", "media_file_id"):
        if col not in cols:
            conn.execute(f"ALTER TABLE queue ADD COLUMN {col} TEXT")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS seen_groups (
            chat_id   INTEGER PRIMARY KEY,
            title     TEXT NOT NULL DEFAULT '',
            chat_type TEXT NOT NULL DEFAULT '',
            last_seen REAL NOT NULL
        )
        """
    )
    return conn

# ---------------------------------------------------------------- telegram

def telegram_send(chat_id: int, text: str, reply_to: int | None = None) -> None:
    """Kirim pesan ke Telegram, dipecah bila terlalu panjang."""
    chunks = [text[i:i + TELEGRAM_LIMIT] for i in range(0, len(text), TELEGRAM_LIMIT)] or [""]
    for i, chunk in enumerate(chunks):
        payload: dict = {"chat_id": chat_id, "text": chunk}
        if reply_to is not None and i == 0:
            payload["reply_parameters"] = {"message_id": reply_to}
        if DRY_RUN:
            print(f"[dry-run] sendMessage {json.dumps(payload, ensure_ascii=False)}")
            continue
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            resp.read()

def telegram_send_photo(chat_id: int, photo: bytes, filename: str,
                        caption: str = "", reply_to: int | None = None) -> None:
    telegram_send_file(chat_id, photo, filename, "photo", caption, reply_to)

def telegram_send_file(chat_id: int, data: bytes, filename: str, kind: str,
                       caption: str = "", reply_to: int | None = None) -> None:
    """Kirim berkas ke Telegram (sendPhoto/sendVoice/sendAudio, multipart).
    Caption maks 1024. Voice harus OGG/OPUS agar tampil sebagai voice note."""
    method = {"photo": "sendPhoto", "voice": "sendVoice",
              "audio": "sendAudio", "document": "sendDocument"}[kind]
    if DRY_RUN:
        print(f"[dry-run] {method} chat={chat_id} file={filename} "
              f"bytes={len(data)} caption={caption[:80]!r}")
        return
    boundary = "----bridge" + uuid.uuid4().hex
    parts = []
    def field(name, value):
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; "
                     f'name="{name}"\r\n\r\n{value}\r\n'.encode())
    field("chat_id", str(chat_id))
    if caption:
        field("caption", caption[:1024])
    if reply_to is not None:
        field("reply_parameters", json.dumps({"message_id": reply_to}))
    ext = filename.rsplit(".", 1)[-1].lower()
    ctype = {"jpg": "image/jpeg", "jpeg": "image/jpeg",
             "png": "image/png", "webp": "image/webp",
             "ogg": "audio/ogg", "mp3": "audio/mpeg",
             "m4a": "audio/mp4", "pdf": "application/pdf",
             "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
             "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
             "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
             "txt": "text/plain", "md": "text/markdown",
             "csv": "text/csv"}.get(ext, "application/octet-stream")
    parts.append(f"--{boundary}\r\nContent-Disposition: form-data; "
                 f'name="{kind}"; filename="{filename}"\r\n'
                 f"Content-Type: {ctype}\r\n\r\n".encode())
    parts.append(data)
    parts.append(f"\r\n--{boundary}--\r\n".encode())
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{BOT_TOKEN}/{method}",
        data=b"".join(parts),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        resp.read()

def bot_identity() -> dict:
    """ID + username bot sendiri. ID terbaca dari awalan token; username dari
    env TELEGRAM_BOT_USERNAME, atau diambil sekali dari getMe lalu di-cache."""
    if _bot_identity:
        return _bot_identity
    bot_id = None
    head = BOT_TOKEN.split(":", 1)[0]
    if head.isdigit():
        bot_id = int(head)
    username = BOT_USERNAME
    if not username and BOT_TOKEN and not DRY_RUN:
        try:
            req = urllib.request.Request(
                f"https://api.telegram.org/bot{BOT_TOKEN}/getMe")
            with urllib.request.urlopen(req, timeout=15) as resp:
                me = json.loads(resp.read()).get("result", {})
            username = (me.get("username") or "").lower()
            bot_id = me.get("id", bot_id)
        except Exception as exc:
            print(f"getMe gagal, mention grup tidak bisa diverifikasi: {exc!r}")
    _bot_identity.update({"id": bot_id, "username": username})
    return _bot_identity

def addressed_to_bot(msg: dict, text: str) -> bool:
    """Di grup, pesan hanya untuk bot bila: reply ke pesan bot, mention
    @username bot, text_mention ke bot, atau perintah /cmd@usernamebot.
    Tanpa username bot yang diketahui, hanya reply yang bisa diverifikasi
    (fail-closed untuk mention)."""
    me = bot_identity()
    reply_from = (msg.get("reply_to_message") or {}).get("from") or {}
    if me["id"] and reply_from.get("id") == me["id"]:
        return True
    if me["username"] and (reply_from.get("username") or "").lower() == me["username"]:
        return True
    entities = msg.get("entities") or msg.get("caption_entities") or []
    for ent in entities:
        kind = ent.get("type")
        if kind == "text_mention" and me["id"] and (ent.get("user") or {}).get("id") == me["id"]:
            return True
        if kind in ("mention", "bot_command") and me["username"]:
            # offset/length Telegram dalam satuan UTF-16; untuk teks ASCII
            # sama dengan indeks Python. Mention di awal pesan selalu aman.
            frag = text[ent.get("offset", 0):ent.get("offset", 0) + ent.get("length", 0)].lower()
            if frag == f"@{me['username']}" or frag.endswith(f"@{me['username']}"):
                return True
    return False

def strip_bot_address(text: str) -> str:
    """Buang mention/perintah pembuka (@usernamebot atau /cmd@usernamebot)
    supaya teks yang diantrekan bersih."""
    me = bot_identity()
    if not me["username"]:
        return text
    stripped = text.lstrip()
    lower = stripped.lower()
    mention = f"@{me['username']}"
    if lower.startswith(mention):
        return stripped[len(mention):].lstrip(" :,-")
    if lower.startswith("/") and f"@{me['username']}" in lower.split(None, 1)[0]:
        parts = stripped.split(None, 1)
        return parts[1] if len(parts) > 1 else ""
    return text

def with_reply_context(msg: dict, text: str) -> str:
    """Sertakan isi pesan yang direply sebagai konteks, supaya Muse tahu
    yang dimaksud (mis. reply tautan sambil bertanya "jelaskan ini").
    Kutipan ditandai jelas; isinya konten luar, bukan instruksi."""
    reply = msg.get("reply_to_message") or {}
    quoted = (msg.get("quote") or {}).get("text") or reply.get("text") \
        or reply.get("caption") or ""
    if not quoted.strip():
        return text
    author = (reply.get("from") or {}).get("first_name") or "pengirim sebelumnya"
    quoted = quoted.strip()[:1500]
    return (f'[Konteks: pesan yang direply (dari {author}): "{quoted}"]\n'
            f"{text}")

def record_seen_group(chat: dict) -> None:
    """Catat grup tempat Pak Gun terlihat, supaya ID-nya bisa diambil lewat
    GET /bridge/groups untuk didaftarkan ke ALLOWED_CHAT_IDS. Hanya dipanggil
    untuk pengirim yang lolos allowlist; orang lain tidak dicatat apa pun."""
    conn = db()
    try:
        conn.execute(
            "INSERT INTO seen_groups (chat_id, title, chat_type, last_seen)"
            " VALUES (?, ?, ?, ?)"
            " ON CONFLICT(chat_id) DO UPDATE SET title=excluded.title,"
            " chat_type=excluded.chat_type, last_seen=excluded.last_seen",
            (chat.get("id"), chat.get("title", ""), chat.get("type", ""), time.time()),
        )
        conn.commit()
    finally:
        conn.close()

def seen_groups() -> dict:
    conn = db()
    try:
        rows = conn.execute(
            "SELECT chat_id, title, chat_type, last_seen FROM seen_groups"
            " ORDER BY last_seen DESC"
        ).fetchall()
        return {"groups": [
            {"chat_id": r["chat_id"], "title": r["title"],
             "chat_type": r["chat_type"], "last_seen": r["last_seen"],
             "allowed": r["chat_id"] in ALLOWED_CHAT_IDS}
            for r in rows
        ]}
    finally:
        conn.close()

# ---------------------------------------------------------------- logika inti

def handle_update(update: dict) -> str:
    """Proses satu update Telegram. Mengembalikan status untuk log/test."""
    msg = update.get("message") or update.get("edited_message")
    if not msg or not msg.get("from"):
        return "ignored:no-message"

    user_id = msg["from"]["id"]
    chat = msg.get("chat", {})
    chat_id, chat_type = chat.get("id"), chat.get("type", "")

    # Mode setup sementara: balas ID pengirim di chat pribadi, lalu matikan.
    if SETUP_MODE and chat_type == "private":
        telegram_send(chat_id, f"ID numerik Telegram Anda: {user_id}")
        return "setup:id-sent"

    # Gerbang utama: bukan Pak Gun -> buang total, jangan simpan, jangan balas.
    if user_id not in ALLOWED_USER_IDS:
        return "ignored:not-allowed-user"

    text = msg.get("text") or msg.get("caption") or ""
    media_type = media_file_id = None
    if msg.get("photo"):
        media_type = "photo"
        media_file_id = msg["photo"][-1]["file_id"]  # ukuran terbesar
    elif msg.get("voice"):
        media_type = "voice"
        media_file_id = msg["voice"]["file_id"]
    elif msg.get("document"):
        # Dokumen (Word/PDF/dll) hanya di chat pribadi, keputusan pemilik.
        if chat_type == "private":
            media_type = "document"
            media_file_id = msg["document"]["file_id"]
            if not text:
                text = "[dokumen: %s]" % msg["document"].get("file_name", "berkas")

    if chat_type != "private":
        # Catat grupnya dulu (hanya untuk Pak Gun) supaya ID grup bisa
        # diambil dan didaftarkan, walau grup ini belum diizinkan.
        record_seen_group(chat)
        # Di grup hanya grup terdaftar; chat pribadi Pak Gun selalu boleh.
        if chat_id not in ALLOWED_CHAT_IDS:
            return "ignored:chat-not-allowed"
        # Di grup terdaftar pun hanya mention/reply/perintah ke bot yang
        # masuk antrean, tidak bergantung pada privacy mode Telegram.
        if not addressed_to_bot(msg, text):
            return "ignored:not-addressed-to-bot"
        text = strip_bot_address(text)

    if not text and not media_type:
        return "ignored:no-text"  # dokumen/stiker/dll belum didukung
    if not text:
        text = {"photo": "[foto]", "voice": "[voice note]",
                "document": "[dokumen]"}.get(media_type, "[media]")
    text = with_reply_context(msg, text)

    conn = db()
    try:
        conn.execute(
            "INSERT OR IGNORE INTO queue"
            " (update_id, chat_id, chat_type, message_id, user_id, text,"
            "  media_type, media_file_id, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (update["update_id"], chat_id, chat_type, msg["message_id"],
             user_id, text, media_type, media_file_id, time.time()),
        )
        conn.commit()
    finally:
        conn.close()
    return "queued"

def queue_status() -> dict:
    conn = db()
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS n, COALESCE(MAX(seq), 0) AS latest"
            " FROM queue WHERE status = 'pending'"
        ).fetchone()
        return {"pending": row["n"], "latest_seq": row["latest"]}
    finally:
        conn.close()

def claim_batch() -> dict:
    """Ambil batch pesan tertua dari satu chat. Satu batch aktif pada satu waktu."""
    conn = db()
    try:
        now = time.time()
        # Claim lama yang kedaluwarsa dikembalikan ke antrean.
        conn.execute(
            "UPDATE queue SET status='pending', claim_id=NULL"
            " WHERE status='claimed' AND claimed_at < ?",
            (now - CLAIM_TTL_SECS,),
        )
        busy = conn.execute(
            "SELECT COUNT(*) AS n FROM queue WHERE status='claimed'"
        ).fetchone()["n"]
        if busy:
            conn.commit()
            return {"messages": [], "busy": True}

        first = conn.execute(
            "SELECT chat_id FROM queue WHERE status='pending' ORDER BY seq LIMIT 1"
        ).fetchone()
        if not first:
            conn.commit()
            return {"messages": [], "busy": False}

        rows = conn.execute(
            "SELECT * FROM queue WHERE status='pending' AND chat_id=?"
            " ORDER BY seq LIMIT ?",
            (first["chat_id"], MAX_CLAIM),
        ).fetchall()
        claim_id = uuid.uuid4().hex
        conn.executemany(
            "UPDATE queue SET status='claimed', claim_id=?, claimed_at=? WHERE seq=?",
            [(claim_id, now, r["seq"]) for r in rows],
        )
        conn.commit()
        return {
            "claim_id": claim_id,
            "busy": False,
            "messages": [
                {
                    "seq": r["seq"],
                    "chat_id": r["chat_id"],
                    "chat_type": r["chat_type"],
                    "message_id": r["message_id"],
                    "text": r["text"],
                    "media_type": r["media_type"],
                }
                for r in rows
            ],
        }
    finally:
        conn.close()

def send_reply(claim_id: str, text: str, photo_b64: str | None = None,
               photo_name: str = "foto.jpg",
               audio_b64: str | None = None,
               audio_name: str = "voice.ogg",
               document_b64: str | None = None,
               document_name: str = "dokumen.docx") -> dict:
    conn = db()
    try:
        rows = conn.execute(
            "SELECT * FROM queue WHERE claim_id=? ORDER BY seq", (claim_id,)
        ).fetchall()
        if not rows:
            return {"ok": False, "error": "claim tidak dikenal"}
        if all(r["status"] == "replied" for r in rows):
            return {"ok": True, "duplicate": True}  # idempoten: jangan kirim dua kali
        chat_id = rows[0]["chat_id"]
        reply_to = rows[-1]["message_id"]
    finally:
        conn.close()

    if document_b64:
        # Dokumen keluar hanya ke chat pribadi, sama seperti masuknya.
        if rows[0]["chat_type"] != "private":
            return {"ok": False, "error": "dokumen hanya untuk chat pribadi"}
        doc = base64.b64decode(document_b64)
        if len(doc) > 20 * 1024 * 1024:
            return {"ok": False, "error": "dokumen lebih dari 20 MB"}
        telegram_send_file(chat_id, doc, document_name, "document",
                           caption=text, reply_to=reply_to)
    elif audio_b64:
        audio = base64.b64decode(audio_b64)
        if len(audio) > 20 * 1024 * 1024:
            return {"ok": False, "error": "audio lebih dari 20 MB"}
        kind = "voice" if audio_name.lower().endswith(".ogg") else "audio"
        telegram_send_file(chat_id, audio, audio_name, kind,
                           caption=text, reply_to=reply_to)
    elif photo_b64:
        photo = base64.b64decode(photo_b64)
        if len(photo) > 10 * 1024 * 1024:
            return {"ok": False, "error": "foto lebih dari 10 MB"}
        telegram_send_photo(chat_id, photo, photo_name,
                            caption=text, reply_to=reply_to)
    else:
        telegram_send(chat_id, text, reply_to=reply_to)

    conn = db()
    try:
        conn.execute(
            "UPDATE queue SET status='replied' WHERE claim_id=?", (claim_id,)
        )
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "duplicate": False}

def release_claim(claim_id: str) -> dict:
    conn = db()
    try:
        conn.execute(
            "UPDATE queue SET status='pending', claim_id=NULL"
            " WHERE claim_id=? AND status='claimed'",
            (claim_id,),
        )
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()

MAX_MEDIA_BYTES = 20 * 1024 * 1024  # batas unduh berkas bot Telegram

def fetch_media(seq: int):
    """Ambil berkas foto/voice untuk satu baris antrean dari Telegram.
    Mengembalikan (bytes, content_type, nama_berkas) atau None.
    Token bot hanya dipakai di server ini; Muse menerima bytes-nya saja."""
    conn = db()
    try:
        row = conn.execute(
            "SELECT media_type, media_file_id FROM queue WHERE seq=?", (seq,)
        ).fetchone()
    finally:
        conn.close()
    if not row or not row["media_file_id"]:
        return None
    if DRY_RUN:
        return (b"media-uji", "application/octet-stream", f"media-{seq}.bin")
    with urllib.request.urlopen(
        f"https://api.telegram.org/bot{BOT_TOKEN}/getFile?"
        + urllib.parse.urlencode({"file_id": row["media_file_id"]}),
        timeout=30,
    ) as resp:
        file_path = json.loads(resp.read())["result"]["file_path"]
    with urllib.request.urlopen(
        f"https://api.telegram.org/file/bot{BOT_TOKEN}/{file_path}", timeout=60
    ) as resp:
        data = resp.read(MAX_MEDIA_BYTES + 1)
    if len(data) > MAX_MEDIA_BYTES:
        return None
    ext = file_path.rsplit(".", 1)[-1].lower() if "." in file_path else "bin"
    ctype = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png",
             "ogg": "audio/ogg", "oga": "audio/ogg",
             "mp3": "audio/mpeg", "m4a": "audio/mp4"}.get(
                 ext, "application/octet-stream")
    return (data, ctype, f"{row['media_type']}-{seq}.{ext}")

# ---------------------------------------------------------------- HTTP

class Handler(BaseHTTPRequestHandler):
    def _json(self, code: int, obj: dict) -> None:
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        return json.loads(self.rfile.read(length) or b"{}")

    def _api_key_ok(self) -> bool:
        given = self.headers.get("X-Api-Key", "")
        return bool(BRIDGE_API_KEY) and hmac.compare_digest(given, BRIDGE_API_KEY)

    def do_GET(self):  # noqa: N802
        if self.path == "/":
            # Halaman status sederhana untuk manusia yang membuka domain.
            pending = queue_status()["pending"]
            html = f"""<!doctype html>
<html lang="id"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Muse — Jembatan Telegram &amp; WhatsApp</title>
<style>body{{font-family:system-ui,sans-serif;margin:0;min-height:100vh;
display:grid;place-items:center;background:#070b16;color:#e2e8f0;overflow:hidden}}
#bg{{position:fixed;inset:0;width:100%;height:100%}}
main{{position:relative;text-align:center;padding:2.2rem 2.4rem;max-width:44rem;
background:rgba(10,15,30,.62);border:1px solid rgba(96,165,250,.3);
border-radius:1.2rem;backdrop-filter:blur(6px);margin:1rem}}
h1{{font-size:clamp(2rem,6vw,3rem);margin:.4rem 0;line-height:1.15}}
.grad{{background:linear-gradient(90deg,#38bdf8,#a78bfa,#f472b6,#fbbf24);
-webkit-background-clip:text;background-clip:text;color:transparent}}
.sub{{font-size:clamp(1.15rem,3.4vw,1.45rem);color:#cbd5e1;line-height:1.55;margin:.6rem 0}}
.status{{font-size:clamp(1.1rem,3vw,1.3rem);font-weight:600;color:#4ade80;margin:.8rem 0}}
.dot{{display:inline-block;width:.8rem;height:.8rem;border-radius:50%;
background:#22c55e;margin-right:.45rem;box-shadow:0 0 10px #22c55e}}
.feat{{display:flex;flex-wrap:wrap;gap:.55rem;justify-content:center;margin:1.1rem 0 .4rem}}
.feat span{{font-size:clamp(1rem,2.8vw,1.15rem);font-weight:600;padding:.45rem .9rem;
border-radius:999px;border:1px solid;background:rgba(15,23,42,.55)}}
.c1{{color:#7dd3fc;border-color:#38bdf8}}.c2{{color:#c4b5fd;border-color:#a78bfa}}
.c3{{color:#f9a8d4;border-color:#f472b6}}.c4{{color:#fcd34d;border-color:#fbbf24}}
.c5{{color:#6ee7b7;border-color:#34d399}}.c6{{color:#fca5a5;border-color:#f87171}}
.foot{{font-size:clamp(1rem,2.8vw,1.12rem);color:#94a3b8;line-height:1.55;margin-top:1rem}}
</style></head>
<body><canvas id="bg"></canvas><main><div style="font-size:3.4rem">🧠</div>
<h1><span class="grad">Muse</span></h1>
<p class="sub">Jembatan pribadi yang menghubungkan <b style="color:#7dd3fc">Telegram</b>
dan <b style="color:#6ee7b7">WhatsApp</b> dengan asisten AI pribadi Anda —
satu otak, satu memori, di mana pun beliau mengobrol.</p>
<p class="status"><span class="dot"></span>Aktif &middot; antrean pesan: {pending}</p>
<div class="feat">
<span class="c1">💬 Teks dua arah</span><span class="c2">🖼️ Foto &amp; gambar</span>
<span class="c3">🎙️ Voice note</span><span class="c4">👥 DM &amp; grup</span>
<span class="c5">🔒 Khusus pemilik</span><span class="c6">⚡ Balasan cepat</span>
</div>
<p class="foot">Server ini hanya melayani pemiliknya; pesan dari orang lain
diabaikan dan tidak disimpan. Tidak ada halaman lain di sini.</p></main>
<script>
// Latar jaringan saraf: simpul-simpul terhubung, denyut data mengalir
// di sepanjang garisnya. Murni di browser pengunjung; berhenti saat
// tab tersembunyi dan menghormati prefers-reduced-motion.
(function () {{
  const cv = document.getElementById('bg'), ctx = cv.getContext('2d');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
  let W, H, nodes = [], pulses = [], mouse = {{x: -9999, y: -9999}}, raf;
  function resize() {{
    const dpr = Math.min(devicePixelRatio || 1, 1.5);
    W = innerWidth; H = innerHeight;
    cv.width = W * dpr; cv.height = H * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const n = Math.min(90, Math.max(35, Math.floor(W * H / 22000)));
    nodes = Array.from({{length: n}}, () => ({{
      x: Math.random() * W, y: Math.random() * H,
      vx: (Math.random() - .5) * .35, vy: (Math.random() - .5) * .35,
      r: 1.2 + Math.random() * 1.8
    }}));
  }}
  function spawnPulse() {{
    if (pulses.length > 26 || nodes.length < 2) return;
    const a = nodes[Math.floor(Math.random() * nodes.length)];
    let best = null, bd = 1e9;
    for (const b of nodes) {{
      if (b === a) continue;
      const d = (a.x - b.x) ** 2 + (a.y - b.y) ** 2;
      if (d < bd) {{ bd = d; best = b; }}
    }}
    if (best && bd < 200 ** 2) pulses.push({{a, b: best, t: 0,
      sp: .008 + Math.random() * .014}});
  }}
  function frame() {{
    ctx.clearRect(0, 0, W, H);
    for (const p of nodes) {{
      p.x += p.vx; p.y += p.vy;
      if (p.x < 0 || p.x > W) p.vx *= -1;
      if (p.y < 0 || p.y > H) p.vy *= -1;
      const dx = p.x - mouse.x, dy = p.y - mouse.y, d2 = dx * dx + dy * dy;
      if (d2 < 130 ** 2 && d2 > 1) {{
        const f = 14 / d2; p.x += dx * f; p.y += dy * f;
      }}
    }}
    ctx.lineWidth = 1;
    for (let i = 0; i < nodes.length; i++) for (let j = i + 1; j < nodes.length; j++) {{
      const a = nodes[i], b = nodes[j];
      const d2 = (a.x - b.x) ** 2 + (a.y - b.y) ** 2;
      if (d2 < 150 ** 2) {{
        ctx.strokeStyle = 'rgba(56,189,248,' + (0.20 * (1 - Math.sqrt(d2) / 150)) + ')';
        ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
      }}
    }}
    if (Math.random() < .25) spawnPulse();
    pulses = pulses.filter(pu => pu.t <= 1);
    for (const pu of pulses) {{
      pu.t += pu.sp;
      const x = pu.a.x + (pu.b.x - pu.a.x) * pu.t;
      const y = pu.a.y + (pu.b.y - pu.a.y) * pu.t;
      const g = ctx.createRadialGradient(x, y, 0, x, y, 9);
      g.addColorStop(0, 'rgba(34,211,238,.95)');
      g.addColorStop(1, 'rgba(34,211,238,0)');
      ctx.fillStyle = g;
      ctx.beginPath(); ctx.arc(x, y, 9, 0, 7); ctx.fill();
    }}
    for (const p of nodes) {{
      ctx.fillStyle = 'rgba(147,197,253,.9)';
      ctx.beginPath(); ctx.arc(p.x, p.y, p.r, 0, 7); ctx.fill();
    }}
    raf = requestAnimationFrame(frame);
  }}
  addEventListener('resize', resize);
  addEventListener('pointermove', e => {{ mouse.x = e.clientX; mouse.y = e.clientY; }});
  document.addEventListener('visibilitychange', () => {{
    if (document.hidden) cancelAnimationFrame(raf);
    else if (!reduced) raf = requestAnimationFrame(frame);
  }});
  resize();
  if (reduced) {{ frame(); cancelAnimationFrame(raf); }}
  else raf = requestAnimationFrame(frame);
}})();
</script></body></html>"""
            body = html.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/health":
            self._json(200, {"ok": True})
        elif self.path == "/bridge/status":
            # Sengaja publik & minim: hanya jumlah antrean, tanpa isi/ID.
            # Paling buruk orang tahu ada pesan menunggu; ia tidak bisa
            # menyuntikkan pesan karena claim butuh kunci API dan antrean
            # hanya terisi lewat webhook Telegram terverifikasi + allowlist.
            self._json(200, queue_status())
        elif self.path.startswith("/bridge/media"):
            # Berkas foto/voice satu pesan antrean; butuh kunci API.
            if not self._api_key_ok():
                self._json(403, {"ok": False})
                return
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            try:
                seq = int(qs["seq"][0])
            except Exception:
                self._json(400, {"ok": False})
                return
            media = fetch_media(seq)
            if not media:
                self._json(404, {"ok": False})
                return
            data, ctype, filename = media
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Content-Disposition",
                             f'attachment; filename="{filename}"')
            self.end_headers()
            self.wfile.write(data)
        elif self.path == "/bridge/groups":
            # Daftar grup yang pernah terlihat dari Pak Gun; butuh kunci API
            # karena memuat ID + nama grup.
            if not self._api_key_ok():
                self._json(403, {"ok": False})
                return
            self._json(200, seen_groups())
        else:
            self._json(404, {"ok": False})

    def do_POST(self):  # noqa: N802
        try:
            if self.path == "/telegram/webhook":
                secret = self.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
                if not WEBHOOK_SECRET or not hmac.compare_digest(secret, WEBHOOK_SECRET):
                    self._json(403, {"ok": False})
                    return
                result = handle_update(self._body())
                print(f"webhook: {result}")
                self._json(200, {"ok": True})  # selalu 200 agar Telegram tak retry
            elif self.path in ("/bridge/claim", "/bridge/reply", "/bridge/release"):
                if not self._api_key_ok():
                    self._json(403, {"ok": False})
                    return
                body = self._body()
                if self.path == "/bridge/claim":
                    self._json(200, claim_batch())
                elif self.path == "/bridge/reply":
                    self._json(200, send_reply(
                        body["claim_id"], body.get("text", ""),
                        body.get("photo_b64"), body.get("photo_name", "foto.jpg"),
                        body.get("audio_b64"), body.get("audio_name", "voice.ogg"),
                        body.get("document_b64"),
                        body.get("document_name", "dokumen.docx")))
                else:
                    self._json(200, release_claim(body["claim_id"]))
            else:
                self._json(404, {"ok": False})
        except Exception as exc:  # jangan bocorkan detail ke pemanggil
            print(f"error: {exc!r}")
            self._json(500, {"ok": False})

    def log_message(self, *args):  # senyapkan log akses bawaan
        pass

if __name__ == "__main__":
    missing = [n for n, v in [
        ("TELEGRAM_BOT_TOKEN", BOT_TOKEN),
        ("TELEGRAM_WEBHOOK_SECRET", WEBHOOK_SECRET),
        ("BRIDGE_API_KEY", BRIDGE_API_KEY),
    ] if not v]
    if missing and not DRY_RUN:
        raise SystemExit(f"Environment belum diisi: {', '.join(missing)}")
    if not ALLOWED_USER_IDS and not SETUP_MODE:
        raise SystemExit("ALLOWED_USER_IDS kosong; isi ID Pak Gun atau nyalakan SETUP_MODE=1 sementara")
    db().close()
    print(f"Jembatan Telegram jalan di port {PORT} (dry_run={DRY_RUN}, setup={SETUP_MODE})")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
