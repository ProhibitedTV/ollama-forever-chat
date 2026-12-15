import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
import wave

from caller_return import ReturnAudio
from caller_waiting_room import WaitingRoom
from audio_mastering import SAMPLE_RATE,GAP_FRAMES


class ReturnTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)
        self.now=0
        self.room=WaitingRoom(clock=lambda:self.now)
        self.room.set_enabled(True)
        self.cid=self.room.submit("Listener","Story",adult_confirmed=True,
            ai_notice=True,recording_consent=True,broadcast_consent=True)
        self.room.screen(self.cid,approved=True)
        self.room.accept()
        self.ret=ReturnAudio(self.room,self.path,"session")
        self.turn=SimpleNamespace(caller_id=self.cid,utterance_id="utterance")
        self.ret.reserve(self.turn)
        self.caption="What did the light look like?"
        self.digest=hashlib.sha256(self.caption.encode()).hexdigest()

    def write_clip(self,caption=None):
        frames=SAMPLE_RATE+GAP_FRAMES
        stem="000000000000-A"
        with wave.open(str(self.path/(stem+".wav")),"wb") as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(SAMPLE_RATE)
            w.writeframes(b"\0\0"*frames)
        (self.path/(stem+".clip.json")).write_text(json.dumps({
            "schema":1,"session_id":"session","turn":0,"agent":"A",
            "wav":stem+".wav","sample_rate":SAMPLE_RATE,"channels":1,
            "frames":frames,"caption":caption or self.caption,
            "caption_start_seconds":0,"caption_end_seconds":1,
            "duration_seconds":frames/SAMPLE_RATE}))

    def test_wait_for_commit_and_tts(self):
        self.assertIsNone(self.ret.audio(self.cid))
        self.ret.commit("utterance",0,self.digest)
        self.assertIsNone(self.ret.audio(self.cid))
        self.write_clip()
        self.assertIsNone(self.ret.audio("other"))
        self.assertTrue(self.ret.audio(self.cid).startswith(b"RIFF"))
        self.assertIsNone(self.ret.audio(self.cid))

    def test_caption_mismatch(self):
        self.ret.commit("utterance",0,self.digest)
        self.write_clip("Different response")
        with self.assertRaises(ValueError):
            self.ret.audio(self.cid)

    def test_expiry_and_disconnect(self):
        self.ret.commit("utterance",0,self.digest)
        self.write_clip()
        self.room.disconnect(self.cid)
        self.assertIsNone(self.ret.audio(self.cid))

    def test_stale_receipt(self):
        with self.assertRaises(ValueError):
            self.ret.commit("wrong",0,self.digest)
        self.now=90
        with self.assertRaises(ValueError):
            self.ret.commit("utterance",0,self.digest)

    def test_reject_only_matching_uncommitted(self):
        self.assertFalse(self.ret.reject("wrong"))
        self.assertTrue(self.ret.pending(self.cid))
        self.assertTrue(self.ret.reject("utterance"))
        self.assertFalse(self.ret.pending(self.cid))
        self.ret.reserve(self.turn)
        self.ret.commit("utterance",0,self.digest)
        self.assertFalse(self.ret.reject("utterance"))
        self.assertTrue(self.ret.pending(self.cid))

    def test_delivered_latency_is_content_free(self):
        self.ret.discard()
        self.now=15
        self.turn.timing=(0,8,10,13)
        self.ret.reserve(self.turn)
        self.now=21
        self.ret.commit("utterance",0,self.digest)
        self.write_clip()
        self.now=31
        self.assertIsNone(self.ret.audio("other"))
        self.assertEqual(self.ret.delivered,0)
        self.assertIsNotNone(self.ret.audio(self.cid))
        self.assertEqual(self.ret.delivered,1)
        self.assertEqual(self.ret.last_latency,dict(hold_and_queue=8,transcription=2,
            input_moderation=3,host_pickup=2,host_reply_and_moderation=6,
            tts_queue_and_poll=10,total=31))
        self.assertNotIn("utterance",self.ret.last_latency)
