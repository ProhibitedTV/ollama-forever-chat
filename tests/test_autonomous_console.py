import threading
import unittest
from caller_worker import CallWorker
from call_console import Console
from caller_waiting_room import WaitingRoom


def allow(_):
    return {"allow":True,"topic":"ufo","summary":"A listener saw a light."}


class AutonomousConsoleTests(unittest.TestCase):
    def setUp(self):
        self.now=0
        self.console=Console(WaitingRoom(clock=lambda:self.now),moderator=allow,
                             transcribe=lambda _:"I saw a light",host_key="H"*32)
        self.console.review.set_enabled(True)

    def join(self):
        return self.console.dispatch("/api/join",self.console.invite_key,
            {"alias":"Listener","pitch":"A light","adult_confirmed":True,"ai_notice":True,
             "recording_consent":True,"broadcast_consent":True})["token"]

    def test_admission_without_producer(self):
        token=self.join()
        self.console.auto.tick()
        self.assertEqual(self.console.dispatch("/api/caller/status",token,{})["state"],"active")

    def test_manual_actions_blocked(self):
        for action in ("screen","accept","preview","decide","take","enable"):
            with self.assertRaises(PermissionError):
                self.console.dispatch("/api/producer/"+action,self.console.producer_key,{"enabled":True})

    def test_host_separate_key(self):
        token=self.join()
        for key in (token,self.console.producer_key,self.console.invite_key):
            with self.assertRaises(PermissionError):
                self.console.dispatch("/api/host/next",key,{})
        self.assertEqual(self.console.dispatch("/api/host/next","H"*32,{}),{"turn":None})

    def test_emergency_stop(self):
        self.join()
        self.console.dispatch("/api/producer/enable",self.console.producer_key,{"enabled":False})
        self.assertEqual(self.console.room.snapshot(),())
        self.assertFalse(self.console.room.enabled)

    def test_worker_timeout(self):
        worker=CallWorker(self.console.auto,clock=lambda:self.now,timeout=10)
        worker.last_tick=0
        self.now=11
        self.assertEqual(worker.check()["fault"],"worker_timeout")
        self.assertFalse(self.console.room.enabled)

    def test_worker_runs_and_closes(self):
        called=threading.Event()
        self.console.auto.tick=lambda:called.set()
        worker=CallWorker(self.console.auto,interval=.02)
        worker.start()
        self.addCleanup(worker.close)
        self.assertTrue(called.wait(2))
        worker.close()
        self.assertFalse(self.console.room.enabled)
