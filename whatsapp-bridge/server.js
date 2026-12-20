// Jembatan WhatsApp (nomor cadangan, private saja) -> antrean -> Muse.
// Pola sama dengan jembatan Telegram: hanya nomor pemilik yang dilayani,
// di grup hanya grup terdaftar + pemicu, orang lain dibuang tak disimpan.
// PERINGATAN: Baileys adalah klien tidak resmi; nomor bisa kena banned.
// Pakai nomor cadangan, jangan nomor utama/sekolah.
const http = require('http');
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const { DatabaseSync } = require('node:sqlite');
const { normalizeAllowed, evaluate, jidNumber, unwrap } = require('./filter');

const PORT = Number(process.env.PORT || 8788);
const API_KEY = process.env.BRIDGE_API_KEY || '';
const AUTH_DIR = process.env.AUTH_DIR || path.join(__dirname, 'auth');
const MEDIA_DIR = process.env.MEDIA_DIR || path.join(__dirname, 'media');
const BOT_NUMBER = (process.env.BOT_NUMBER || '').replace(/\D/g, '');
const cfg = {
  allowedUsers: normalizeAllowed(process.env.ALLOWED_USER_JIDS),
  allowedGroups: normalizeAllowed(process.env.ALLOWED_GROUP_JIDS),
  botJid: BOT_NUMBER ? BOT_NUMBER + '@s.whatsapp.net' : '',
  botNumber: BOT_NUMBER,
};
fs.mkdirSync(MEDIA_DIR, { recursive: true });

const db = new DatabaseSync(process.env.DB_PATH || path.join(__dirname, 'bridge.db'));
db.exec(`CREATE TABLE IF NOT EXISTS queue(
  seq INTEGER PRIMARY KEY AUTOINCREMENT, wa_id TEXT UNIQUE,
  chat_jid TEXT, is_group INTEGER, text TEXT, media_type TEXT,
  media_path TEXT, status TEXT DEFAULT 'pending',
  claim_id TEXT, claimed_at INTEGER, created_at INTEGER)`);
db.exec(`CREATE TABLE IF NOT EXISTS seen_groups(
  chat_jid TEXT PRIMARY KEY, last_seen INTEGER)`);
const CLAIM_TTL = 600;

let sock = null;
async function startWhatsApp() {
  const { default: makeWASocket, useMultiFileAuthState, DisconnectReason,
          downloadMediaMessage } = await import('@whiskeysockets/baileys');
  const { state, saveCreds } = await useMultiFileAuthState(AUTH_DIR);
  sock = makeWASocket({ auth: state, printQRInTerminal: false });
  sock.ev.on('creds.update', saveCreds);
  let pairingRequested = false;
  sock.ev.on('connection.update', async (u) => {
    if (u.qr && BOT_NUMBER && !state.creds.registered && !pairingRequested) {
      // Minta kode sekali saja: permintaan berikutnya membatalkan kode
      // sebelumnya dan bisa kena rate limit. Kedaluwarsa? Restart service.
      pairingRequested = true;
      const code = await sock.requestPairingCode(BOT_NUMBER);
      console.log('Kode pairing (masukkan di HP nomor cadangan):', code);
    } else if (u.qr) {
      console.log('QR pairing tersedia; set BOT_NUMBER untuk kode pairing.');
    }
    if (u.connection === 'open') {
      cfg.botJid = sock.user.id.split(':')[0] + '@s.whatsapp.net';
      cfg.botLid = sock.user.lid ? sock.user.lid.split('@')[0].split(':')[0] + '@lid' : '';
      try {
        const lid = await sock.signalRepository?.lidMapping
          ?.getLIDForPN(cfg.botJid);
        if (lid) cfg.botLid = lid.split('@')[0].split(':')[0] + '@lid';
      } catch {}
      console.log('Bot LID:', cfg.botLid || '(belum dikenal)');
      cfg.botNumber = jidNumber(cfg.botJid);
      console.log('Terhubung sebagai', cfg.botJid);
    }
    if (u.connection === 'close') {
      const code = u.lastDisconnect?.error?.output?.statusCode;
      if (code !== DisconnectReason.loggedOut) {
        console.log('Koneksi putus, menyambung ulang...');
        setTimeout(startWhatsApp, 3000);
      } else console.log('Sesi logout; hapus folder auth dan pairing ulang.');
    }
  });
  sock.ev.on('messages.upsert', async ({ messages, type }) => {
    if (type !== 'notify') return;
    for (const msg of messages) {
      // Catat grup yang pernah disinggahi pemilik (untuk pendaftaran),
      // hanya bila pengirimnya pemilik; isi pesan grup tak terdaftar
      // tetap tidak disimpan.
      const chatJid = msg.key?.remoteJid || '';
      if (chatJid.endsWith('@g.us') && !msg.key?.fromMe) {
        const sender = msg.key?.participant || '';
        const senderAlt = msg.key?.participantAlt || '';
        if (cfg.allowedUsers.has(sender) || cfg.allowedUsers.has(senderAlt)) {
          db.prepare(`INSERT INTO seen_groups(chat_jid, last_seen) VALUES(?,?)
            ON CONFLICT(chat_jid) DO UPDATE SET last_seen=excluded.last_seen`)
            .run(chatJid, Math.floor(Date.now() / 1000));
        }
      }
      const hit = evaluate(msg, cfg);
      if (process.env.BRIDGE_DEBUG) {
        const m = unwrap(msg).message || {};
        console.log('[debug] upsert', type, chatJid,
          'fromMe=' + !!msg.key?.fromMe,
          'participant=' + (msg.key?.participant || '-'),
          'participantAlt=' + (msg.key?.participantAlt || '-'),
          'tipe=' + Object.keys(m).join(','),
          'lolos=' + !!hit);
      }
      if (!hit) continue;
      let mediaPath = null;
      if (hit.media_type) {
        try {
          // Foto bisa ada di pesan ini sendiri atau di pesan yang direply.
          const ctx = msg.message?.extendedTextMessage?.contextInfo;
          const target = msg.message?.imageMessage || msg.message?.audioMessage
            ? msg
            : { key: { remoteJid: chatJid, id: ctx?.stanzaId,
                       participant: ctx?.participant },
                message: ctx?.quotedMessage };
          const buf = await downloadMediaMessage(target, 'buffer', {});
          const ext = hit.media_type === 'photo' ? 'jpg'
            : hit.media_type === 'document'
              ? (String(hit.text).match(/\.(\w{2,5})\]/)?.[1] || 'bin')
              : 'ogg';
          mediaPath = path.join(MEDIA_DIR, `${msg.key.id}.${ext}`);
          fs.writeFileSync(mediaPath, buf);
        } catch (e) { console.log('unduh media gagal', e.message); }
      }
      db.prepare(`INSERT OR IGNORE INTO queue
        (wa_id, chat_jid, is_group, text, media_type, media_path, created_at)
        VALUES (?,?,?,?,?,?,?)`).run(msg.key.id, hit.chat_jid,
        hit.is_group ? 1 : 0, hit.text, hit.media_type, mediaPath,
        Math.floor(Date.now() / 1000));
    }
  });
}

function queueStatus() {
  const r = db.prepare(
    "SELECT COUNT(*) n, COALESCE(MAX(seq),0) m FROM queue WHERE status='pending'").get();
  return { pending: r.n, latest_seq: r.m };
}
function claimBatch() {
  const now = Math.floor(Date.now() / 1000);
  db.prepare(`UPDATE queue SET status='pending', claim_id=NULL
    WHERE status='claimed' AND claimed_at < ?`).run(now - CLAIM_TTL);
  const active = db.prepare(
    "SELECT claim_id FROM queue WHERE status='claimed' LIMIT 1").get();
  if (active) return { claim_id: active.claim_id, messages: [], busy: true };
  const rows = db.prepare(
    "SELECT * FROM queue WHERE status='pending' ORDER BY seq LIMIT 10").all();
  if (!rows.length) return { claim_id: null, messages: [] };
  const claimId = crypto.randomUUID();
  const upd = db.prepare(
    "UPDATE queue SET status='claimed', claim_id=?, claimed_at=? WHERE seq=?");
  rows.forEach(r => upd.run(claimId, now, r.seq));
  return { claim_id: claimId, messages: rows.map(r => ({
    seq: r.seq, chat_jid: r.chat_jid, is_group: !!r.is_group,
    text: r.text, media_type: r.media_type })) };
}
async function sendReply(body) {
  const rows = db.prepare(
    "SELECT * FROM queue WHERE claim_id=? ORDER BY seq").all(body.claim_id);
  if (!rows.length) {
    const done = db.prepare(
      "SELECT COUNT(*) n FROM queue WHERE status='done'").get();
    return { ok: true, duplicate: done.n > 0 };
  }
  const chat = rows[rows.length - 1].chat_jid;
  const text = String(body.text || '').slice(0, 4000);
  if (body.document_b64) {
    // Dokumen keluar hanya ke chat pribadi, sama seperti masuknya.
    if (chat.endsWith('@g.us')) return { ok: false,
      error: 'dokumen hanya untuk chat pribadi' };
    const name = String(body.document_name || 'dokumen.docx');
    const mime = { docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      xlsx: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      pptx: 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
      pdf: 'application/pdf', txt: 'text/plain', md: 'text/markdown',
      csv: 'text/csv' }[name.split('.').pop().toLowerCase()]
      || 'application/octet-stream';
    await sock.sendMessage(chat, {
      document: Buffer.from(body.document_b64, 'base64'),
      mimetype: mime, fileName: name, caption: text });
  } else if (body.photo_b64) {
    await sock.sendMessage(chat, { image: Buffer.from(body.photo_b64, 'base64'),
      caption: text });
  } else if (body.audio_b64) {
    await sock.sendMessage(chat, { audio: Buffer.from(body.audio_b64, 'base64'),
      mimetype: 'audio/ogg; codecs=opus', ptt: true });
    if (text) await sock.sendMessage(chat, { text });
  } else {
    await sock.sendMessage(chat, { text });
  }
  db.prepare("UPDATE queue SET status='done' WHERE claim_id=?").run(body.claim_id);
  return { ok: true };
}

const server = http.createServer((req, res) => {
  const json = (code, obj) => { res.writeHead(code,
    { 'Content-Type': 'application/json' }); res.end(JSON.stringify(obj)); };
  const authed = API_KEY && req.headers['x-api-key'] === API_KEY;
  let body = '';
  req.on('data', c => { body += c; if (body.length > 30e6) req.destroy(); });
  req.on('end', async () => {
    try {
      const data = body ? JSON.parse(body) : {};
      if (req.url === '/health') return json(200, { ok: true, wa: !!sock?.user });
      if (req.url === '/bridge/status') return json(200, queueStatus());
      if (!authed) return json(403, { ok: false });
      if (req.url === '/bridge/claim') return json(200, claimBatch());
      if (req.url === '/bridge/groups') {
        const rows = db.prepare(
          'SELECT chat_jid, last_seen FROM seen_groups ORDER BY last_seen DESC').all();
        return json(200, { groups: rows.map(r => ({ chat_jid: r.chat_jid,
          last_seen: r.last_seen, allowed: cfg.allowedGroups.has(r.chat_jid) })) });
      }
      if (req.url === '/bridge/reply') return json(200, await sendReply(data));
      if (req.url === '/bridge/release') {
        db.prepare(`UPDATE queue SET status='pending', claim_id=NULL
          WHERE claim_id=?`).run(data.claim_id);
        return json(200, { ok: true });
      }
      if (req.url.startsWith('/bridge/media')) {
        const seq = Number(new URL(req.url, 'http://x').searchParams.get('seq'));
        const r = db.prepare('SELECT media_path, media_type FROM queue WHERE seq=?')
          .get(seq);
        if (!r?.media_path || !fs.existsSync(r.media_path)) return json(404, { ok: false });
        res.writeHead(200, { 'Content-Type':
          r.media_type === 'photo' ? 'image/jpeg'
          : r.media_type === 'document' ? 'application/octet-stream'
          : 'audio/ogg' });
        return res.end(fs.readFileSync(r.media_path));
      }
      return json(404, { ok: false });
    } catch (e) { return json(500, { ok: false, error: e.message }); }
  });
});
server.listen(PORT, '127.0.0.1', () => console.log('HTTP di 127.0.0.1:' + PORT));
startWhatsApp();
