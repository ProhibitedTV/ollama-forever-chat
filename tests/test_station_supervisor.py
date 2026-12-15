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


    def test_playout_watchdog_requires_own_advancing_heartbeat(self):
        from datetime import datetime,timezone
        from unittest.mock import Mock
        with TemporaryDirectory() as root:
            path=Path(root)/"playout.json"
            c=Child(Spec("playout",(),1,path,4800000))
            p=Mock(pid=123)
            p.poll.return_value=None
            launch=Mock(return_value=p)
            c.tick(0,launch)
            def heartbeat(pid,frames):
                path.write_text(json.dumps(dict(schema="night-signal-playout-health-v1",
                    updated_at=datetime.now(timezone.utc).isoformat(),phase="reserve",
                    producer="preparing",pid=pid,frames=frames,reserve_frames=frames,
                    events=0,underflows=0,retries=0)))
            heartbeat(999,960)
            c.tick(10,launch)
            self.assertEqual(c.last_frames,0)
            heartbeat(123,960)
            c.tick(11,launch)
            self.assertEqual(c.last_frames,960)
            c.tick(30,launch)
            self.assertEqual(c.state,"running")
            c.tick(31,launch)
            self.assertEqual(c.state,"terminating")
            p.terminate.assert_called_once()
            c.tick(36,launch)
            p.kill.assert_called_once()
            self.assertEqual(launch.call_count,1)
            p.poll.return_value=-9
            c.tick(37,launch)
            self.assertEqual(c.state,"backoff")
            self.assertEqual(c.exit_code,75)

    def test_playout_watchdog_startup_grace(self):
        from unittest.mock import Mock
        with TemporaryDirectory() as root:
            c=Child(Spec("playout",(),1,Path(root)/"missing.json",4800000))
            p=Mock(pid=123);p.poll.return_value=None
            c.tick(0,lambda _:p)
            c.tick(119,lambda _:p)
            self.assertEqual(c.state,"running")
            c.tick(120,lambda _:p)
            self.assertEqual(c.state,"terminating")

    def test_playout_requires_bounded_off_air_config(self):
        with TemporaryDirectory() as root:
            path=Path(root)/"config.json"
            health=str(Path(root)/"playout.json")
            args=["--confirm-off-air","--playout-health",health,"--seconds","1800"]
            def write(a):
                path.write_text(json.dumps({"services":[{"role":"playout","args":a}]}))
            write(args)
            self.assertEqual(load_config(path)[0].target_frames,86400000)
            for invalid in (args+["--reference","x.wav"],args[:-1]+["86400"],args[1:]):
                write(invalid)
                with self.assertRaises(ValueError):load_config(path)


    def test_rehearsal_distinguishes_player_restart_from_producer_restart(self):
        from station_supervisor import rehearsal_result
        player,hosts=Child(Spec("playout",())),Child(Spec("hosts",()))
        player.state="stopped";hosts.state="running"
        hosts.restarts=1
        self.assertEqual(rehearsal_result([player,hosts]),0)
        player.restarts=1
        self.assertEqual(rehearsal_result([player,hosts]),1)
        player.restarts=0
        for state in ("starting","backoff","failed","stopped","exhausted","terminating"):
            hosts.state=state
            self.assertEqual(rehearsal_result([player,hosts]),1)

    def test_terminal_snapshot_preserves_nonpassing_reason(self):
        with TemporaryDirectory() as root:
            path=Path(root)/"health.json"
            child=Child(Spec("playout",()))
            child.state="stopped"
            for reason,code in (("completed",0),("degraded",1),("disk_guard",1),("interrupted",130),("supervisor_error",1)):
                publish(path,[child],0,reason=reason)
                self.assertEqual(read(path)["result"],{"reason":reason,"exit_code":code})
            d=json.loads(path.read_text())
            d["result"]["exit_code"]=0
            path.write_text(json.dumps(d))
            self.assertIsNone(read(path))
