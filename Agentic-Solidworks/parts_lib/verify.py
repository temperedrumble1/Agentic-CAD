"""Verificacion automatica de piezas (sin SolidWorks): validez, un solo solido, volumen, bbox, STEP ida y vuelta, render."""
import math
import cadquery as cq


def check(part, expect_bbox=None, expect_volume=None, vol_tol=0.01, bbox_tol=0.5):
    s = part.solid()
    errs = []
    if not s.isValid():
        errs.append("solido no valido")
    n = len(part.shape.solids().vals())
    if n != 1:
        errs.append("%d solidos (debe ser 1)" % n)
    v = s.Volume()
    if v <= 0:
        errs.append("volumen <= 0")
    bb = s.BoundingBox()
    dims = sorted([bb.xlen, bb.ylen, bb.zlen])
    if expect_bbox:
        for got, exp in zip(dims, sorted(expect_bbox)):
            if abs(got - exp) > bbox_tol:
                errs.append("bbox %s != %s" % ([round(d, 2) for d in dims], sorted(expect_bbox)))
                break
    if expect_volume and abs(v - expect_volume) / expect_volume > vol_tol:
        errs.append("volumen %.1f vs esperado %.1f" % (v, expect_volume))
    return {"name": part.name, "ok": not errs, "errors": errs, "volume_mm3": round(v, 2),
            "bbox_mm": [round(bb.xlen, 2), round(bb.ylen, 2), round(bb.zlen, 2)], "faces": len(s.Faces()), "solids": n}


def step_roundtrip(part, path):
    cq.exporters.export(part.shape, str(path))
    back = cq.importers.importStep(str(path))
    n = len(back.solids().vals())
    return {"step": str(path), "solids_back": n, "volume_back": round(back.val().Volume(), 2) if n == 1 else None}


def render_png(part, path, elev=25, azim=-60, size=4.0):
    import numpy as np
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    verts, tris = part.solid().tessellate(0.3, 0.3)
    V = np.array([(v.x, v.y, v.z) for v in verts])
    T = np.array(tris)
    P = V[T]
    n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    n /= (np.linalg.norm(n, axis=1, keepdims=True) + 1e-12)
    light = np.array([0.4, -0.5, 0.75]); light /= np.linalg.norm(light)
    shade = 0.35 + 0.65 * np.clip(n @ light, 0, 1)
    colors = np.stack([0.55 * shade, 0.65 * shade, 0.80 * shade, np.ones_like(shade)], axis=1)
    fig = plt.figure(figsize=(size, size), dpi=120)
    ax = fig.add_subplot(111, projection="3d")
    ax.add_collection3d(Poly3DCollection(P, facecolors=colors, edgecolors="none"))
    c = (V.max(0) + V.min(0)) / 2
    r = (V.max(0) - V.min(0)).max() / 2
    ax.set_xlim(c[0] - r, c[0] + r); ax.set_ylim(c[1] - r, c[1] + r); ax.set_zlim(c[2] - r, c[2] + r)
    ax.set_box_aspect((1, 1, 1)); ax.view_init(elev, azim); ax.set_axis_off()
    ax.set_title(part.name, fontsize=8)
    fig.savefig(path, bbox_inches="tight"); plt.close(fig)
    return str(path)


def ring_area(d_out, d_in):
    return math.pi / 4 * (d_out ** 2 - d_in ** 2)
