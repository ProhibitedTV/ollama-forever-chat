import http.client
import json
from threading import Thread
import unittest

from voicemail import Mailbox,Server as Studio
from listener_gateway import Gateway,Server
from test_autonomous_calls import audio,allow


class MailboxGatewayTests(unittest.TestCase):
    def setUp(self):
        self.box=Mailbox(allow,lambda _:"A light","I"*32,"H"*32)
        self.studio=Studio(self.box,0)
        self.gateway=Gateway("calls.example.test",self.studio.server_port,"P"*32,"I"*32,voicemail=True)
        self.server=Server(self.gateway,0)
        for server in (self.studio,self.server):
            thread=Thread(target=server.serve_forever,daemon=True);thread.start()
            self.addCleanup(server.server_close)
            self.addCleanup(thread.join,2)
            self.addCleanup(server.shutdown)

    def req(self,path,key="",data=None,method="POST"):
        c=http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=5)
        raw=isinstance(data,bytes)
        try:
            c.request(method,path,data if raw else json.dumps(data or {}).encode() if method=="POST" else None,
                      {"Host":"calls.example.test","Origin":"https://calls.example.test",
                       "Authorization":"Bearer "+key,"Content-Type":"audio/wav" if raw else "application/json"})
            r=c.getresponse();return r.status,r.read()
        finally:c.close()

    def test_gateway_message_and_retry(self):
        self.assertIn(b"Leave a paranormal story",self.req("/",method="GET")[1])
        consent=dict(adult_confirmed=True,ai_notice=True,recording_consent=True,broadcast_consent=True)
        status,body=self.req("/api/join","P"*32,consent)
        self.assertEqual(status,200)
        token=json.loads(body)["token"]
        for _ in range(2):
            self.assertEqual(self.req("/api/caller/audio",token,audio())[0],200)
        self.assertEqual(self.box.stats["received"],1)
        self.box.tick()
        self.assertEqual(self.box.stats["approved"],1)
        for route in ("/api/host/next","/api/caller/return","/api/caller/status","/api/caller/hangup"):
            self.assertEqual(self.req(route,token)[0],404)

    def test_mode_mismatch_fails_closed(self):
        self.gateway.voicemail=False
        self.assertEqual(self.req("/api/join","P"*32,{})[0],503)
