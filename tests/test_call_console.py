import http.client
import json
from threading import Thread
import unittest
import io
import wave

from call_console import Console,Server


class ConsoleTests(unittest.TestCase):
    def setUp(self):
        self.console=Console()
        self.server=Server(self.console,0)
        self.thread=Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.thread.join,2)
        self.addCleanup(self.server.shutdown)
        self.origin=f"http://127.0.0.1:{self.server.server_port}"

    def post(self,path,key="",data=None,origin=None,host=None):
        conn=http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=5)
        body=json.dumps(data or {}).encode() if not isinstance(data,bytes) else data
        headers={"Origin":origin or self.origin,"Authorization":"Bearer "+key,
                 "Content-Type":"audio/wav" if isinstance(data,bytes) else "application/json"}
        if host:headers["Host"]=host
        try:
            conn.request("POST","/api/"+path,body,headers)
            r=conn.getresponse()
            raw=r.read()
            return r.status,raw if r.getheader("Content-Type")=="audio/wav" else json.loads(raw)
        finally:
            conn.close()

    def producer(self,action,data=None):
        return self.post("producer/"+action,self.console.producer_key,data)

    def admit(self):
        self.producer("enable",{"enabled":True})
        status,joined=self.post("join",self.console.invite_key,{
            "alias":"Test","pitch":"Test call","adult_confirmed":True,"ai_notice":True,
            "recording_consent":True,"broadcast_consent":True})
        self.assertEqual(status,200)
        cid=self.producer("status")[1]["calls"][0]["id"]
        self.producer("screen",{"id":cid,"approved":True})
        self.producer("accept")
        return joined["token"],cid

    def test_private_flow(self):
        token,cid=self.admit()
        self.assertEqual(self.post("caller/status",token)[1]["state"],"active")
        out=io.BytesIO()
        with wave.open(out,"wb") as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000);w.writeframes(b"\0\0"*2400)
        self.assertEqual(self.post("caller/audio",token,out.getvalue())[0],200)
        clip=self.producer("status")[1]["clip"]
        identity={k:clip[k] for k in ("id","sha256")}
        self.assertEqual(self.producer("preview",identity)[1],out.getvalue())
        self.assertEqual(self.producer("take",identity)[0],400)
        self.assertEqual(self.producer("decide",{**identity,"approved":True})[0],200)
        self.assertEqual(self.producer("take",identity)[0],400)
        self.assertEqual(self.post("caller/hangup",token)[0],200)
        self.assertEqual(self.post("caller/status",token)[0],403)
        self.assertIsNone(self.producer("status")[1]["clip"])

    def test_roles_and_origins(self):
        token,cid=self.admit()
        for key in (token,cid,self.console.invite_key,"bad"):
            self.assertEqual(self.post("producer/status",key)[0],403)
        self.assertEqual(self.post("caller/status",cid)[0],403)
        self.assertEqual(self.post("producer/status",self.console.producer_key,origin="https://evil.example")[0],403)
        self.assertEqual(self.post("producer/status",self.console.producer_key,host="evil.example")[0],403)
        self.assertEqual(self.post("join","bad")[0],403)

    def test_close_revokes_tokens(self):
        token,_=self.admit()
        self.producer("enable",{"enabled":False})
        self.assertEqual(self.post("caller/status",token)[0],403)
        self.assertEqual(self.producer("status")[1]["calls"],[])

    def test_invalid_wav_and_stale_preview(self):
        token,_=self.admit()
        self.assertEqual(self.post("caller/audio",token,b"bad")[0],400)
        self.assertEqual(self.producer("preview",{"id":"old","sha256":"wrong"})[0],400)


    def test_denied_small_body_never_dispatches(self):
        from unittest.mock import patch
        with patch.object(self.console,"dispatch",side_effect=AssertionError("denied request dispatched")):
            for _ in range(8):
                status,_=self.post("producer/status",self.console.producer_key,
                    data={"padding":"x"*256},origin="https://evil.example")
                self.assertEqual(status,403)
