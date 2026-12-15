import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from station_supervisor import Child,Spec,load_config,publish,read


class Fake:
    def __init__(self):self.code=None
    def poll(self):return self.code


class SupervisorTests(unittest.TestCase):
    def setUp(self):
        self.children=[]
    def launch(self,spec):
        p=Fake()
        self.children.append(p)
        return p

    def test_temporary_failure_backoff_and_limit(self):
        c=Child(Spec("hosts",(),1))
        c.tick(0,self.launch)
        self.children[-1].code=75
        c.tick(1,self.launch)
        self.assertEqual(c.state,"backoff")
        c.tick(2,self.launch)
        self.assertEqual(len(self.children),1)
        c.tick(3,self.launch)
        self.assertEqual(c.restarts,1)
        self.children[-1].code=75
        c.tick(4,self.launch)
        self.assertEqual(c.state,"exhausted")

    def test_clean_and_permanent_exit_not_restarted(self):
        for code,state in ((0,"stopped"),(1,"failed")):
            c=Child(Spec("hosts",()))
            c.tick(0,self.launch)
            c.process.code=code
            c.tick(1,self.launch)
            c.tick(100,self.launch)
            self.assertEqual(c.state,state)

    def test_sustained_run_resets_budget(self):
        c=Child(Spec("callers",(),1))
        c.tick(0,self.launch)
        c.process.code=75
        c.tick(1,self.launch)
        c.tick(3,self.launch)
        c.tick(604,self.launch)
        self.assertEqual(c.failures,0)
        c.process.code=75
        c.tick(605,self.launch)
        self.assertEqual(c.state,"backoff")

    def test_independent_processes_and_report(self):
        with TemporaryDirectory() as root:
            a,b=Child(Spec("hosts",())),Child(Spec("tts",()))
            a.tick(0,self.launch);b.tick(0,self.launch)
            b.process.code=1
            b.tick(1,self.launch)
            path=Path(root)/"health.json"
            publish(path,[a,b],1)
            d=read(path)
            self.assertEqual([s["state"] for s in d["services"]],["running","backoff"])
            self.assertNotIn("args",json.dumps(d))

    def test_config_rejects_unknown_roles_and_manual_callers(self):
        with TemporaryDirectory() as root:
            path=Path(root)/"config.json"
            for role in ("obs","callers"):
                path.write_text(json.dumps({"services":[{"role":role,"args":[]}]}))
                with self.assertRaises(ValueError):load_config(path)
            path.write_text(json.dumps({"services":[{"role":"callers","args":["--autonomous"]}]}))
            self.assertEqual(load_config(path)[0].role,"callers")
