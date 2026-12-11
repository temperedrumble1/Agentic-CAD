"""Biblioteca de piezas parametricas (CadQuery). Cada funcion devuelve Part(solid, meta).
Convencion: eje principal = +Z; origen en el punto de conexion/cara de apoyo. Un solo solido valido.
"""
import math
from dataclasses import dataclass, field
import cadquery as cq
import specs


@dataclass
class Part:
    name: str
    shape: cq.Workplane
    meta: dict = field(default_factory=dict)

    def solid(self):
        return self.shape.val()


def _chamfered_hex(s, h, chamfer_both=False):
    """Prisma hexagonal (s = entre caras) con chamfer 30 deg tipico de tornillos/tuercas (interseccion con cono)."""
    d_corner = s / math.cos(math.radians(30))
    prism = cq.Workplane("XY").polygon(6, d_corner).extrude(h)
    r_face = s * 0.95 / 2
    dz = (d_corner / 2 - r_face) * math.tan(math.radians(30))
    rc = d_corner / 2 + 0.01
    if chamfer_both:
        pts = [(0, 0), (r_face, 0), (rc, dz), (rc, h - dz), (r_face, h), (0, h)]
    else:
        pts = [(0, 0), (r_face, 0), (rc, dz), (rc, h), (0, h)]
    cone = cq.Workplane("XZ").polyline(pts).close().revolve(360, (0, 0, 0), (0, 1, 0))
    return prism.intersect(cone)


def _thread_rings(r_major, r_minor, length, pitch, z0=0.0):
    """Representacion de rosca: anillos en V (ranuras) sobre el cilindro; robusto, 1 solido, sin helice."""
    n = max(1, int(length // pitch))
    pts = [(0, z0)]
    z = z0
    pts.append((r_major, z))
    for i in range(n):
        pts += [(r_major, z + pitch * 0.15), (r_minor, z + pitch * 0.5), (r_major, z + pitch * 0.85)]
        z += pitch
    pts += [(r_major, z0 + length), (0, z0 + length)] if z < z0 + length else [(0, z)]
    pts = [p for i, p in enumerate(pts) if i == 0 or p != pts[i - 1]]
    return cq.Workplane("XZ").polyline(pts).close().revolve(360, (0, 0, 0), (0, 1, 0))


def hex_bolt(size="M10", length=40.0, thread_len=None, rings=True):
    """Tornillo hexagonal ISO 4014/4017: cabeza con chaflan, vastago, punta biselada, rosca en anillos."""
    t = specs.METRIC[size]
    d = float(size[1:])
    head = _chamfered_hex(t["s"], t["k"])
    tl = thread_len if thread_len is not None else min(length, 2 * d + 6)
    shank = cq.Workplane("XY").workplane(offset=-length).circle(d / 2).extrude(length)
    if rings and tl > t["pitch"] * 2:
        thread = _thread_rings(d / 2, d / 2 - 0.6134 * t["pitch"], tl - t["pitch"], t["pitch"], z0=-length + t["pitch"])
        body = cq.Workplane("XY").workplane(offset=-length + tl).circle(d / 2).extrude(length - tl)
        tip = cq.Workplane("XZ").polyline([(0, -length), (d / 2 - 1.0, -length), (d / 2, -length + 1.0), (0, -length + 1.0)]).close().revolve(360, (0, 0, 0), (0, 1, 0))
        core = cq.Workplane("XY").workplane(offset=-length + 1.0).circle(d / 2 - 0.6134 * t["pitch"]).extrude(tl)
        shape = head.union(body).union(thread).union(core).union(tip)
    else:
        shape = head.union(shank)
    meta = {"standard": specs.METRIC_SOURCE, "size": size, "length": length, "head_s": t["s"], "head_k": t["k"],
            "thread_len": tl, "ports": {"bearing_face": [0, 0, 0], "axis": [0, 0, -1]}, "verified": False}
    return Part("BOLT_%s_x%g" % (size, length), shape, meta)


def hex_nut(size="M10"):
    """Tuerca hexagonal ISO 4032: chaflan doble y barreno al diametro nominal."""
    t = specs.METRIC[size]
    d = float(size[1:])
    shape = _chamfered_hex(t["s"], t["m"], chamfer_both=True).cut(
        cq.Workplane("XY").circle(d / 2 - 0.3 * t["pitch"]).extrude(t["m"]))
    return Part("NUT_%s" % size, shape, {"standard": specs.METRIC_SOURCE, "size": size, "m": t["m"], "s": t["s"], "verified": False,
                                       "ports": {"bearing_face": [0, 0, 0], "axis": [0, 0, 1]}})


def washer(size="M10"):
    t = specs.METRIC[size]
    shape = cq.Workplane("XY").circle(t["w_d2"] / 2).circle(t["w_d1"] / 2).extrude(t["w_h"])
    return Part("WASHER_%s" % size, shape, {"standard": "ISO 7089", "d1": t["w_d1"], "d2": t["w_d2"], "h": t["w_h"], "verified": False})


def flange_wn(nps="2", with_holes=True):
    """Brida ASME B16.5 150 cuello soldable, cara realzada. Cara de empaque en z=0 (RF hacia -Z), cubo hacia +Z."""
    f = specs.B165_150[nps]
    plate = cq.Workplane("XY").circle(f["od"] / 2).extrude(f["t"])
    # cubo conico: base = hub (diametro en la brida) hasta pipe_od a lo largo de len
    hub = (cq.Workplane("XZ").polyline([(0, f["t"] - 0.01), (f["hub"] / 2, f["t"] - 0.01), (f["pipe_od"] / 2, f["len"]), (0, f["len"])])
           .close().revolve(360, (0, 0, 0), (0, 1, 0)))
    rf = cq.Workplane("XY").workplane(offset=-specs.RF_HEIGHT).circle(f["rf"] / 2).extrude(specs.RF_HEIGHT + 0.01)
    body = plate.union(hub).union(rf)
    body = body.cut(cq.Workplane("XY").workplane(offset=-specs.RF_HEIGHT - 1).circle(f["bore"] / 2).extrude(f["len"] + 2))
    if with_holes:
        body = body.cut(cq.Workplane("XY").workplane(offset=-specs.RF_HEIGHT - 1).polarArray(f["bc"] / 2, 0, 360, f["n"])
                        .circle(f["hole"] / 2).extrude(f["t"] + 2))
    meta = dict(f, standard=specs.B165_SOURCE, nps=nps, ports={"gasket_face": [0, 0, -specs.RF_HEIGHT], "axis": [0, 0, 1]}, verified=False)
    return Part("FLANGE_WN_%s_150" % nps, body, meta)


def handwheel(d=200.0, rim=12.0, hub_d=40.0, hub_h=30.0, n_spokes=4, bore=16.0):
    """Volante de radios: aro toroidal, cubo y radios. Eje Z, plano del aro en z=hub_h/2."""
    z = hub_h / 2
    torus = cq.Workplane("XZ").center(d / 2 - rim / 2, z).circle(rim / 2).revolve(360, (-(d / 2 - rim / 2), 0, 0), (-(d / 2 - rim / 2), 1, 0))
    hub = cq.Workplane("XY").circle(hub_d / 2).extrude(hub_h)
    shape = torus.union(hub)
    for i in range(n_spokes):
        a = 360.0 * i / n_spokes
        spoke = (cq.Workplane("XY").workplane(offset=z - 4).center(0, 0).rect(d / 2 - rim / 2, 8, centered=(False, True)).extrude(8)
                 .rotate((0, 0, 0), (0, 0, 1), a))
        shape = shape.union(spoke)
    shape = shape.cut(cq.Workplane("XY").circle(bore / 2).extrude(hub_h))
    return Part("HANDWHEEL_%g" % d, shape, {"d": d, "rim": rim, "spokes": n_spokes, "assumed": True})


def gate_valve(nps="2"):
    """Valvula de compuerta bridada clase 150 con bonete, yugo, vastago y volante. Eje de flujo = X (centrado),
    vastago hacia +Z; origen en el centro del cuerpo. Bridas WN dispuestas a cada extremo."""
    g = specs.GATE_VALVE[nps]
    f = specs.B165_150[nps]
    L = g["f2f"]
    # cuerpo: cilindro de paso + esfera achatada central
    run = cq.Workplane("YZ").workplane(offset=-L / 2).circle(f["pipe_od"] / 2 + 6).extrude(L)
    belly = cq.Workplane("XY").sphere(g["body_d"] / 2).intersect(cq.Workplane("XY").box(g["body_d"] * 1.1, g["body_d"], g["body_d"]))
    body = run.union(belly)
    # bridas finas en extremos (cara de empaque hacia afuera)
    for sign in (-1, 1):
        fl = (cq.Workplane("YZ").workplane(offset=sign * L / 2 - (f["t"] if sign > 0 else 0)).circle(f["od"] / 2).extrude(f["t"]))
        fl = fl.cut(cq.Workplane("YZ").workplane(offset=sign * L / 2 - (f["t"] if sign > 0 else 0)).polarArray(f["bc"] / 2, 0, 360, f["n"]).circle(f["hole"] / 2).extrude(f["t"]))
        body = body.union(fl)
    zb = g["body_d"] / 2 - 5
    bonnet = cq.Workplane("XY").workplane(offset=zb).circle(g["bonnet_d"] / 2).extrude(g["bonnet_h"])
    bflange = cq.Workplane("XY").workplane(offset=zb + g["bonnet_h"] - 14).circle(g["bonnet_d"] / 2 + 14).extrude(14)
    z_top = zb + g["bonnet_h"]
    # yugo: dos columnas + traviesa superior
    post_h = g["stem_h"] * 0.55
    yoke = cq.Workplane("XY").workplane(offset=z_top).pushPoints([(0, g["yoke_w"] / 2 - 8), (0, -(g["yoke_w"] / 2 - 8))]).rect(14, 16).extrude(post_h)
    cross = cq.Workplane("XY").workplane(offset=z_top + post_h).rect(30, g["yoke_w"]).extrude(14)
    stem = cq.Workplane("XY").workplane(offset=zb).circle(g["stem_d"] / 2).extrude(g["stem_h"] + 40)
    z_w = zb + g["stem_h"] + 40 - 30
    hw = handwheel(g["wheel_d"], g["wheel_rim"], hub_d=g["stem_d"] * 2, hub_h=30, bore=0.1).shape.translate((0, 0, z_w))
    nut = hex_nut("M16").shape.translate((0, 0, z_w + 30))
    shape = body.union(bonnet).union(bflange).union(yoke).union(cross).union(stem).union(hw).union(nut)
    shape = shape.cut(cq.Workplane("YZ").workplane(offset=-L / 2 - 1).circle(f["bore"] / 2).extrude(L + 2))
    meta = {"standard": specs.GATE_SOURCE, "nps": nps, "face_to_face": L, "assumed": True, "verified": False,
            "ports": {"inlet": [-L / 2, 0, 0], "outlet": [L / 2, 0, 0], "flow_axis": [1, 0, 0], "stem_axis": [0, 0, 1]}}
    return Part("GATE_VALVE_%s_150" % nps, shape, meta)


def rib_plate(base=60.0, height=60.0, t=6.0, chamfer=10.0):
    """Nervio/cartela triangular con esquina truncada (extrusion; los nervios por API de SW fallan en SW2026 SP0)."""
    pts = [(0, 0), (base, 0), (base, chamfer), (chamfer, height), (0, height)]
    shape = cq.Workplane("XZ").polyline(pts).close().extrude(t / 2, both=True)
    return Part("RIB_%gx%gx%g" % (base, height, t), shape, {"base": base, "height": height, "t": t})


def hex_nipple(nps_od=26.7, length=60.0, bore=15.8, hex_s=None, pitch=1.814):
    """Niple hexagonal roscado NPT (extremos con anillos de rosca + hexagono central de agarre)."""
    hex_s = hex_s or nps_od * 1.5
    r = nps_od / 2
    tl = 16.0
    core = cq.Workplane("XY").circle(r - 0.9).extrude(length)
    hexb = _chamfered_hex(hex_s, 12.0, chamfer_both=True).translate((0, 0, length / 2 - 6))
    shape = core.union(hexb)
    shape = shape.union(_thread_rings(r, r - 1.2, tl, pitch)).union(_thread_rings(r, r - 1.2, tl, pitch, 0).translate((0, 0, length - tl)))
    shape = shape.cut(cq.Workplane("XY").circle(bore / 2).extrude(length))
    return Part("HEX_NIPPLE_%g" % nps_od, shape, {"od": nps_od, "length": length, "bore": bore, "hex_s": hex_s, "assumed": True})


CATALOG = {
    "hex_bolt": hex_bolt, "hex_nut": hex_nut, "washer": washer, "flange_wn": flange_wn,
    "handwheel": handwheel, "gate_valve": gate_valve, "rib_plate": rib_plate, "hex_nipple": hex_nipple,
}
