"""Off-air integration: real HTTP/SQLite/TTS spool, synthetic inference only."""
import http.client
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
import wave

from audio_mastering import SAMPLE_RATE,mastered_backend
from audio_spool import AudioProfile,AudioSpool
from audio_worker import follow
from call_console import Console,Server
from caller_host_bridge import CallerBridge,CallerSource
from caller_waiting_room import WaitingRoom
from programming import Program
from session_store import SessionStore
from durable_chat import run_session
from test_audio_worker import fake


def allow(_):
    return {"allow":True,"topic":"ufo","summary":"A listener reports an unusual light."}


class OffAirCallRehearsal(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        self.store=SessionStore(root/"show.sqlite")
        program=Program.from_json((Path(__file__).resolve().parents[1]/"examples"/"night-signal.json").read_text())
        self.session=self.store.create("model-a","model-b","fallback",program)
        self.spool=AudioSpool(root/"queue",self.session.id,AudioProfile("fixture","Ryan","Aiden"))
        self.now=0
        self.key="H"*32
        self.console=Console(WaitingRoom(clock=lambda:self.now),moderator=allow,
            transcribe=lambda _:"I saw an unusual light.",host_key=self.key,
            return_queue=self.spool.directory,return_session=self.session.id)
        self.console.review.set_enabled(True)
        self.server=Server(self.console,0)
        self.thread=Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.thread.join,2)
        self.addCleanup(self.server.shutdown)
        self.source=CallerSource(self.key,self.server.server_port)
        self.origin=f"http://127.0.0.1:{self.server.server_port}"
        self.events=[]
        self.voice=[]
        out=io.BytesIO()
        with wave.open(out,"wb") as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(SAMPLE_RATE)
            w.writeframes(b"\x01\x00"*2400)
        self.fixture=out.getvalue()

    def post(self,path,key,data=None):
        conn=http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=3)
        raw=isinstance(data,bytes)
        try:
            conn.request("POST","/api/"+path, data if raw else json.dumps(data or {}).encode(),
                {"Authorization":"Bearer "+key,"Origin":self.origin,
                 "Content-Type":"audio/wav" if raw else "application/json"})
            response=conn.getresponse()
            body=response.read()
            return response.status, body if response.getheader("Content-Type")=="audio/wav" else json.loads(body)
        finally:
            conn.close()

    def join(self):
        status,result=self.post("join",self.console.invite_key,{
            "alias":"Fixture","pitch":"Unusual light","adult_confirmed":True,
            "ai_notice":True,"recording_consent":True,"broadcast_consent":True})
        self.assertEqual(status,200)
        return result["token"]

    def prepare(self,token):
        self.console.auto.tick()
        self.assertEqual(self.post("caller/status",token)[1]["state"],"active")
        self.assertEqual(self.post("caller/audio",token,self.fixture)[0],200)
        self.now+=8
        self.console.auto.tick()
        self.assertTrue(self.post("caller/status",token)[1]["host_pending"])

    def synth(self,text,voice,output):
        self.voice.append(voice)
        fake(text,voice,output)

    def test_two_way_http_and_durable_audio(self):
        first=self.join()
        second=self.join()
        self.prepare(first)
        seen=[]
        def reply(model,host,summary,topic):
            seen.append((model,host,topic))
            return "What did the light look like?"
        bridge=CallerBridge(self.source,reply,allow)
        run_session(self.store,self.session.id,lambda *_:"Regular programming.",
                    self.events.append,max_turns=1,caller_reply=bridge)
        self.assertEqual(seen,[("model-a","Elias Vale","ufo")])
        self.assertEqual(self.post("caller/return",first),(200,{"ready":False}))
        follow(self.store,self.session.id,self.spool,mastered_backend(self.synth),
               lambda _:None,max_turns=1)
        self.assertEqual(self.post("caller/return",second),(200,{"ready":False}))
        status,wav=self.post("caller/return",first)
        self.assertEqual(status,200)
        self.assertEqual(wav,(self.spool.directory/"000000000000-A.wav").read_bytes())
        self.assertEqual(self.post("caller/return",first),(200,{"ready":False}))
        self.assertEqual(self.voice,["Ryan"])
        self.assertEqual(self.post("caller/hangup",first)[0],200)
        self.assertEqual(self.post("caller/return",first)[0],403)
        # Regular show resumes; no caller response may be replayed.
        run_session(self.store,self.session.id,lambda *_:"Regular programming.",
                    self.events.append,max_turns=1,caller_reply=bridge)
        self.assertEqual([t.number for t in self.events],[0,1])
        self.assertEqual(self.events[1].text,"Regular programming.")

    def test_rejected_reply_falls_back_without_receipt(self):
        token=self.join()
        self.prepare(token)
        bridge=CallerBridge(self.source,lambda *_:"Rejected reply",
                            lambda _:{"allow":False,"topic":"ufo","summary":""})
        run_session(self.store,self.session.id,lambda *_:"Regular programming.",
                    self.events.append,max_turns=1,caller_reply=bridge)
        self.assertEqual(self.events[0].text,"Regular programming.")
        self.assertFalse(self.post("caller/status",token)[1]["return_pending"])
        self.assertEqual(self.post("caller/return",token),(200,{"ready":False}))
        self.assertEqual(self.post("caller/audio",token,self.fixture)[0],200)
