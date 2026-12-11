"""Comparacion CAD vs foto por silueta (vista normal al eje), offline. Metricas en mm y superposicion a color.
verde = coinciden, rojo = solo en la foto (falta en el CAD), azul = solo en el CAD (sobra)."""
import math
import numpy as np
import cv2


def cad_mask(shape, px_per_mm, margin_mm=2.0, tol=0.05):
    """Silueta ortografica (proyeccion sobre XY) de un solido CadQuery. Devuelve mascara uint8 y origen."""
    s = shape.val() if hasattr(shape, "val") else shape
    verts, tris = s.tessellate(tol, 0.2)
    V = np.array([(v.x, v.y) for v in verts])
    lo = V.min(0) - margin_mm
    hi = V.max(0) + margin_mm
    W, H = (np.ceil((hi - lo) * px_per_mm)).astype(int) + 1
    m = np.zeros((H, W), np.uint8)
    P = ((V - lo) * px_per_mm)
    P[:, 1] = H - 1 - P[:, 1]
    pts = np.round(P * 16).astype(np.int32)
    for t in tris:
        cv2.fillConvexPoly(m, pts[list(t)], 255, lineType=cv2.LINE_8, shift=4)
    return m


def photo_mask(img, method="otsu", invert=None, roi=None):
    g = img if img.ndim == 2 else cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    if roi:
        x, y, w, h = roi
        g = g[y:y + h, x:x + w]
    g = cv2.GaussianBlur(g, (3, 3), 0)
    _, m = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    if invert is None:   # la pieza es lo que NO toca el borde
        invert = m[0, :].mean() + m[-1, :].mean() + m[:, 0].mean() + m[:, -1].mean() > 2 * 255
    if invert:
        m = 255 - m
    n, lab, st, _ = cv2.connectedComponentsWithStats(m)
    if n > 1:
        k = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
        m = np.where(lab == k, 255, 0).astype(np.uint8)
    return m


def _center(m):
    M = cv2.moments(m, binaryImage=True)
    return M["m10"] / M["m00"], M["m01"] / M["m00"]


def _place(m, size, c):
    """Copia m en un lienzo size=(H,W) con su centroide en c."""
    H, W = size
    cx, cy = _center(m)
    T = np.float32([[1, 0, c[0] - cx], [0, 1, c[1] - cy]])
    return cv2.warpAffine(m, T, (W, H), flags=cv2.INTER_NEAREST)


def _rot(m, ang, c):
    R = cv2.getRotationMatrix2D(c, ang, 1.0)
    return cv2.warpAffine(m, R, (m.shape[1], m.shape[0]), flags=cv2.INTER_NEAREST)


def _iou(a, b):
    a, b = a > 0, b > 0
    return float((a & b).sum() / max((a | b).sum(), 1))


def compare(photo_m, cad_m, px_per_mm, rot_search=(0, 360, 2.0), mirror=True, overlay_path=None):
    """Alinea por centroide + giro (+ espejo, por si la foto es de la otra cara) y mide.
    Devuelve iou, desviacion de contorno (media, p95, max) en mm, area extra/faltante en mm2."""
    H = max(photo_m.shape[0], cad_m.shape[0]) + 20
    W = max(photo_m.shape[1], cad_m.shape[1]) + 20
    c = (W / 2.0, H / 2.0)
    P = _place(photo_m, (H, W), c)
    C0 = _place(cad_m, (H, W), c)
    best = (-1, 0, False)
    variants = [(False, C0)] + ([(True, cv2.flip(C0, 1))] if mirror else [])
    for flipped, Cv in variants:
        a0, a1, st = rot_search
        for a in np.arange(a0, a1, st):
            v = _iou(P, _rot(Cv, a, c))
            if v > best[0]:
                best = (v, a, flipped)
        for a in np.arange(best[1] - st, best[1] + st, st / 10):      # refino
            if best[2] == flipped:
                v = _iou(P, _rot(Cv, a, c))
                if v > best[0]:
                    best = (v, a, flipped)
    Cv = cv2.flip(C0, 1) if best[2] else C0
    C = _rot(Cv, best[1], c)
    eP = cv2.Canny(P, 50, 150) > 0
    eC = cv2.Canny(C, 50, 150) > 0
    dP = cv2.distanceTransform((~eP).astype(np.uint8) * 255, cv2.DIST_L2, 5)
    dC = cv2.distanceTransform((~eC).astype(np.uint8) * 255, cv2.DIST_L2, 5)
    d = np.concatenate([dP[eC], dC[eP]]) / px_per_mm
    res = {"iou": round(best[0], 4), "rot_deg": round(float(best[1]), 2), "mirrored": best[2],
           "dev_mean_mm": round(float(d.mean()), 3), "dev_p95_mm": round(float(np.percentile(d, 95)), 3),
           "dev_max_mm": round(float(d.max()), 3),
           "missing_in_cad_mm2": round(float(((P > 0) & (C == 0)).sum()) / px_per_mm ** 2, 2),
           "extra_in_cad_mm2": round(float(((C > 0) & (P == 0)).sum()) / px_per_mm ** 2, 2)}
    if overlay_path:
        o = np.full((H, W, 3), 255, np.uint8)
        o[(P > 0) & (C > 0)] = (80, 200, 80)
        o[(P > 0) & (C == 0)] = (40, 40, 230)
        o[(C > 0) & (P == 0)] = (230, 120, 40)
        cv2.putText(o, "IoU %.3f  p95 %.2f mm" % (res["iou"], res["dev_p95_mm"]), (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 1)
        cv2.imencode(".png", o)[1].tofile(str(overlay_path))
        res["overlay"] = str(overlay_path)
    return res


def gate(res, iou_min=0.97, p95_max_mm=0.3):
    ok = res["iou"] >= iou_min and res["dev_p95_mm"] <= p95_max_mm
    return {"pass": ok, "iou_min": iou_min, "p95_max_mm": p95_max_mm,
            "reason": None if ok else "IoU %.3f (min %.3f) / p95 %.3f mm (max %.3f)" % (res["iou"], iou_min, res["dev_p95_mm"], p95_max_mm)}
