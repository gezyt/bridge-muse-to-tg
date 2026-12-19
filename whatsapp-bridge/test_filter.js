const assert = require('assert');
const { normalizeAllowed, evaluate } = require('./filter');
const cfg = {
  allowedUsers: normalizeAllowed('628111111111'),
  allowedGroups: normalizeAllowed('120363000000000000@g.us'),
  botJid: '628222222222@s.whatsapp.net', botNumber: '628222222222',
};
const dm = (from, text) => ({ key: { remoteJid: from, id: 'A' },
  message: { conversation: text } });
const grp = (from, text, extra = {}) => ({ key: {
  remoteJid: '120363000000000000@g.us', participant: from, id: 'B' },
  message: { extendedTextMessage: { text, contextInfo: extra } } });
const PAK = '628111111111@s.whatsapp.net', LAIN = '628333333333@s.whatsapp.net';

assert.ok(evaluate(dm(PAK, 'halo'), cfg), 'DM Pak Gun lolos');
assert.strictEqual(evaluate(dm(LAIN, 'halo'), cfg), null, 'DM orang lain dibuang');
assert.strictEqual(evaluate(grp(PAK, 'halo semua'), cfg), null, 'grup tanpa pemicu dibuang');
assert.strictEqual(evaluate(grp(PAK, '/muse halo'), cfg).text, 'halo', 'prefix /muse');
assert.ok(evaluate(grp(PAK, '@628222222222 halo',
  { mentionedJid: [cfg.botJid] }), cfg), 'mention bot');
assert.strictEqual(evaluate(grp(LAIN, '/muse halo'), cfg), null,
  'orang lain di grup tetap dibuang walau pakai prefix');
const foto = { key: { remoteJid: PAK, id: 'C' }, message: { imageMessage: {} } };
assert.strictEqual(evaluate(foto, cfg).media_type, 'photo', 'foto tanpa caption');
console.log('7/7 tes saringan lulus');
