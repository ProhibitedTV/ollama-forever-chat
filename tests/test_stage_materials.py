from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from visual.stage_materials import stage
from visual.material_manifest import load_materials


class StageMaterialsTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        color=self.root/"color.png"
        rough=self.root/"rough.jpg"
        color.write_bytes(b"color fixture")
        rough.write_bytes(b"rough fixture")
        self.selection={"desk_walnut":{"maps":{"base_color":str(color),"roughness":str(rough)}}}
        self.output=self.root/"staged"

    def test_stage_and_validate(self):
        manifest=stage(self.selection,self.output,reviewed=True)
        entry=load_materials(manifest)["desk_walnut"]
        self.assertEqual(entry["maps"]["base_color"].read_bytes(),b"color fixture")
        self.assertEqual(entry["license"],"CC0-1.0")
        self.assertTrue(entry["commercial_use_reviewed"])

    def test_no_implicit_review(self):
        with self.assertRaises(ValueError):
            stage(self.selection,self.output)
        self.assertFalse(self.output.exists())

    def test_no_overwrite(self):
        self.output.mkdir()
        sentinel=self.output/"keep"
        sentinel.write_text("keep")
        with self.assertRaises(FileExistsError):
            stage(self.selection,self.output,reviewed=True)
        self.assertEqual(sentinel.read_text(),"keep")

    def test_unknown_slot(self):
        with self.assertRaises(ValueError):
            stage({"unknown":self.selection["desk_walnut"]},self.output,reviewed=True)
        self.assertFalse(self.output.exists())

    def test_no_duplicate_role_source(self):
        self.selection["desk_walnut"]["maps"]["roughness"]=self.selection["desk_walnut"]["maps"]["base_color"]
        with self.assertRaises(ValueError):
            stage(self.selection,self.output,reviewed=True)
        self.assertFalse(self.output.exists())

    def test_bad_normal_convention(self):
        self.selection["desk_walnut"]["maps"]["normal"]=str(self.root/"normal.png")
        self.selection["desk_walnut"]["normal_convention"]="DirectX"
        with self.assertRaises(ValueError):
            stage(self.selection,self.output,reviewed=True)
        self.assertFalse(self.output.exists())
