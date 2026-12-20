// Saringan pesan WhatsApp: hanya pemilik (nomor Pak Gun) yang dilayani.
// Di grup: hanya grup terdaftar + pemicu (/muse, mention bot, quote bot).
// Pengirim lain dibuang dan tidak disimpan.

function jidNumber(jid) {
  return String(jid || '').split('@')[0].split(':')[0].replace(/\D/g, '');
}

function normalizeAllowed(list) {
  return new Set(String(list || '').split(',').map(s => s.trim()).filter(Boolean)
    .map(s => s.includes('@') ? s : s.replace(/\D/g, '') + '@s.whatsapp.net'));
}

function unwrap(msg) {
  let m = msg.message || {};
  for (let i = 0; i < 3; i++) {
    const inner = m.ephemeralMessage?.message || m.viewOnceMessage?.message ||
      m.viewOnceMessageV2?.message || m.documentWithCaptionMessage?.message;
    if (!inner) break;
    m = inner;
  }
  return { ...msg, message: m };
}

function extractText(msg) {
  const m = msg.message || {};
  return m.conversation || m.extendedTextMessage?.text ||
    m.imageMessage?.caption || m.videoMessage?.caption ||
    m.documentMessage?.caption || '';
}

function quotedContext(msg) {
  const ctx = msg.message?.extendedTextMessage?.contextInfo ||
    msg.message?.imageMessage?.contextInfo ||
    msg.message?.audioMessage?.contextInfo;
  const q = ctx?.quotedMessage;
  if (!q) return null;
  const text = q.conversation || q.extendedTextMessage?.text ||
    q.imageMessage?.caption || '';
  return { text: text.slice(0, 1500), participant: ctx.participant || '',
           stanzaId: ctx.stanzaId || '' };
}

function mediaType(msg) {
  const m = msg.message || {};
  if (m.imageMessage) return 'photo';
  if (m.audioMessage) return 'voice';
  if (m.documentMessage) return 'document';
  return null;
}

// Mengembalikan {text, media_type} bila pesan lolos, atau null bila dibuang.
function evaluate(rawMsg, cfg) {
  const msg = unwrap(rawMsg || {});
  if (!msg || msg.key?.fromMe) return null;
  const chatJid = msg.key?.remoteJid || '';
  const isGroup = chatJid.endsWith('@g.us');
  // Baileys 7: pengirim bisa tampil sebagai @lid; nomor teleponnya ada
  // di remoteJidAlt (DM) / participantAlt (grup). Cek kedua identitas.
  const senderJid = isGroup ? (msg.key?.participant || '') : chatJid;
  const senderAlt = isGroup ? (msg.key?.participantAlt || '')
                            : (msg.key?.remoteJidAlt || '');
  if (!cfg.allowedUsers.has(senderJid) &&
      !cfg.allowedUsers.has(senderAlt)) return null;       // bukan Pak Gun
  let text = extractText(msg).trim();
  const quote0 = quotedContext(msg);
  const media = mediaType(msg) ||
    (quote0 && msg.message?.extendedTextMessage?.contextInfo?.quotedMessage?.imageMessage
      ? 'photo' : null);
  if (isGroup) {
    // Dokumen hanya di chat pribadi, keputusan pemilik.
    if (media === 'document') return null;
    if (!cfg.allowedGroups.has(chatJid)) return null;    // grup tak terdaftar
    const ctx = msg.message?.extendedTextMessage?.contextInfo ||
      msg.message?.imageMessage?.contextInfo ||
      msg.message?.audioMessage?.contextInfo ||
      msg.message?.videoMessage?.contextInfo;
    const mentioned = (ctx?.mentionedJid || []).some(j =>
      j === cfg.botJid || j === cfg.botLid) ||
      // Mention tampil sebagai nama kontak (@GEZY); JID-nya bisa LID yang
      // belum dikenal server. Pengirim sudah pasti pemilik, jadi mention
      // apa pun dari pemilik di grup terdaftar dianggap memanggil bot.
      (ctx?.mentionedJid || []).length > 0;
    const quotedBot = ctx?.participant === cfg.botJid ||
      (cfg.botLid && jidNumber(ctx?.participant) === jidNumber(cfg.botLid));
    const prefixed = /^\/muse\b/i.test(text);
    // Voice note tidak punya caption untuk mention; keputusan pemilik:
    // voice beliau di grup terdaftar selalu dilayani.
    const voiceOwner = media === 'voice';
    if (!mentioned && !quotedBot && !prefixed && !voiceOwner) return null;
    text = text.replace(/^\/muse\b/i, '').trim();
    if (cfg.botNumber) {
      text = text.replace(new RegExp('@' + cfg.botNumber + '\\b', 'g'), '').trim();
    }
  }
  if (!text && !media) return null;
  const quote = quotedContext(msg);
  if (quote && quote.text) {
    text = `[Konteks: pesan yang direply: "${quote.text}"]\n${text}`;
  }
  const docName = msg.message?.documentMessage?.fileName;
  return { text: text || (media === 'photo' ? '[foto]'
      : media === 'document' ? `[dokumen: ${docName || 'berkas'}]`
      : '[voice note]'),
           media_type: media, chat_jid: chatJid, is_group: isGroup,
           message_id: msg.key.id };
}

module.exports = { jidNumber, normalizeAllowed, extractText, evaluate, unwrap };
