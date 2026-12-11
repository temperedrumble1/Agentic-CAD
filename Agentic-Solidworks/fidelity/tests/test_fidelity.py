"""Pruebas del protocolo foto->CAD (sin SolidWorks). python -m unittest discover -s fidelity/tests"""
import copy
import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "parts_lib"))
import numpy as np   # noqa: E402
import cv2           # noqa: E402
import foto, comparar, ficha, sintetico   # noqa: E402
import gears                              # noqa: E402

FICHA = {
    "pieza": "rueda-prueba",
    "fotos": [{"id": "f1", "archivo": "frente.jpg", "vista": "frente", "escala": {"tipo": "cuadricula", "celda_mm": 5}},
              {"id": "f2", "archivo": "lado.jpg", "vista": "lado", "escala": {"tipo": "cuadricula", "celda_mm": 5}}],
    "rasgos": [
        {"id": "dientes", "tipo": "dientes", "evidencia": [{"foto": "f1", "bbox": [0, 0, 10, 10]}, {"foto": "f2", "bbox": [0, 0, 5, 5]}],
         "valores": {"z": 30, "tooth_type": "spur", "d_tip_mm": 32.0}, "fuente": {"z": "contado_a_mano", "tooth_type": "observado", "d_tip_mm": "medido_calibrador"}},
        {"id": "nervios", "tipo": "nervios", "evidencia": [{"foto": "f1", "bbox": [1, 1, 2, 2]}],
         "valores": {"n": 6}, "fuente": {"n": "contado_a_mano"}},
        {"id": "ventanas", "tipo": "ventanas", "evidencia": [{"foto": "f1", "bbox": [1, 1, 2, 2]}],
         "valores": {"n": 3}, "fuente": {"n": "contado_a_mano"}},
        {"id": "barreno", "tipo": "barreno", "evidencia": [{"foto": "f1", "bbox": [1, 1, 2, 2]}],
         "valores": {"d_mm": 5.0}, "fuente": {"d_mm": "escala_foto"}, "incertidumbre": {"d_mm": 0.3}},
        {"id": "cubo", "tipo": "cubo", "evidencia": [{"foto": "f2", "bbox": [1, 1, 2, 2]}],
         "valores": {"d_mm": 10.0, "largo_mm": 5.0}, "fuente": {"d_mm": "medido_calibrador", "largo_mm": "medido_calibrador"}},
        {"id": "llanta", "tipo": "llanta", "evidencia": [{"foto": "f1", "bbox": [1, 1, 2, 2]}],
         "valores": {"espesor_mm": 2.0}, "fuente": {"espesor_mm": "medido_calibrador"}},
    ]}
SPEC = dict(z=30, m=1.0, face_width=5, bore=5, hub_d=10, hub_len=5, rim_thk=2, web_thk=1.5, ribs=6, rib_w=2.0,
            windows=3, window_r=8.0, window_size=(3.0, 3.0))


class FichaTests(unittest.TestCase):
    def test_valid_ficha(self):
        r = ficha.validar(FICHA)
        self.assertTrue(r["ok"], r)

    def test_counts_cannot_be_assumed(self):
        f = copy.deepcopy(FICHA)
        f["rasgos"][0]["fuente"]["z"] = "estimado_fft"
        self.assertFalse(ficha.validar(f)["ok"])
        f["rasgos"][0]["fuente"]["z"] = "supuesto"
        self.assertFalse(ficha.validar(f)["ok"])

    def test_helical_needs_angle_hand_and_side_view(self):
        f = copy.deepcopy(FICHA)
        f["rasgos"][0]["valores"]["tooth_type"] = "helical"
        self.assertFalse(ficha.validar(f)["ok"])                          # sin angulo ni mano
        f["rasgos"][0]["valores"].update(helix_deg=15, hand="left")
        self.assertTrue(ficha.validar(f)["ok"])
        f["rasgos"][0]["evidencia"] = [{"foto": "f1", "bbox": [0, 0, 1, 1]}]  # solo de frente
        self.assertFalse(ficha.validar(f)["ok"])

    def test_photo_measure_needs_scale_and_uncertainty(self):
        f = copy.deepcopy(FICHA)
        del f["rasgos"][3]["incertidumbre"]
        self.assertFalse(ficha.validar(f)["ok"])
        f = copy.deepcopy(FICHA)
        for ph in f["fotos"]:
            ph["escala"] = {"tipo": "ninguna"}
        self.assertFalse(ficha.validar(f)["ok"])

    def test_traceability_against_cad(self):
        ok = gears.gear(gears.GearSpec(**SPEC)).meta
        ok["d_tip"] = 32.0
        self.assertTrue(ficha.verificar_cad(FICHA, ok)["ok"], ficha.verificar_cad(FICHA, ok))
        bad = dict(ok, z=28)                                               # dientes "estimados"
        self.assertFalse(ficha.verificar_cad(FICHA, bad)["ok"])
        bad = dict(ok, ribs=0)                                             # nervios omitidos
        r = ficha.verificar_cad(FICHA, bad)
        self.assertFalse(r["ok"]); self.assertTrue(any("NO modelado" in e for e in r["errores"]))
        f = copy.deepcopy(FICHA)
        f["rasgos"][0]["valores"].update(tooth_type="helical", helix_deg=15, hand="left")
        self.assertFalse(ficha.verificar_cad(f, ok)["ok"])                 # helicoidal modelado recto
        f2 = copy.deepcopy(FICHA)
        f2["rasgos"] = [r for r in f2["rasgos"] if r["tipo"] != "cubo"]
        r = ficha.verificar_cad(f2, ok)
        self.assertTrue(any("inventado" in e for e in r["errores"]))       # rasgo que la foto no muestra


class PhotoToolTests(unittest.TestCase):
    def test_grid_scale(self):
        img, *_ = sintetico.photo(40, 1.0, 9.0, size=700, part_gray=40)
        g = foto.grid_scale(img, 5.0)
        self.assertLess(abs(g["px_per_mm"] - 9.0) / 9.0, 0.015, g)

    def test_count_teeth_inside_validated_envelope(self):
        for z, pg in ((41, 40), (90, 235), (17, 40)):
            ppm = 10 / math.pi                                              # 10 px por paso de diente
            img, c, rt, _ = sintetico.photo(z, 1.0, ppm, part_gray=pg, seed=z)
            r = foto.count_teeth_auto(img, (c[0] + 0.02 * rt, c[1] - 0.02 * rt), rt * 1.05, px_per_mm=ppm, clean=False)
            self.assertEqual(r["z"], z, r)

    def test_rectify_restores_scale(self):
        img = np.full((400, 400), 255, np.uint8)
        cv2.rectangle(img, (100, 100), (300, 300), 0, 2)
        H = np.float32([[1.0, 0.15, 0], [0.05, 0.9, 0], [0.0004, 0.0002, 1]])
        warped = cv2.warpPerspective(img, H, (500, 500))
        corners = cv2.perspectiveTransform(np.float32([[[100, 100], [300, 100], [300, 300], [100, 300]]]), H)[0]
        rect, _ = foto.rectify(warped, corners, (20, 20), px_per_mm=10)
        self.assertEqual(rect.shape[:2], (200, 200))


class CompareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ppm = 12.0
        true = gears.gear(gears.GearSpec(**SPEC))
        m = comparar.cad_mask(true.shape, cls.ppm)
        # "foto" = silueta verdadera girada, sobre cuadricula, con ruido y desenfoque
        R = cv2.getRotationMatrix2D((m.shape[1] / 2, m.shape[0] / 2), 23.0, 1.0)
        m = cv2.warpAffine(m, R, (m.shape[1], m.shape[0]))
        img = np.full(m.shape, 215.0)
        img[:, ::60] = 170; img[::60, :] = 170
        img = img * (1 - m / 255) + 40 * (m / 255)
        img = cv2.GaussianBlur(img, (0, 0), 1.0) + np.random.default_rng(1).normal(0, 5, img.shape)
        cls.photo = comparar.photo_mask(np.clip(img, 0, 255).astype(np.uint8))

    def score(self, **changes):
        cad = gears.gear(gears.GearSpec(**dict(SPEC, **changes)))
        return comparar.compare(self.photo, comparar.cad_mask(cad.shape, self.ppm), self.ppm, rot_search=(0, 360 / 3, 1.0))

    def test_correct_model_passes(self):
        r = self.score()
        self.assertTrue(comparar.gate(r)["pass"], r)

    def test_wrong_tooth_count_fails(self):
        self.assertFalse(comparar.gate(self.score(z=28))["pass"])

    def test_missing_windows_fails(self):
        self.assertFalse(comparar.gate(self.score(windows=0))["pass"])

    def test_solid_disc_like_before_fails(self):
        self.assertFalse(comparar.gate(self.score(rim_thk=0, ribs=0, windows=0, hub_d=0))["pass"])


if __name__ == "__main__":
    unittest.main()
