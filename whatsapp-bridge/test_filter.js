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
const dmLid = { key: { remoteJid: '123456789012345@lid',
  remoteJidAlt: PAK, id: 'D' }, message: { conversation: 'halo' } };
assert.ok(evaluate(dmLid, cfg), 'DM Pak Gun via LID lolos');
const dmLidLain = { key: { remoteJid: '999999999999999@lid',
  remoteJidAlt: LAIN, id: 'E' }, message: { conversation: 'halo' } };
assert.strictEqual(evaluate(dmLidLain, cfg), null, 'LID orang lain dibuang');
const grpLid = { key: { remoteJid: '120363000000000000@g.us',
  participant: '123456789012345@lid', participantAlt: PAK, id: 'F' },
  message: { extendedTextMessage: { text: '/muse halo', contextInfo: {} } } };
assert.ok(evaluate(grpLid, cfg), 'grup Pak Gun via LID lolos');
cfg.botLid = '555555555555555@lid';
assert.ok(evaluate(grp(PAK, 'halo', { mentionedJid: [cfg.botLid] }), cfg),
  'mention bot via LID');
assert.ok(evaluate(grp(PAK, '@GEZY jelaskan foto ini',
  { mentionedJid: ['227290491420906@lid'] }), cfg),
  'mention nama kontak via LID tak dikenal');
const quoteFoto = { key: { remoteJid: '120363000000000000@g.us',
  participant: PAK, id: 'G' }, message: { extendedTextMessage: {
  text: '@GEZY jelaskan foto ini', contextInfo: {
    mentionedJid: ['227290491420906@lid'], participant: LAIN,
    stanzaId: 'H', quotedMessage: { imageMessage: { caption: 'Sowan' } } } } } };
assert.strictEqual(evaluate(quoteFoto, cfg).media_type, 'photo',
  'foto yang direply ikut terbawa');
const fotoMention = { key: { remoteJid: '120363000000000000@g.us',
  participant: PAK, id: 'I' }, message: { imageMessage: {
  caption: '@GEZY jelaskan foto ini',
  contextInfo: { mentionedJid: ['227290491420906@lid'] } } } };
assert.strictEqual(evaluate(fotoMention, cfg).media_type, 'photo',
  'foto caption mention di grup lolos');
const voiceGrup = { key: { remoteJid: '120363000000000000@g.us',
  participant: PAK, id: 'J' }, message: { audioMessage: { ptt: true } } };
assert.strictEqual(evaluate(voiceGrup, cfg).media_type, 'voice',
  'voice pemilik di grup terdaftar selalu dilayani');
const voiceGrupLain = { key: { remoteJid: '120363000000000000@g.us',
  participant: LAIN, id: 'K' }, message: { audioMessage: { ptt: true } } };
assert.strictEqual(evaluate(voiceGrupLain, cfg), null,
  'voice orang lain di grup tetap dibuang');
const voiceEph = { key: { remoteJid: '120363000000000000@g.us',
  participant: PAK, id: 'L' }, message: { ephemeralMessage: { message: {
  audioMessage: { ptt: true } } } } };
assert.strictEqual(evaluate(voiceEph, cfg).media_type, 'voice',
  'voice ephemeral di grup lolos');
const docDm = { key: { remoteJid: PAK, id: 'M' }, message: {
  documentMessage: { fileName: 'soal.docx', caption: 'tolong ringkas' } } };
assert.strictEqual(evaluate(docDm, cfg).media_type, 'document',
  'dokumen DM lolos');
const docGrup = { key: { remoteJid: '120363000000000000@g.us',
  participant: PAK, id: 'N' }, message: { documentMessage: {
  fileName: 'soal.docx', caption: '@GEZY ringkas',
  contextInfo: { mentionedJid: ['227290491420906@lid'] } } } };
assert.strictEqual(evaluate(docGrup, cfg).media_type, 'document',
  'dokumen grup caption mention lolos');
const docGrupPolos = { key: { remoteJid: '120363000000000000@g.us',
  participant: PAK, id: 'Q' }, message: { documentMessage: {
  fileName: 'soal.docx', caption: 'ringkas' } } };
assert.strictEqual(evaluate(docGrupPolos, cfg), null,
  'dokumen grup tanpa pemicu dibuang');
const cfgLid = { ...cfg, botLid: '227290491420906@lid@lid' };
const replyBotLid = { key: { remoteJid: '120363000000000000@g.us',
  participant: PAK, id: 'O' }, message: { extendedTextMessage: {
  text: 'alhamdulillah aku baik', contextInfo: {
    participant: '227290491420906@lid', stanzaId: 'P',
    quotedMessage: { conversation: 'Halo Pak Gun' } } } } };
assert.ok(evaluate(replyBotLid, cfgLid),
  'reply ke bot via LID lolos walau botLid dobel @lid');
console.log('21/21 tes saringan lulus');
