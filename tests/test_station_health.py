from datetime import datetime,timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from station_health import collect,parse_gpu,publish,read


def obs_fixture():
    return dict(streaming=True,reconnecting=False,recording=False,fps=30.0,
                render_skipped=2,output_skipped=0,stream_duration_ms=60000,
                stream_bytes=1000,stream_skipped=0,stream_frames=1800)


class StationHealthTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"station.json"

    def test_gpu_parse(self):
        self.assertEqual(parse_gpu("0, 55, 92, 8000, 12288\n")[0]["memory_used_mib"],8000)
        for bad in ("0, 55, 101, 0, 10","0, 55, 2, 20, 10","0, N/A, 2, 1, 10",""):
            with self.assertRaises(ValueError):parse_gpu(bad)

    def test_independent_failure_and_no_error_leak(self):
        def fail():raise RuntimeError("private password")
        d=collect(lambda:parse_gpu("0,55,20,1000,12288"),fail)
        self.assertEqual(d["gpu"]["state"],"ok")
        self.assertEqual(d["obs"],{"state":"unavailable","value":None})
        self.assertNotIn("private password",json.dumps(d))

    def test_publish_stale_and_replace(self):
        d=collect(obs=obs_fixture)
        publish(self.path,d)
        self.assertTrue(read(self.path)["obs"]["value"]["streaming"])
        now=datetime.fromisoformat(d["updated_at"])+timedelta(seconds=31)
        self.assertTrue(read(self.path,now=now)["stale"])
        publish(self.path,collect())
        self.assertEqual(read(self.path)["obs"]["state"],"not_configured")

    def test_unknown_fields_not_forwarded(self):
        d=collect(obs=obs_fixture)
        d["obs"]["value"]["stream_key"]="secret"
        self.path.write_text(json.dumps(d))
        self.assertIsNone(read(self.path))
        with self.assertRaises(ValueError):publish(self.path,collect())

    def test_invalid_obs(self):
        self.assertEqual(collect(obs=lambda:{**obs_fixture(),"fps":float("nan")})["obs"]["state"],"unavailable")

    def test_fractional_temperature_roundtrip(self):
        d=collect(gpu=lambda:parse_gpu("0,50.34,92,10342,12288"))
        self.assertEqual(d["gpu"]["state"],"ok")
        publish(self.path,d)
        self.assertEqual(read(self.path)["gpu"]["value"][0]["temperature_c"],50.34)

    def test_invalid_fractional_temperature(self):
        for value in ("nan","inf","-0.1","150.01","N/A",""):
            with self.subTest(value=value),self.assertRaises(ValueError):
                parse_gpu(f"0,{value},92,1000,12288")

    def test_other_gpu_fields_remain_integral(self):
        for row in ("0.1,50.34,92,1000,12288","0,50.34,92.5,1000,12288","0,50.34,92,1000.5,12288"):
            with self.assertRaises(ValueError):parse_gpu(row)
