import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from visual.material_manifest import load_materials


class MaterialManifestTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.path=self.root/"materials.json"
        self.image=self.root/"map.png"
        self.image.write_bytes(b"fixture only")
        spec={"path":"map.png","sha256":hashlib.sha256(b"fixture only").hexdigest()}
        self.entry={"slot":"desk_walnut","source":"fixture","license":"CC0",
                    "credit":"test","commercial_use_reviewed":True,"tile_m":.5,
                    "maps":{"base_color":dict(spec),"roughness":dict(spec)}}

    def load(self,entries=None):
        self.path.write_text(json.dumps({"schema":1,"materials":entries if entries is not None else [self.entry]}),encoding="utf-8")
        return load_materials(self.path)

    def test_valid(self):
        self.assertEqual(self.load()["desk_walnut"]["maps"]["base_color"],self.image.resolve())

    def test_modified_file(self):
        self.image.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.load()

    def test_missing_review(self):
        self.entry["commercial_use_reviewed"]=False
        with self.assertRaises(ValueError):
            self.load()

    def test_duplicate_slot(self):
        with self.assertRaises(ValueError):
            self.load([self.entry,self.entry])

    def test_absolute_path(self):
        self.entry["maps"]["roughness"]["path"]=str(self.image)
        with self.assertRaises(ValueError):
            self.load()

    def test_invalid_scale(self):
        self.entry["tile_m"]=0
        with self.assertRaises(ValueError):
            self.load()

    def test_normal_convention(self):
        self.entry["maps"]["normal"]=dict(self.entry["maps"]["roughness"])
        with self.assertRaises(ValueError):
            self.load()
