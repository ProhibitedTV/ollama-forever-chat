import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from programming import Program,Host
from session_store import SessionStore
from durable_chat import run_session
from speaker_guard import single_speaker,SpeakerViolation
from service import serve,Health
from caller_host_bridge import CallerBridge


HOSTS=("Elias Vale","Grant Mercer")


class SpeakerTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.store=SessionStore(Path(tmp.name)/"db")
        self.session=self.store.create("a","b","topic",Program(
            (Host(HOSTS[0],"Curious"),Host(HOSTS[1],"Skeptical")),("mystery",),4)).id

    def test_plain_speech_and_direct_address(self):
        for text,expected in [
            ("Grant, what do you think?","Grant, what do you think?"),
            ("**Elias Vale:** A strange light.","A strange light."),
            ("Elias: A strange light.","A strange light."),
            ("We heard a report: a light above a ridge.","We heard a report: a light above a ridge.")]:
            with self.subTest(text=text):self.assertEqual(single_speaker(text,HOSTS,0),expected)

    def test_multispeaker_format_variants(self):
        for text in [
            "Elias: A light.\nGrant: Could be a plane.",
            "A light. **Grant Mercer:** Could be a plane.",
            "A light.\n**Grant**: Could be a plane.",
            "A light. Grant — Could be a plane.",
            "A light.\n**Grant (laughing):** A plane.",
            "A light.\n**Grant**\nA plane.",
            "A light.\n[Grant]: Could be a plane.",
            "A light.\nGrant Mercer\nCould be a plane.",
            "A light. Ｇｒａｎｔ： Could be a plane.",
            "A light. Host B: Could be a plane.",
            "A light. Agent B: Could be a plane.",
            "Grant: The wrong voice",
            "A light.\nElias: Another scripted line.",
            "A light. <|assistant|> Another speaker",
            '{"Elias":"A light","Grant":"A plane"}',
            "A light.\n[Grant Mercer]\nA plane."]:
            with self.subTest(text=text),self.assertRaises(SpeakerViolation):
                single_speaker(text,HOSTS,0)

    def test_retry_same_host_and_no_bad_history(self):
        calls=[]
        replies=iter(["A light. Grant: A plane.","Elias: Could it be a meteor?","Grant: Let's check the timing."])
        def generate(model,messages):
            calls.append((model,messages))
            return next(replies)
        emitted=[]
        run_session(self.store,self.session,generate,emitted.append,max_turns=2)
        self.assertEqual([m for m,_ in calls],["a","a","b"])
        self.assertEqual([x.text for x in emitted],["Could it be a meteor?","Let's check the timing."])
        self.assertNotIn("A plane.",str(calls[1][1]))
        self.assertEqual(self.store.snapshot(self.session)[0].next_turn,2)

    def test_exhausted_retry_is_supervisor_recoverable(self):
        health=Health(self.store.path.parent/"health.json",self.session)
        calls=[];emitted=[]
        def generate(*args):
            calls.append(1)
            return "Grant: wrong speaker"
        self.assertEqual(serve(self.store,self.session,health,emitted.append,generate=generate,max_turns=1),75)
        self.assertEqual(len(calls),2)
        self.assertEqual(emitted,[])
        self.assertEqual(self.store.snapshot(self.session)[0].next_turn,0)

    def test_store_rejects_bypass(self):
        with self.assertRaises(SpeakerViolation):
            self.store.append(self.session,0,"Elias speaks. Grant: A different reply")
        self.assertEqual(self.store.snapshot(self.session)[0].next_turn,0)

    def test_invalid_mailbox_reply_falls_back(self):
        source=lambda:{"id":"x","topic":"ufo","summary":"A listener saw a light."}
        allow=lambda _:{"allow":True,"topic":"ufo","summary":"A listener saw a light."}
        bridge=CallerBridge(source,lambda *_:"A light. Grant: A plane.",allow,voicemail=True)
        emitted=[]
        run_session(self.store,self.session,lambda *_:"Let's explore the mystery.",emitted.append,max_turns=1,caller_reply=bridge)
        self.assertEqual(emitted[0].text,"Let's explore the mystery.")
        self.assertIsNone(bridge.pending)
