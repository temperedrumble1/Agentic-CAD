"""Pruebas de la biblioteca de piezas (CadQuery, sin SolidWorks).  python -m unittest discover -s parts_lib/tests"""
import math
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import lib, specs, verify  # noqa: E402


class PartsTests(unittest.TestCase):
    def test_all_catalog_single_valid_solid(self):
        for name, fn in lib.CATALOG.items():
            r = verify.check(fn())
            self.assertTrue(r["ok"], (name, r["errors"]))

    def test_washer_volume_exact(self):
        for size, t in specs.METRIC.items():
            exp = verify.ring_area(t["w_d2"], t["w_d1"]) * t["w_h"]
            self.assertTrue(verify.check(lib.washer(size), expect_volume=exp, vol_tol=1e-4)["ok"], size)

    def test_bolt_nut_dimensions_from_sheet(self):
        for size, t in specs.METRIC.items():
            b = lib.hex_bolt(size, 50)
            bb = b.solid().BoundingBox()
            self.assertAlmostEqual(bb.zlen, 50 + t["k"], delta=0.05)           # largo total = L + k
            self.assertAlmostEqual(min(bb.xlen, bb.ylen), t["s"], delta=0.05)  # entre caras = s
            n = lib.hex_nut(size).solid().BoundingBox()
            self.assertAlmostEqual(n.zlen, t["m"], delta=0.05)
            self.assertAlmostEqual(min(n.xlen, n.ylen), t["s"], delta=0.05)

    def test_bolt_has_chamfer_and_thread(self):
        plain = lib.hex_bolt("M10", 40, rings=False)
        threaded = lib.hex_bolt("M10", 40)
        self.assertGreater(len(threaded.solid().Faces()), len(plain.solid().Faces()) + 10)
        s = specs.METRIC["M10"]
        prism = (s["s"] / math.cos(math.radians(30))) ** 2 * 3 * math.sqrt(3) / 8 * s["k"]  # hexagono con aristas vivas
        head_only = lib._chamfered_hex(s["s"], s["k"]).val().Volume()
        self.assertLess(head_only, prism * 0.995)                                          # el chaflan quita material

    def test_flange_matches_b165(self):
        for nps, f in specs.B165_150.items():
            p = lib.flange_wn(nps)
            bb = p.solid().BoundingBox()
            self.assertAlmostEqual(max(bb.xlen, bb.ylen), f["od"], delta=0.05)
            self.assertAlmostEqual(bb.zlen, f["len"] + specs.RF_HEIGHT, delta=0.05)
            n_cyl = sum(1 for fc in p.solid().Faces() if fc.geomType() == "CYLINDER" and abs(fc.BoundingBox().xlen - f["hole"]) < 0.05)
            self.assertEqual(n_cyl, f["n"], nps)

    def test_valve_face_to_face_and_ports(self):
        for nps, g in specs.GATE_VALVE.items():
            v = lib.gate_valve(nps)
            bb = v.solid().BoundingBox()
            self.assertGreaterEqual(bb.xlen, g["f2f"] - 0.01)
            self.assertAlmostEqual(v.meta["ports"]["outlet"][0] - v.meta["ports"]["inlet"][0], g["f2f"])
            self.assertGreater(bb.zlen, g["stem_h"])                 # vastago + volante presentes
            self.assertGreaterEqual(bb.ylen, g["wheel_d"] - 0.01)    # volante de radios

    def test_step_roundtrip_single_solid(self):
        with tempfile.TemporaryDirectory() as d:
            for p in (lib.hex_bolt(), lib.flange_wn("2"), lib.gate_valve("2")):
                r = verify.step_roundtrip(p, Path(d) / (p.name + ".step"))
                self.assertEqual(r["solids_back"], 1, p.name)
                self.assertAlmostEqual(r["volume_back"], p.solid().Volume(), delta=p.solid().Volume() * 1e-3)

    def test_specs_marked_unverified(self):
        self.assertFalse(lib.flange_wn("2").meta["verified"])
        self.assertTrue(lib.gate_valve("2").meta["assumed"])


if __name__ == "__main__":
    unittest.main()
