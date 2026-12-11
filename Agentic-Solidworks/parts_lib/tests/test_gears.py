"""Engranes de involuta (sin SolidWorks)."""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import gears, verify  # noqa: E402


class GearTests(unittest.TestCase):
    def test_involute_outline_geometry(self):
        for z, m in ((17, 0.5), (41, 1.0), (90, 0.5)):
            pts, r = gears.involute_outline(z, m)
            rad = [math.hypot(x, y) for x, y in pts]
            self.assertAlmostEqual(max(rad), m * (z + 2) / 2, delta=1e-6)        # punta = m(z+2)/2
            self.assertAlmostEqual(min(rad), m * (z - 2.5) / 2, delta=1e-6)      # raiz = m(z-2.5)/2
            self.assertAlmostEqual(r["r_base"], m * z / 2 * math.cos(math.radians(20)), delta=1e-9)

    def test_tooth_thickness_at_pitch_is_half_pitch(self):
        z, m = 30, 1.0
        pts, r = gears.involute_outline(z, m, pts_flank=200)
        # puntos cercanos al radio primitivo del diente 0 (angulo ~0): espesor angular = pi/z
        near = [math.atan2(y, x) for x, y in pts if abs(math.hypot(x, y) - r["r_pitch"]) < 0.01 and abs(math.atan2(y, x)) < math.pi / z]
        self.assertAlmostEqual(max(near) - min(near), math.pi / z, delta=0.01)

    def test_helical_and_webbed_are_single_valid_solids(self):
        for spec in (gears.GearSpec(z=20, m=1, face_width=6, helix_deg=20, hand="left", bore=4),
                     gears.GearSpec(z=36, m=1, face_width=6, bore=4, hub_d=10, hub_len=8, rim_thk=2, web_thk=1.5, ribs=6, rib_w=2,
                                    inner_ring_d=22, windows=3, window_r=9, window_size=(3, 3))):
            p = gears.gear(spec)
            r = verify.check(p)
            self.assertTrue(r["ok"], r)
            self.assertAlmostEqual(p.meta["d_tip"], spec.m * (spec.z + 2), delta=1e-6)
        self.assertEqual(gears.gear(gears.GearSpec(z=20, m=1, face_width=6, helix_deg=20, hand="left")).meta["tooth_type"], "helical")

    def test_web_removes_material(self):
        solid = gears.gear(gears.GearSpec(z=36, m=1, face_width=6, bore=4)).solid().Volume()
        webbed = gears.gear(gears.GearSpec(z=36, m=1, face_width=6, bore=4, hub_d=10, rim_thk=2, web_thk=1.5, ribs=6, rib_w=2)).solid().Volume()
        self.assertLess(webbed, solid * 0.75)


if __name__ == "__main__":
    unittest.main()
