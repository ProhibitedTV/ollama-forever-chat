import io
import unittest
import wave

from caller_audio_review import AudioReview, canonical_wav, RATE
from caller_waiting_room import WaitingRoom


def wav(frames=2400, rate=RATE, channels=1):
    out=io.BytesIO()
    with wave.open(out,"wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\0\0"*frames*channels)
    return out.getvalue()


class AudioReviewTests(unittest.TestCase):
    def setUp(self):
        self.now=0
        self.room=WaitingRoom(clock=lambda:self.now,call_seconds=30)
        self.gate=AudioReview(self.room,delay_seconds=3,review_seconds=15)
        self.gate.set_enabled(True)
        self.cid=self.admit()

    def admit(self):
        cid=self.room.submit("Listener","A strange light",adult_confirmed=True,
                             ai_notice=True,recording_consent=True,broadcast_consent=True)
        self.room.screen(cid,approved=True)
        self.room.accept()
        return cid

    def submit(self):
        self.gate.submit(self.cid,wav())
        return self.gate.preview()

    def approve(self):
        clip=self.submit()
        self.gate.decide(clip.id,clip.sha256,approved=True)
        return clip

    def test_approval_delay_and_one_shot(self):
        clip=self.submit()
        self.assertIsNone(self.gate.take())
        self.gate.decide(clip.id,clip.sha256,approved=True)
        self.assertIsNone(self.gate.take())
        self.now=3
        self.assertEqual(self.gate.take().id,clip.id)
        self.assertIsNone(self.gate.take())

    def test_unreviewed_after_delay_never_released(self):
        self.submit()
        self.now=8
        self.assertIsNone(self.gate.take())

    def test_wrong_digest_and_stale_id(self):
        clip=self.submit()
        with self.assertRaises(ValueError):
            self.gate.decide(clip.id,"wrong",approved=True)
        with self.assertRaises(ValueError):
            self.gate.decide("old",clip.sha256,approved=True)
        self.assertIsNone(self.gate.take())

    def test_rejection_and_dump(self):
        clip=self.submit()
        self.gate.decide(clip.id,clip.sha256,approved=False)
        self.assertIsNone(self.gate.preview())
        self.approve()
        self.gate.dump()
        self.now=8
        self.assertIsNone(self.gate.take())

    def test_disconnect_revokes_approved_audio(self):
        self.approve()
        self.room.disconnect(self.cid)
        self.now=3
        self.assertIsNone(self.gate.take())
        self.assertIsNone(self.gate.preview())

    def test_close_then_reopen_does_not_replay(self):
        self.approve()
        self.gate.set_enabled(False)
        self.gate.set_enabled(True)
        self.admit()
        self.now=3
        self.assertIsNone(self.gate.take())

    def test_expiry(self):
        self.approve()
        self.now=15
        self.assertIsNone(self.gate.take())

    def test_active_expiry(self):
        self.now=27
        self.approve()
        self.now=30
        self.assertIsNone(self.gate.take())

    def test_one_pending_and_unknown_caller(self):
        self.submit()
        with self.assertRaises(RuntimeError):
            self.gate.submit(self.cid,wav())
        with self.assertRaises(ValueError):
            self.gate.submit("other",wav())

    def test_invalid_audio(self):
        for data in (b"garbage",wav(rate=48000),wav(channels=2),
                     wav()[:-2],wav(frames=RATE*21)):
            with self.assertRaises(ValueError):
                canonical_wav(data)

    def test_canonical_audio(self):
        data=wav()
        result,frames=canonical_wav(data+b"private metadata")
        self.assertEqual(result,data)
        self.assertEqual(frames,2400)
