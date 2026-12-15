import unittest
from visual.neon_lettering import layout, sign_paths


class NeonLetteringTests(unittest.TestCase):
    def test_sign_inside_backing(self):
        pts=[p for path in sign_paths() for p in path]
        self.assertTrue(all(-1.15<x<1.15 and 2.65<z<2.98 for x,z in pts))

    def test_centered_lettering(self):
        pts=[p for path in layout("NIGHT SIGNAL",.178,2.765) for p in path]
        self.assertAlmostEqual(min(x for x,z in pts),-max(x for x,z in pts))

    def test_invalid_text(self):
        for value in (""," ","?"):
            with self.assertRaises(ValueError):
                layout(value,.1,2.8)

    def test_invalid_height(self):
        for value in (0,-1,float("nan")):
            with self.assertRaises(ValueError):
                layout("THE",value,2.8)
