import unittest
from caller_waiting_room import WaitingRoom


class WaitingRoomTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.room = WaitingRoom(capacity=2, wait_seconds=10, call_seconds=5, clock=lambda: self.now)
        self.room.set_enabled(True)

    def submit(self, **kwargs):
        consent = dict(adult_confirmed=True, ai_notice=True, recording_consent=True, broadcast_consent=True)
        consent.update(kwargs)
        return self.room.submit("Listener", "A strange light", **consent)

    def test_requires_all_confirmations(self):
        for key in ("adult_confirmed", "ai_notice", "recording_consent", "broadcast_consent"):
            with self.assertRaises(ValueError):
                self.submit(**{key: False})

    def test_screening_and_one_active(self):
        a, b = self.submit(), self.submit()
        self.assertIsNone(self.room.accept())
        self.room.screen(a, approved=True)
        self.room.screen(b, approved=True)
        self.assertEqual(self.room.accept().id, a)
        self.assertIsNone(self.room.accept())
        self.room.disconnect(a)
        self.assertEqual(self.room.accept().id, b)

    def test_reject_removes_pitch(self):
        a = self.submit()
        self.room.screen(a, approved=False)
        self.assertEqual(self.room.snapshot(), ())
        self.assertIsNone(self.room.accept())

    def test_capacity_and_expiry(self):
        self.submit()
        self.submit()
        with self.assertRaises(RuntimeError):
            self.submit()
        self.now = 10
        self.submit()
        self.assertEqual(len(self.room.snapshot()), 1)

    def test_active_timeout(self):
        a = self.submit()
        self.room.screen(a, approved=True)
        self.room.accept()
        self.now = 5
        self.assertFalse(self.room.is_active(a))

    def test_disable_dumps_everyone(self):
        a = self.submit()
        self.room.screen(a, approved=True)
        self.room.accept()
        self.room.set_enabled(False)
        self.assertFalse(self.room.is_active(a))
        self.assertEqual(self.room.snapshot(), ())
        with self.assertRaises(RuntimeError):
            self.submit()

    def test_waiting_caller_cannot_be_active(self):
        a = self.submit()
        self.assertFalse(self.room.is_active(a))
        self.room.disconnect(a)
        with self.assertRaises(ValueError):
            self.room.screen(a, approved=True)
