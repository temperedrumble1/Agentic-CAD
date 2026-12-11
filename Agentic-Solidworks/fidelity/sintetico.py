"""Fotos sinteticas realistas de engranes (para medir el rango de validez de las herramientas, sin SolidWorks)."""
import math
import sys
from pathlib import Path
import numpy as np
import cv2

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "parts_lib"))


def gear_polygon_px(z, m, ppm, center, rot_deg=0.0, pressure=20.0):
    from gears import involute_outline  # import perezoso: requiere cadquery solo para la clase Part
    pts, radii = involute_outline(z, m, pressure)
    a = math.radians(rot_deg)
    P = np.array([(x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)) for x, y in pts]) * ppm
    P[:, 0] += center[0]; P[:, 1] = center[1] - P[:, 1]
    return P, radii


def photo(z, m, ppm, size=None, part_gray=235, bg_gray=215, grid_mm=5.0, grid_gray=170, noise=6.0, blur=1.2,
          gradient=25.0, bore_mm=None, seed=0, rot_deg=7.0):
    """Engrane (claro u oscuro) sobre papel cuadriculado, con ruido, desenfoque y gradiente de luz."""
    rng = np.random.default_rng(seed)
    r_tip_px = (m * z / 2 + m) * ppm
    S = size or int(2 * r_tip_px * 1.6) + 40
    c = (S / 2 + 0.37, S / 2 - 0.61)
    img = np.full((S, S), float(bg_gray))
    step = grid_mm * ppm
    k = 0.0
    while k < S:
        img[:, int(k)] = grid_gray; img[int(k), :] = grid_gray
        k += step
    P, radii = gear_polygon_px(z, m, ppm, c, rot_deg)
    mask = np.zeros((S, S), np.uint8)
    cv2.fillPoly(mask, [np.round(P * 16).astype(np.int32)], 255, lineType=cv2.LINE_AA, shift=4)
    if bore_mm:
        cv2.circle(mask, (int(c[0]), int(c[1])), int(bore_mm / 2 * ppm), 0, -1)
    a = mask / 255.0
    img = img * (1 - a) + part_gray * a
    yy, xx = np.mgrid[0:S, 0:S]
    img += gradient * (xx / S - 0.5)
    img = cv2.GaussianBlur(img, (0, 0), blur) if blur else img
    img += rng.normal(0, noise, img.shape)
    return np.clip(img, 0, 255).astype(np.uint8), c, r_tip_px, radii
