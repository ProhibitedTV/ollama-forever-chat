import unittest
from visual.framing_checks import classify,required_shots,summarize


class FramingTests(unittest.TestCase):
    def test_projection(self):
        self.assertEqual(classify(.5,.5,3),"inside_safe_area")
        self.assertEqual(classify(.01,.5,3),"near_edge")
        self.assertEqual(classify(1.1,.5,3),"outside_frame")
        self.assertEqual(classify(.5,.5,-1),"behind_camera")

    def test_nonfinite(self):
        with self.assertRaises(ValueError):
            classify(float("nan"),.5,1)

    def test_other_host_closeup_not_required(self):
        row={"camera":"CAM_GRANT","host":"elias","frame":1,
             "framing":"outside_frame","external_occluder":"desk"}
        self.assertEqual(summarize([row]),[])

    def test_required_shot_flags_microphone(self):
        row={"camera":"CAM_ELIAS","host":"elias","frame":8,
             "framing":"inside_safe_area","external_occluder":"Microphone"}
        self.assertEqual(summarize([row])[0]["object"],"Microphone")

    def test_required_shot_edge(self):
        row={"camera":"CAM_WIDE","host":"grant","frame":2,
             "framing":"near_edge","external_occluder":None}
        self.assertEqual(summarize([row])[0]["issue"],"near_edge")
