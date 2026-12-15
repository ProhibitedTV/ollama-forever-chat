from types import SimpleNamespace
import unittest

from visual.cycles_device import configure, valid_evidence


class CyclesDeviceTests(unittest.TestCase):
    def test_gpu_only(self):
        devices=[SimpleNamespace(type="CPU",name="CPU",use=True),
                 SimpleNamespace(type="OPTIX",name="RTX 3060",use=False)]
        pref=SimpleNamespace(devices=devices,refresh_devices=lambda:None)
        scene=SimpleNamespace(cycles=SimpleNamespace(device="CPU"))
        report=configure(scene,pref,"OPTIX")
        self.assertEqual(scene.cycles.device,"GPU")
        self.assertFalse(devices[0].use)
        self.assertTrue(devices[1].use)
        self.assertTrue(valid_evidence(report,"OPTIX"))

    def test_no_gpu_fails(self):
        pref=SimpleNamespace(devices=[],refresh_devices=lambda:None)
        scene=SimpleNamespace(cycles=SimpleNamespace(device="CPU"))
        with self.assertRaises(RuntimeError):
            configure(scene,pref,"CUDA")
        self.assertEqual(scene.cycles.device,"CPU")

    def test_empty_gpu_evidence_rejected(self):
        self.assertFalse(valid_evidence({"backend":"OPTIX","devices":[]},"OPTIX"))
