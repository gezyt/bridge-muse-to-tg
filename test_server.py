#!/usr/bin/env python3
"""Uji logika penyaringan + antrean jembatan, tanpa Telegram sungguhan."""
import os
import tempfile
import unittest

os.environ["BRIDGE_DRY_RUN"] = "1"
os.environ["ALLOWED_USER_IDS"] = "111"
os.environ["ALLOWED_CHAT_IDS"] = "-100999"
os.environ["TELEGRAM_BOT_TOKEN"] = "999:token-uji"
os.environ["TELEGRAM_BOT_USERNAME"] = "gezytbot"
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")

import server  # noqa: E402

def upd(update_id, user_id, chat_id, chat_type, text, message_id=1,
        entities=None, reply_from=None, title=None, reply_text=None):
    chat = {"id": chat_id, "type": chat_type}
    if title:
        chat["title"] = title
    msg = {
        "message_id": message_id,
        "from": {"id": user_id},
        "chat": chat,
        "text": text,
    }
    if entities:
        msg["entities"] = entities
    if reply_from or reply_text:
        msg["reply_to_message"] = {"message_id": 99,
                                   "from": reply_from or {"id": user_id}}
        if reply_text:
            msg["reply_to_message"]["text"] = reply_text
    return {"update_id": update_id, "message": msg}

def mention(text, name="@gezytbot"):
    return [{"type": "mention", "offset": text.index(name), "length": len(name)}]

class BridgeTest(unittest.TestCase):
    def test_1_filter_dan_antrean(self):
        # Orang lain di grup terdaftar: dibuang.
        self.assertEqual(
            server.handle_update(upd(1, 222, -100999, "supergroup", "@bot halo")),
            "ignored:not-allowed-user",
        )
        # Orang lain chat pribadi: dibuang.
        self.assertEqual(
            server.handle_update(upd(2, 222, 222, "private", "halo")),
            "ignored:not-allowed-user",
        )
        # Pak Gun di grup TIDAK terdaftar: dibuang, tapi ID grupnya tercatat.
        self.assertEqual(
            server.handle_update(upd(3, 111, -100555, "supergroup", "halo",
                                     title="Grup Uji")),
            "ignored:chat-not-allowed",
        )
        groups = {g["chat_id"]: g for g in server.seen_groups()["groups"]}
        self.assertEqual(groups[-100555]["title"], "Grup Uji")
        self.assertFalse(groups[-100555]["allowed"])
        # Orang lain di grup lain tidak dicatat sama sekali.
        server.handle_update(upd(30, 222, -100777, "supergroup", "halo",
                                 title="Grup Orang"))
        self.assertNotIn(-100777,
                         {g["chat_id"] for g in server.seen_groups()["groups"]})
        # Pak Gun di grup terdaftar TANPA mention/reply: dibuang.
        self.assertEqual(
            server.handle_update(upd(31, 111, -100999, "supergroup", "halo semua")),
            "ignored:not-addressed-to-bot",
        )
        # Mention ke orang lain: dibuang.
        self.assertEqual(
            server.handle_update(upd(32, 111, -100999, "supergroup",
                                     "@oranglain halo",
                                     entities=mention("@oranglain halo", "@oranglain"))),
            "ignored:not-addressed-to-bot",
        )
        # Pak Gun chat pribadi + grup terdaftar: masuk antrean.
        self.assertEqual(
            server.handle_update(upd(4, 111, 111, "private", "halo brain", 10)),
            "queued",
        )
        self.assertEqual(
            server.handle_update(upd(5, 111, -100999, "supergroup",
                                     "@gezytbot tes", 11,
                                     entities=mention("@gezytbot tes"))),
            "queued",
        )
        # Update duplikat dari Telegram tidak menggandakan antrean.
        server.handle_update(upd(5, 111, -100999, "supergroup", "@gezytbot tes", 11,
                                 entities=mention("@gezytbot tes")))
        self.assertEqual(server.queue_status()["pending"], 2)

    def test_2_claim_reply_idempoten(self):
        batch = server.claim_batch()
        self.assertEqual(len(batch["messages"]), 1)  # chat tertua dulu
        self.assertEqual(batch["messages"][0]["text"], "halo brain")
        # Batch kedua tidak bisa diambil selagi batch pertama aktif.
        self.assertTrue(server.claim_batch()["busy"])

        self.assertTrue(server.send_reply(batch["claim_id"], "Halo Pak Gun")["ok"])
        # Reply ulang dengan claim sama tidak mengirim dua kali.
        self.assertTrue(server.send_reply(batch["claim_id"], "Halo Pak Gun")["duplicate"])

        batch2 = server.claim_batch()
        self.assertEqual(batch2["messages"][0]["chat_type"], "supergroup")
        # Mention pembuka dibuang dari teks yang diantrekan.
        self.assertEqual(batch2["messages"][0]["text"], "tes")
        server.release_claim(batch2["claim_id"])
        self.assertEqual(server.queue_status()["pending"], 1)



class GroupAddressingTest(unittest.TestCase):
    def test_reply_dan_perintah(self):
        # Reply ke pesan bot di grup terdaftar: masuk antrean.
        self.assertEqual(
            server.handle_update(upd(40, 111, -100999, "supergroup",
                                     "lanjutan ya", 20,
                                     reply_from={"id": 999, "is_bot": True,
                                                 "username": "gezytbot"})),
            "queued",
        )
        # Reply ke pesan orang lain: dibuang.
        self.assertEqual(
            server.handle_update(upd(41, 111, -100999, "supergroup",
                                     "setuju", 21,
                                     reply_from={"id": 222})),
            "ignored:not-addressed-to-bot",
        )
        # Perintah yang dialamatkan ke bot: masuk antrean, perintah dibuang.
        cmd = "/tanya@gezytbot apa kabar"
        self.assertEqual(
            server.handle_update(upd(42, 111, -100999, "supergroup", cmd, 22,
                                     entities=[{"type": "bot_command",
                                                "offset": 0,
                                                "length": len("/tanya@gezytbot")}])),
            "queued",
        )
        # Mention sambil reply pesan sendiri (mis. tautan): konteks kutipan
        # ikut masuk antrean.
        self.assertEqual(
            server.handle_update(upd(
                44, 111, -100999, "supergroup",
                "@gezytbot jelaskan ini apa ya!", 24,
                entities=mention("@gezytbot jelaskan ini apa ya!"),
                reply_text="https://example.com/repo")),
            "queued",
        )
        batch = server.claim_batch()
        texts = [m["text"] for m in batch["messages"]]
        self.assertTrue(any("https://example.com/repo" in x
                            and "jelaskan ini" in x for x in texts))
        server.release_claim(batch["claim_id"])
        # Perintah tanpa alamat bot di grup: dibuang.
        self.assertEqual(
            server.handle_update(upd(43, 111, -100999, "supergroup",
                                     "/tanya apa kabar", 23,
                                     entities=[{"type": "bot_command",
                                                "offset": 0, "length": 6}])),
            "ignored:not-addressed-to-bot",
        )


class MediaTest(unittest.TestCase):
    def test_foto_dan_voice(self):
        # Foto tanpa caption di chat pribadi: masuk antrean sebagai media.
        photo = {"update_id": 50, "message": {
            "message_id": 30, "from": {"id": 111},
            "chat": {"id": 111, "type": "private"},
            "photo": [{"file_id": "kecil"}, {"file_id": "besar"}]}}
        self.assertEqual(server.handle_update(photo), "queued")
        # Voice di grup terdaftar tanpa mention: dibuang.
        voice_group = {"update_id": 51, "message": {
            "message_id": 31, "from": {"id": 111},
            "chat": {"id": -100999, "type": "supergroup"},
            "voice": {"file_id": "suara1"}}}
        self.assertEqual(server.handle_update(voice_group),
                         "ignored:not-addressed-to-bot")
        # Voice pribadi: masuk antrean; media bisa diambil (dry-run).
        voice = {"update_id": 52, "message": {
            "message_id": 32, "from": {"id": 111},
            "chat": {"id": 111, "type": "private"},
            "voice": {"file_id": "suara2"}}}
        self.assertEqual(server.handle_update(voice), "queued")
        media = []
        for _ in range(10):
            batch = server.claim_batch()
            if not batch["messages"]:
                break
            media += [m for m in batch["messages"] if m["media_type"]]
            server.send_reply(batch["claim_id"], "ok")
        self.assertEqual([m["media_type"] for m in media], ["photo", "voice"])
        data, ctype, name = server.fetch_media(media[0]["seq"])
        self.assertTrue(data)


class PhotoReplyTest(unittest.TestCase):
    def test_reply_foto(self):
        import base64 as b64
        server.handle_update(upd(60, 111, 111, "private", "buatkan gambar", 40))
        batch = server.claim_batch()
        result = server.send_reply(
            batch["claim_id"], "Ini gambarnya",
            photo_b64=b64.b64encode(b"\xff\xd8fake-jpeg").decode(),
            photo_name="hasil.jpg")
        self.assertTrue(result["ok"])
        # Idempoten: reply ulang tidak mengirim dua kali.
        self.assertTrue(server.send_reply(batch["claim_id"], "lagi")["duplicate"])


class VoiceReplyTest(unittest.TestCase):
    def test_reply_voice(self):
        import base64 as b64
        server.handle_update(upd(61, 111, 111, "private", "buatkan voice", 41))
        batch = server.claim_batch()
        result = server.send_reply(
            batch["claim_id"], "Semangat!",
            audio_b64=b64.b64encode(b"OggS-fake").decode(),
            audio_name="semangat.ogg")
        self.assertTrue(result["ok"])


class ZZDocumentTest(unittest.TestCase):
    def _doc(self, uid, chat_id, chat_type, caption=""):
        return {"update_id": uid, "message": {
            "message_id": uid, "from": {"id": 111},
            "chat": {"id": chat_id, "type": chat_type},
            "caption": caption,
            "caption_entities": mention(caption) if "@gezytbot" in caption else [],
            "document": {"file_id": "doc-1", "file_name": "soal.docx"}}}

    def test_dokumen_pribadi_dan_grup_mention(self):
        self.assertEqual(server.handle_update(
            self._doc(70, 111, "private", "tolong ringkas")), "queued")
        batch = server.claim_batch()
        self.assertEqual(batch["messages"][0]["media_type"], "document")
        import base64 as b64
        result = server.send_reply(
            batch["claim_id"], "Ini hasilnya",
            document_b64=b64.b64encode(b"PK-fake-docx").decode(),
            document_name="hasil.docx")
        self.assertTrue(result["ok"])
        # Di grup terdaftar dokumen lolos bila caption mention bot,
        # dan dibuang tanpa mention.
        self.assertEqual(server.handle_update(
            self._doc(71, -100999, "supergroup", "@gezytbot ringkas")), "queued")
        self.assertNotEqual(server.handle_update(
            self._doc(72, -100999, "supergroup", "ringkas")), "queued")


if __name__ == "__main__":
    unittest.main(verbosity=2)
