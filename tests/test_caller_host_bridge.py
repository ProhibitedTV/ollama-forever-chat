from types import SimpleNamespace
import unittest
from caller_host_bridge import CallerBridge
from durable_chat import run_session


def session(number=0):
    return SimpleNamespace(next_turn=number,model_a="a",model_b="b",
        program=SimpleNamespace(hosts=[SimpleNamespace(name="Elias"),SimpleNamespace(name="Grant")]))


def source():
    return {"id":"turn1","topic":"ufo","summary":"A listener saw a strange light."}


def allow(_):
    return {"allow":True,"topic":"ufo","summary":"A listener saw a light."}


class BridgeTests(unittest.TestCase):
    def test_screened_reply_and_spacing(self):
        seen=[]
        def reply(model,host,summary,topic):
            seen.append((model,host,summary,topic))
            return "That is an interesting report. Did the light move?"
        bridge=CallerBridge(source,reply,allow)
        self.assertIsNotNone(bridge(session(),"a"))
        self.assertIsNone(bridge(session(1),"b"))
        self.assertIsNotNone(bridge(session(3),"b"))
        self.assertEqual(seen[1][1],"Grant")
        self.assertEqual(bridge.stats["accepted"],2)

    def test_empty_poll_does_not_delay_ready_caller(self):
        turns=iter([None,source()])
        bridge=CallerBridge(lambda:next(turns),lambda *_:"What did you see?",allow)
        self.assertIsNone(bridge(session(),"a"))
        self.assertIsNotNone(bridge(session(1),"b"))

    def test_bad_envelope_and_outage(self):
        for get in (lambda:{"id":"x","topic":"ufo","summary":"A light","alias":"name"},
                    lambda:{"id":"x","topic":"ufo","summary":"Call 555-123-4567"}):
            bridge=CallerBridge(get,lambda *_:"reply",allow)
            self.assertIsNone(bridge(session(),"a"))
        def fail():raise TimeoutError()
        self.assertIsNone(CallerBridge(fail,lambda *_:"reply",allow)(session(),"a"))

    def test_rejected_reply(self):
        bridge=CallerBridge(source,lambda *_:"A light",
            lambda _:{"allow":False,"topic":"ufo","summary":""})
        self.assertIsNone(bridge(session(),"a"))

    def test_no_program_skips(self):
        s=session()
        s.program=None
        self.assertIsNone(CallerBridge(source,lambda *_:"reply",allow)(s,"a"))

    def test_durable_boundary(self):
        class Store:
            def __init__(self):self.lines=[]
            def snapshot(self,_):
                return session(len(self.lines)),[]
            def append(self,_,number,text):
                self.lines.append(text)
                return SimpleNamespace(number=number,text=text)
        store=Store()
        output=[]
        def normal(*_):raise AssertionError("Unexpected ordinary generation")
        bridge=CallerBridge(source,lambda *_:"What did the light look like?",allow)
        run_session(store,"s",normal,output.append,max_turns=1,caller_reply=bridge)
        self.assertEqual(store.lines,["What did the light look like?"])
        self.assertEqual(output[0].number,0)

    def test_no_call_ordinary_generation(self):
        class Store:
            def snapshot(self,_):
                return SimpleNamespace(next_turn=0,model_a="a",model_b="b",
                    program=None,seed="topic"),[]
            def append(self,_,number,text):
                return text
        output=[]
        run_session(Store(),"s",lambda *_:"Regular show",output.append,max_turns=1,
                    caller_reply=lambda *_:None)
        self.assertEqual(output,["Regular show"])
