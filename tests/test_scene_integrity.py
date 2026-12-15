import copy
import unittest

from visual.compare_scene_integrity import compare


class SceneIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.report={"schema":1,"roots":["HOST_ELIAS","HOST_GRANT"],
                     "signatures":{"body":{"shape_keys":["blink"]}},
                     "samples":[{"frame":1}],"frame_range":[1,10],"markers":[],
                     "external_assets":{"missing":[]},
                     "protected_armature_count":2,"protected_mesh_count":2}

    def test_equal(self):
        self.assertEqual(compare(self.report,copy.deepcopy(self.report),require_rigs=True),[])

    def test_changed_shape_keys(self):
        after=copy.deepcopy(self.report)
        after["signatures"]["body"]["shape_keys"]=[]
        self.assertIn("Changed protected signatures",compare(self.report,after))

    def test_missing_texture(self):
        after=copy.deepcopy(self.report)
        after["external_assets"]["missing"]=["image: skin"]
        self.assertTrue(compare(self.report,after))

    def test_empty_anchors_are_not_rigs(self):
        after=copy.deepcopy(self.report)
        after["protected_armature_count"]=0
        self.assertTrue(compare(self.report,after,require_rigs=True))

    def test_missing_field_not_equal(self):
        before=copy.deepcopy(self.report)
        del before["markers"]
        self.assertTrue(compare(before,copy.deepcopy(before)))
