import http.client
import json
from threading import Thread
import unittest

from call_console import Console,Server as Studio
from listener_gateway import Gateway,Server,RateLimits,PilotSessions


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.console=Console(moderator=lambda _:None,transcribe=lambda _:"",host_key="H"*32)
        self.console.review.set_enabled(True)
        self.studio=Studio(self.console,0)
        self.gateway=Gateway("calls.example.test",self.studio.server_port,"P"*32,self.console.invite_key)
        self.server=Server(self.gateway,0)
        for server in (self.studio,self.server):
            thread=Thread(target=server.serve_forever,daemon=True)
            thread.start()
            self.addCleanup(server.server_close)
            self.addCleanup(thread.join,2)
            self.addCleanup(server.shutdown)

    def request(self,path,key="",data=None,host="calls.example.test",origin="https://calls.example.test",method="POST"):
        conn=http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=5)
        try:
            conn.request(method,path,json.dumps(data or {}).encode() if method=="POST" else None,
                         {"Host":host,"Origin":origin,"Content-Type":"application/json","Authorization":"Bearer "+key})
            response=conn.getresponse()
            return response.status,response.read()
        finally:
            conn.close()

    def test_listener_assets_and_privileged_paths(self):
        status,page=self.request("/",method="GET")
        self.assertEqual(status,200)
        self.assertNotIn(b"Producer desk",page)
        for route in ("/api/producer/status","/api/host/next","/api/host/committed",
                      "/api/caller/status?x=1","/api/%68ost/next"):
            self.assertEqual(self.request(route,"H"*32)[0],404)

    def test_pilot_admission_and_caller_token(self):
        data=dict(alias="Listener",pitch="A light",adult_confirmed=True,ai_notice=True,
                  recording_consent=True,broadcast_consent=True)
        self.assertEqual(self.request("/api/join","X"*32,data)[0],403)
        status,body=self.request("/api/join","P"*32,data)
        self.assertEqual(status,200)
        token=json.loads(body)["token"]
        studio_token=self.gateway.sessions.resolve(token)
        self.assertIsNotNone(studio_token)
        self.assertNotEqual(token,studio_token)
        self.assertEqual(self.request("/api/caller/status",studio_token)[0],403)
        self.assertEqual(json.loads(self.request("/api/caller/status",token)[1])["state"],"waiting")
        self.assertEqual(self.request("/api/caller/status","P"*32)[0],403)
        self.assertEqual(self.request("/api/caller/hangup",token)[0],200)
        self.assertEqual(self.request("/api/caller/status",token)[0],403)

    def test_origin_and_host(self):
        self.assertEqual(self.request("/api/mode",origin="https://other.test")[0],403)
        self.assertEqual(self.request("/api/mode",host="other.test")[0],403)

    def test_rate_limits(self):
        now=[0]
        rates=RateLimits(lambda:now[0])
        for _ in range(6):
            self.assertTrue(rates.allow("/api/caller/audio","A"*32))
        self.assertFalse(rates.allow("/api/caller/audio","A"*32))
        self.assertTrue(rates.allow("/api/caller/audio","B"*32))
        now[0]=60
        self.assertTrue(rates.allow("/api/caller/audio","A"*32))

    def test_manual_upstream_refused(self):
        self.console.auto=None
        status,_=self.request("/api/join","P"*32,{})
        self.assertEqual(status,503)

    def test_unknown_tokens_do_not_allocate_rate_buckets(self):
        for i in range(8):
            self.assertEqual(self.request("/api/caller/status",("Z"*32)+str(i))[0],403)
        self.assertEqual(self.gateway.rates.buckets,{})

    def test_ephemeral_public_token_expiry(self):
        now=[0]
        sessions=PilotSessions(lambda:now[0])
        key=sessions.issue("X"*32)
        self.assertEqual(sessions.resolve(key),"X"*32)
        now[0]=900
        self.assertIsNone(sessions.resolve(key))

    def test_token_revocation(self):
        sessions=PilotSessions()
        key=sessions.issue("X"*32)
        sessions.revoke(key)
        self.assertIsNone(sessions.resolve(key))
