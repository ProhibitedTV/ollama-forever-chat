import io
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
import wave

from call_console import Console
from caller_waiting_room import WaitingRoom
from caller_host_bridge import CallerBridge


def allow(_):
    return {"allow":True,"topic":"ufo","summary":"A listener saw a light."}


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.now=0
        self.c=Console(WaitingRoom(clock=lambda:self.now),moderator=allow,
                       transcribe=lambda _:"I saw a light",host_key="H"*32,
                       return_queue=Path(self.temp.name),return_session="show")
        self.c.review.set_enabled(True)
        self.token=self.c.dispatch("/api/join",self.c.invite_key,dict(
            alias="Listener",pitch="A light",adult_confirmed=True,ai_notice=True,
            recording_consent=True,broadcast_consent=True))["token"]
        self.c.auto.tick()
        out=io.BytesIO()
        with wave.open(out,"wb") as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000)
            w.writeframes(b"\0\0"*2400)
        self.wav=out.getvalue()

    def call(self,action,data=None):
        return self.c.dispatch("/api/caller/"+action,self.token,data if data is not None else {})

    def host(self,action,data=None):
        return self.c.dispatch("/api/host/"+action,"H"*32,data or {})

    def test_no_overlap_and_failure_releases(self):
        self.call("audio",self.wav)
        self.assertTrue(self.call("status")["review_pending"])
        self.now=8
        self.c.auto.tick()
        self.assertTrue(self.call("status")["host_pending"])
        with self.assertRaises(ValueError):
            self.call("audio",self.wav)
        turn=self.host("next")["turn"]
        self.assertTrue(self.call("status")["return_pending"])
        with self.assertRaises(ValueError):
            self.call("audio",self.wav)
        self.assertFalse(self.host("rejected",{"id":"wrong"})["released"])
        self.assertTrue(self.host("rejected",{"id":turn["id"]})["released"])
        self.assertFalse(self.call("status")["return_pending"])
        self.call("audio",self.wav)

    def test_rejected_reply_notifies_service(self):
        owner=self
        self.call("audio",self.wav)
        self.now=8
        self.c.auto.tick()
        class Source:
            def __call__(self):return owner.host("next")["turn"]
            def rejected(self,uid):owner.host("rejected",{"id":uid})
        bridge=CallerBridge(Source(),lambda *_:"A reply",lambda _:{"allow":False,"topic":"ufo","summary":""})
        session=SimpleNamespace(next_turn=0,program=SimpleNamespace(
            hosts=[SimpleNamespace(name="Elias"),SimpleNamespace(name="Grant")]))
        self.assertIsNone(bridge(session,"model"))
        self.assertFalse(self.call("status")["return_pending"])

    def test_other_key_cannot_reject(self):
        self.call("audio",self.wav)
        self.now=8
        self.c.auto.tick()
        turn=self.host("next")["turn"]
        with self.assertRaises(PermissionError):
            self.c.dispatch("/api/host/rejected",self.token,{"id":turn["id"]})
        self.assertTrue(self.call("status")["return_pending"])
