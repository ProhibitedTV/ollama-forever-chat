import unittest
from voicemail import Mailbox
from test_autonomous_calls import audio,allow


class MailboxTests(unittest.TestCase):
    def setUp(self):
        self.now=0
        self.box=Mailbox(allow,lambda _:"A light", "I"*32,"H"*32,clock=lambda:self.now,capacity=1)
    def join(self):
        return self.box.dispatch("/api/join","I"*32,dict(adult_confirmed=True,ai_notice=True,
            recording_consent=True,broadcast_consent=True))["token"]
    def submit(self):
        token=self.join()
        self.assertEqual(self.box.dispatch("/api/caller/audio",token,audio()),{"accepted":True})
        return token
    def test_leave_immediately_then_screen(self):
        token=self.submit()
        with self.assertRaises(PermissionError):self.box.dispatch("/api/caller/audio",token,audio())
        self.assertEqual(self.box.dispatch("/api/host/next","H"*32,{})["turn"],None)
        self.box.tick()
        turn=self.box.dispatch("/api/host/next","H"*32,{})["turn"]
        self.assertEqual(set(turn),{"id","topic","summary"})
        self.assertIsNone(self.box.dispatch("/api/host/next","H"*32,{})["turn"])
        self.assertEqual(len(self.box.pending),0)
    def test_rejected_message_never_delivered(self):
        self.box.transcribe=lambda _:"Call me at 555-123-4567"
        self.submit();self.box.tick()
        self.assertEqual(self.box.stats["rejected"],1)
        self.assertIsNone(self.box.dispatch("/api/host/next","H"*32,{})["turn"])
    def test_expiry_and_capacity(self):
        self.submit()
        token=self.join()
        with self.assertRaises(RuntimeError):self.box.dispatch("/api/caller/audio",token,audio())
        self.now=601
        self.box.tick()
        self.assertEqual(self.box.stats["expired"],1)
    def test_host_key_separate(self):
        self.submit();self.box.tick()
        with self.assertRaises(PermissionError):self.box.dispatch("/api/host/next","I"*32,{})
        self.assertIsNotNone(self.box.dispatch("/api/host/next","H"*32,{})["turn"])
    def test_close_discards_all(self):
        self.submit();self.box.close()
        self.assertEqual(len(self.box.pending),0)
        self.assertIsNone(self.box.dispatch("/api/host/next","H"*32,{})["turn"])
