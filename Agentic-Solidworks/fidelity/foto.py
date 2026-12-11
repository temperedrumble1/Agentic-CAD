"""Medicion sobre fotos (OpenCV + numpy, offline). Todo resultado trae incertidumbre y una imagen de evidencia.

- rectify(img, corners_px, size_mm, px_per_mm): quita la perspectiva usando 4 esquinas de una referencia plana conocida
  (hoja, regla, cuadricula). Sin referencia de escala NO hay medidas absolutas: solo proporciones.
- grid_scale(img, cell_mm): px/mm a partir del periodo de la cuadricula (FFT del perfil), con incertidumbre.
- find_disc(img, hint): centro y radio exterior de una pieza circular (Hough + ajuste de contorno).
- count_teeth(img, center, r_tip): conteo de dientes por desenrollado polar en varias bandas + FFT con eleccion por
  peine de armonicos; devuelve candidatos, confianza y la tira desenrollada para que una persona cuente y confirme.
"""
import math
import numpy as np
import cv2


def load(path):
    img = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("No se pudo leer la imagen: %s" % path)
    return img


def gray(img):
    return img if img.ndim == 2 else cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def rectify(img, corners_px, size_mm, px_per_mm=10.0):
    """corners_px: 4 puntos (sup-izq, sup-der, inf-der, inf-izq) de un rectangulo real de size_mm=(ancho, alto)."""
    w, h = size_mm[0] * px_per_mm, size_mm[1] * px_per_mm
    src = np.float32(corners_px)
    dst = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    H = cv2.getPerspectiveTransform(src, dst)
    return cv2.warpPerspective(img, H, (int(round(w)), int(round(h))), flags=cv2.INTER_CUBIC), H


def _period(profile):
    """Periodo dominante de un perfil con lineas finas (muchos armonicos): elige la frecuencia fundamental f que maximiza
    el peine F(f)+F(2f)+F(3f)+F(4f), asi no se queda con un armonico. Interpolacion parabolica del pico."""
    p = np.asarray(profile, float)
    p = p - np.convolve(p, np.ones(31) / 31, mode="same")
    n = len(p)
    N = 1 << int(math.ceil(math.log2(n * 8)))
    F = np.abs(np.fft.rfft(p * np.hanning(n), N))
    i_lo, i_hi = int(N / (n / 3)) + 1, int(N / 4)                  # periodo entre 4 px y n/3
    comb = np.zeros(len(F))
    for i in range(i_lo, i_hi):
        comb[i] = sum(F[k * i] / k ** 0.5 for k in range(1, 5) if k * i < len(F))
    i = int(np.argmax(comb))
    a, b, c = (np.log(comb[j] + 1e-12) for j in (i - 1, i, i + 1))
    d = 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) != 0 else 0.0
    i_f = i + d
    k_best = max(range(1, 5), key=lambda k: F[int(round(k * i_f))] if k * i_f < len(F) else 0)
    j = int(round(k_best * i_f))                                    # refina con el armonico mas fuerte
    if 0 < j < len(F) - 1:
        a, b, c = (np.log(F[q] + 1e-12) for q in (j - 1, j, j + 1))
        dd = 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) != 0 else 0.0
        i_f = (j + dd) / k_best
    side = np.median(comb[i_lo:i_hi]) + 1e-12
    return N / i_f, float(comb[i] / side)


def grid_scale(img, cell_mm=5.0, roi=None):
    """px/mm de una cuadricula (cuaderno, papel milimetrico, tapete de corte). roi=(x,y,w,h) cerca de la pieza."""
    g = gray(img).astype(float)
    if roi:
        x, y, w, h = roi
        g = g[y:y + h, x:x + w]
    gx = np.median(np.abs(np.diff(g, axis=1)), axis=0)   # mediana: las lineas cruzan todo, la pieza no
    gy = np.median(np.abs(np.diff(g, axis=0)), axis=1)
    px, qx = _period(gx)
    py, qy = _period(gy)
    ppm_x, ppm_y = px / cell_mm, py / cell_mm
    ppm = (ppm_x + ppm_y) / 2
    return {"px_per_mm": ppm, "px_per_mm_x": ppm_x, "px_per_mm_y": ppm_y,
            "anisotropy_pct": abs(ppm_x - ppm_y) / ppm * 100, "peak_quality": min(qx, qy),
            "warning": ("perspectiva: rectifique antes de medir" if abs(ppm_x - ppm_y) / ppm > 0.02 else
                        "cuadricula poco visible: use otra referencia" if min(qx, qy) < 3 else None)}


def find_disc(img, hint=None, r_range=None):
    """Circulo dominante. hint=(cx,cy) para elegir el mas cercano. Devuelve cx, cy, r (px)."""
    g = cv2.medianBlur(gray(img), 5)
    rmin, rmax = r_range or (10, min(g.shape) // 2)
    c = cv2.HoughCircles(g, cv2.HOUGH_GRADIENT, dp=1.2, minDist=rmin, param1=120, param2=40, minRadius=int(rmin), maxRadius=int(rmax))
    if c is None:
        raise ValueError("No se encontro ningun circulo; de el centro y radio a mano.")
    c = c[0]
    if hint is not None:
        c = c[np.argsort(np.hypot(c[:, 0] - hint[0], c[:, 1] - hint[1]))]
    cx, cy, r = map(float, c[0])
    return {"cx": cx, "cy": cy, "r": r}


def unwrap(img, center, r_in, r_out, n_theta=4096, n_r=64):
    g = gray(img).astype(np.float32)
    th = np.linspace(0, 2 * np.pi, n_theta, endpoint=False)
    rr = np.linspace(r_in, r_out, n_r)
    X = (center[0] + rr[None, :] * np.cos(th[:, None])).astype(np.float32)
    Y = (center[1] + rr[None, :] * np.sin(th[:, None])).astype(np.float32)
    return cv2.remap(g, X, Y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)   # filas = angulo


def _spectrum(sig):
    s = sig - sig.mean()
    return np.abs(np.fft.rfft(s))


def count_teeth(img, center, r_tip, z_range=(6, 400), bands=(0.86, 0.90, 0.93, 0.96), strip_path=None):
    """Conteo robusto: para cada banda radial cerca de la punta toma el perfil angular, su FFT, y puntua cada z con
    el 'peine' |F(z)| + 0.5|F(2z)| + 0.33|F(3z)| (evita quedarse con un armonico o subarmonico). Elige el z con mas
    votos entre bandas. confidence = pico / segundo mejor candidato no armonico."""
    U = unwrap(img, center, r_tip * 0.80, r_tip * 1.02)
    n_r = U.shape[1]
    votes, scores = {}, {}
    for b in bands:
        j = int(round((b - 0.80) / 0.22 * (n_r - 1)))
        sig = U[:, max(0, j - 1):j + 2].mean(axis=1)
        F = _spectrum(sig)
        zmax = min(z_range[1], len(F) // 4)
        comb = np.zeros(zmax + 1)
        for z in range(z_range[0], zmax + 1):
            comb[z] = F[z] + 0.5 * (F[2 * z] if 2 * z < len(F) else 0) + 0.33 * (F[3 * z] if 3 * z < len(F) else 0)
        zb = int(np.argmax(comb))
        votes[zb] = votes.get(zb, 0) + 1
        scores.setdefault(zb, []).append(float(comb[zb]))
        cand = [(int(z), float(comb[z])) for z in np.argsort(comb)[::-1][:8]]
        scores.setdefault("_cands", []).append(cand)
    z_best = max(votes, key=lambda z: (votes[z], np.mean(scores[z])))
    # confianza: mejor vs mejor candidato que no sea multiplo/submultiplo cercano
    allc = {}
    for cl in scores["_cands"]:
        for z, v in cl:
            allc[z] = max(allc.get(z, 0), v)
    rivals = [v for z, v in allc.items() if z != z_best and abs(z - z_best) > 0]
    conf = float(np.mean(scores[z_best]) / (max(rivals) + 1e-9)) if rivals else 99.0
    if strip_path:
        s = cv2.normalize(U.T, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
        s = cv2.resize(s, (4096, 160), interpolation=cv2.INTER_AREA)
        s = cv2.cvtColor(s, cv2.COLOR_GRAY2BGR)
        for k in range(z_best):                       # marca cada diente detectado para que una persona lo verifique
            x = int((k + 0.5) * 4096 / z_best)
            cv2.line(s, (x, 0), (x, 12), (0, 0, 255), 1)
        cv2.imencode(".png", s)[1].tofile(str(strip_path))
    top = sorted(allc.items(), key=lambda kv: -kv[1])[:5]
    return {"z": int(z_best), "votes": votes.get(z_best, 0), "bands": len(bands), "confidence": round(conf, 3),
            "candidates": [z for z, _ in top], "needs_human_count": votes.get(z_best, 0) < len(bands) or conf < 1.3,
            "strip": str(strip_path) if strip_path else None}


def diameter_mm(r_px, px_per_mm, r_px_err=1.0, ppm_rel_err=0.005):
    d = 2 * r_px / px_per_mm
    err = d * math.hypot(2 * r_px_err / (2 * r_px), ppm_rel_err)
    return {"d_mm": d, "err_mm": err}


def module_from_tip(d_tip_mm, z, d_err_mm=0.0):
    """m = d_a/(z+2) para engrane estandar sin correccion. Devuelve tambien el modulo normalizado mas cercano."""
    m = d_tip_mm / (z + 2)
    std = [0.3, 0.4, 0.5, 0.6, 0.7, 0.75, 0.8, 0.9, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 4.0, 5.0]
    near = min(std, key=lambda s: abs(s - m))
    return {"m": m, "m_err": d_err_mm / (z + 2), "m_std": near, "dev_pct": (m - near) / near * 100}


# ----------------------------------------------------------------------------- conteo automatico robusto
def remove_annotations(img, sat_min=90):
    """Borra trazos de colores saturados (circulos, flechas y texto de anotacion) con inpainting. Las piezas reales
    grises, blancas o negras no se tocan. Si la pieza ES de color saturado, pase clean=False."""
    if img.ndim == 2:
        return img
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    m = ((hsv[:, :, 1] > sat_min) & (hsv[:, :, 2] > 60)).astype(np.uint8) * 255
    m = cv2.dilate(m, np.ones((5, 5), np.uint8))
    return cv2.inpaint(img, m, 3, cv2.INPAINT_TELEA)


def _period_score(sig, z_range):
    F = _spectrum(sig)
    zmax = min(z_range[1], len(F) // 4)
    comb = np.zeros(zmax + 1)
    for z in range(z_range[0], zmax + 1):
        comb[z] = F[z] + 0.5 * F[2 * z] + 0.33 * F[3 * z]
    zb = int(np.argmax(comb))
    norm = math.sqrt(float((F[z_range[0]:3 * zmax + 1] ** 2).sum())) + 1e-9
    return comb[zb] / norm, zb, comb


def count_teeth_auto(img, center, r_hint, z_range=(8, 400), clean=True, r_span=(0.75, 1.3), strip_path=None,
                     px_per_mm=None, m_range=(0.25, 4.0)):
    """1) borra anotaciones; 2) barre radios r_span*r_hint y elige la banda con mayor periodicidad (los dientes);
    3) afina el centro (rejilla gruesa y fina) maximizando esa periodicidad; 4) vota z en las 5 mejores bandas."""
    im = remove_annotations(img) if clean else img
    g = gray(im)
    cx, cy = center

    def zr(radius):
        """Con escala: un engrane de radio r (px) y modulo m tiene z ~ 2r/(m*ppm) dientes."""
        if not px_per_mm:
            return z_range
        lo = max(z_range[0], int(2 * radius / (m_range[1] * px_per_mm)))
        hi = min(z_range[1], int(2 * radius / (m_range[0] * px_per_mm)) + 1, 1000)
        return (lo, max(hi, lo + 1))

    def scan(c, rr):
        U = unwrap(g, c, rr[0], rr[1], n_theta=4096, n_r=72)
        out = []
        for j in range(U.shape[1]):
            radius = rr[0] + (rr[1] - rr[0]) * j / (U.shape[1] - 1)
            sc, zb, _ = _period_score(U[:, j], zr(radius))
            out.append((sc, zb, rr[0] + (rr[1] - rr[0]) * j / (U.shape[1] - 1)))
        return out

    rr = (r_hint * r_span[0], r_hint * r_span[1])
    rows = scan((cx, cy), rr)
    j = int(np.argmax([r[0] for r in rows]))
    r_band = rows[j][2]
    band = (r_band * 0.9, r_band * 1.1)
    for step in (0.02, 0.005):                       # afinado del centro
        best = (max(r[0] for r in scan((cx, cy), band)), cx, cy)
        for dx in (-2, -1, 0, 1, 2):
            for dy in (-2, -1, 0, 1, 2):
                c = (cx + dx * step * r_hint, cy + dy * step * r_hint)
                s = max(r[0] for r in scan(c, band))
                if s > best[0]:
                    best = (s, c[0], c[1])
        cx, cy = best[1], best[2]
    rows = scan((cx, cy), (r_band * 0.85, r_band * 1.15))
    top = sorted(rows, key=lambda r: -r[0])[:5]
    zs = [r[1] for r in top]
    z = max(set(zs), key=zs.count)
    agree = zs.count(z)
    score = top[0][0]
    res = {"z": int(z), "agree": agree, "z_range_used": zr(r_band), "of": len(top), "periodicity": round(float(score), 3),
           "center": [round(cx, 1), round(cy, 1)], "r_teeth_px": round(r_band, 1), "z_votes": zs,
           "needs_human_count": agree < 4 or score < 0.35}
    if strip_path:
        U = unwrap(g, (cx, cy), r_band * 0.8, r_band * 1.2, n_theta=4096, n_r=64)
        s = cv2.normalize(U.T, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
        s = cv2.cvtColor(cv2.resize(s, (4096, 160), interpolation=cv2.INTER_AREA), cv2.COLOR_GRAY2BGR)
        for k in range(z):
            x = int((k + 0.5) * 4096 / z)
            cv2.line(s, (x, 0), (x, 12), (0, 0, 255), 1)
        cv2.imencode(".png", s)[1].tofile(str(strip_path))
        res["strip"] = str(strip_path)
    return res


def edge_profile(img, center, r_hint, span=(0.8, 1.25), n_theta=4096, clean=True):
    """Radio del borde exterior r(theta): ultimo maximo fuerte de |dI/dr| (pieza -> fondo). Ajusta el centro con un
    circulo por minimos cuadrados (3 iteraciones con rechazo de atipicos)."""
    g = gray(remove_annotations(img) if clean else img)
    g = cv2.GaussianBlur(g, (0, 0), 1.0)
    cx, cy = center
    for _ in range(3):
        U = unwrap(g, (cx, cy), r_hint * span[0], r_hint * span[1], n_theta=n_theta, n_r=160)
        D = np.abs(np.diff(U, axis=1))
        thr = np.percentile(D, 90, axis=1, keepdims=True)
        strong = D >= thr
        idx = D.shape[1] - 1 - np.argmax(strong[:, ::-1], axis=1)        # ultimo borde fuerte hacia afuera
        r = r_hint * span[0] + (idx + 0.5) * (r_hint * (span[1] - span[0])) / (U.shape[1] - 1)
        th = np.linspace(0, 2 * np.pi, n_theta, endpoint=False)
        x, y = cx + r * np.cos(th), cy + r * np.sin(th)
        med = np.median(r)
        ok = np.abs(r - med) < 0.08 * med
        A = np.c_[2 * x[ok], 2 * y[ok], np.ones(ok.sum())]
        sol = np.linalg.lstsq(A, x[ok] ** 2 + y[ok] ** 2, rcond=None)[0]
        cx, cy = sol[0], sol[1]
    R = math.sqrt(sol[2] + cx ** 2 + cy ** 2)
    return {"center": (float(cx), float(cy)), "R": float(R), "r_theta": r, "inliers": float(ok.mean())}


def count_teeth_edge(img, center, r_hint, px_per_mm=None, m_range=(0.25, 4.0), z_range=(8, 400), clean=True):
    e = edge_profile(img, center, r_hint, clean=clean)
    R = e["R"]
    zr = z_range
    if px_per_mm:
        zr = (max(z_range[0], int(2 * R / (m_range[1] * px_per_mm))), min(z_range[1], int(2 * R / (m_range[0] * px_per_mm)) + 1))
    r = np.clip(e["r_theta"], R * 0.85, R * 1.1)
    sc, z, comb = _period_score(r, zr)
    order = np.argsort(comb)[::-1]
    second = next((comb[k] for k in order if abs(k - z) > 1), 1e-9)
    conf = float(comb[z] / (second + 1e-9))
    return {"z": int(z), "confidence": round(conf, 3), "periodicity": round(float(sc), 3), "R_px": round(R, 1),
            "center": [round(e["center"][0], 1), round(e["center"][1], 1)], "inliers": round(e["inliers"], 3),
            "z_range_used": zr, "needs_human_count": conf < 1.5}
