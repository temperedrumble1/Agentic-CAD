"""Engranes reales (CadQuery): perfil de involuta, recto o helicoidal (mano derecha/izquierda), y la forma de la rueda
que se ve en las fotos: llanta, alma rebajada, nervios radiales, anillo interior, cubo, barreno, ventanas y agujeros de
aligeramiento. Polea dentada GT2/MXL aproximada. Convencion: eje Z, cara inferior en z=0.
Cada parametro visible en foto es un argumento: si la foto lo muestra, se pasa; nada se "simplifica" en silencio."""
import math
from dataclasses import dataclass, field, asdict
import cadquery as cq
from lib import Part


def inv(a):
    return math.tan(a) - a


def involute_outline(z, m, pressure_deg=20.0, addendum=1.0, dedendum=1.25, pts_flank=12, pts_tip=4, profile_shift=0.0):
    """Contorno 2D cerrado (lista de (x,y)) de un engrane recto exterior con flancos de involuta."""
    a = math.radians(pressure_deg)
    r = m * z / 2.0
    rb = r * math.cos(a)
    ra = r + m * (addendum + profile_shift)
    rf = max(r - m * (dedendum - profile_shift), 0.2 * r)
    half = math.pi / (2 * z) + 2 * profile_shift * math.tan(a) / z
    pitch = 2 * math.pi / z

    def theta(rr):
        rr = max(rr, rb)
        return half + inv(a) - inv(math.acos(rb / rr))

    r0 = max(rb, rf)
    radii = [r0 + (ra - r0) * (i / (pts_flank - 1)) ** 1.0 for i in range(pts_flank)]
    pts = []
    for k in range(z):
        c = k * pitch
        left = [(rr, c - theta(rr)) for rr in radii]
        right = [(rr, c + theta(rr)) for rr in reversed(radii)]
        if rf < rb:
            left = [(rf, c - theta(rb))] + left
            right = right + [(rf, c + theta(rb))]
        t0, t1 = left[-1][1], right[0][1]
        tip = [(ra, t0 + (t1 - t0) * j / (pts_tip + 1)) for j in range(1, pts_tip + 1)]
        nxt = (k + 1) * pitch - theta(rb if rf < rb else r0)
        root = [(rf, right[-1][1] + (nxt - right[-1][1]) * j / 3) for j in (1, 2)]
        for rr, t in left + tip + right + root:
            pts.append((rr * math.cos(t), rr * math.sin(t)))
    out = [pts[0]]
    for p in pts[1:]:
        if math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) > 1e-4:
            out.append(p)
    return out, {"r_pitch": r, "r_base": rb, "r_tip": ra, "r_root": rf}


@dataclass
class GearSpec:
    """Lo que se debe leer de las fotos y fichas. Unidades mm/grados."""
    z: int
    m: float
    face_width: float
    pressure_deg: float = 20.0
    helix_deg: float = 0.0          # 0 = recto. >0 = helicoidal
    hand: str = "right"             # right | left (mirando el engrane de frente, dientes inclinados como "/" = derecha)
    bore: float = 0.0
    hub_d: float = 0.0              # cubo saliente
    hub_len: float = 0.0            # largo total del cubo (desde z=0)
    rim_thk: float = 0.0            # 0 = rueda maciza (sin alma rebajada)
    web_thk: float = 0.0            # espesor del alma si rim_thk>0
    web_offset: float = 0.0         # posicion del alma desde z=0
    ribs: int = 0                   # nervios radiales entre cubo y llanta
    rib_w: float = 0.0
    inner_ring_d: float = 0.0       # anillo intermedio (como en las ruedas negras de las fotos)
    inner_ring_w: float = 0.0
    windows: int = 0                # ventanas rectangulares en el alma
    window_r: float = 0.0
    window_size: tuple = (0.0, 0.0)
    holes: int = 0                  # agujeros de aligeramiento circulares
    hole_r: float = 0.0
    hole_d: float = 0.0
    chamfer_tip: float = 0.0
    profile_shift: float = 0.0
    name: str = ""


def gear(spec: GearSpec):
    s = spec
    pts, radii = involute_outline(s.z, s.m, s.pressure_deg, profile_shift=s.profile_shift)
    rf = radii["r_root"]
    r_in = None
    wp = cq.Workplane("XY").polyline(pts).close()
    if s.rim_thk > 0:
        r_in = rf - s.rim_thk
        if r_in <= max(s.hub_d, s.bore) / 2:
            raise ValueError("rim_thk deja la llanta sobre el cubo")
        wp = wp.circle(r_in)                      # anillo dentado en un solo croquis (evita booleanas caras)
    if s.helix_deg:
        twist = math.degrees(s.face_width * math.tan(math.radians(s.helix_deg)) / radii["r_pitch"])
        body = wp.twistExtrude(s.face_width, twist if s.hand == "right" else -twist)
    else:
        body = wp.extrude(s.face_width)
    if r_in:
        inner = cq.Workplane("XY").workplane(offset=s.web_offset).circle(r_in + 0.05).extrude(s.web_thk or s.face_width * 0.3)
        for i in range(s.ribs):
            ang = 360.0 * i / s.ribs
            inner = inner.union(cq.Workplane("XY").rect(r_in + 0.05, s.rib_w or s.m * 2, centered=(False, True))
                                .extrude(s.face_width).rotate((0, 0, 0), (0, 0, 1), ang))
        if s.inner_ring_d:
            w = s.inner_ring_w or s.m * 1.5
            inner = inner.union(cq.Workplane("XY").circle(s.inner_ring_d / 2 + w / 2).circle(s.inner_ring_d / 2 - w / 2).extrude(s.face_width))
        if s.windows:
            ww, hh = s.window_size
            for i in range(s.windows):
                inner = inner.cut(cq.Workplane("XY").center(s.window_r, 0).rect(hh, ww).extrude(s.face_width)
                                  .rotate((0, 0, 0), (0, 0, 1), 360.0 * i / s.windows))
        if s.holes:
            inner = inner.cut(cq.Workplane("XY").polarArray(s.hole_r, 0, 360, s.holes).circle(s.hole_d / 2).extrude(s.face_width))
        inner = inner.intersect(cq.Workplane("XY").circle(r_in + 0.05).extrude(s.face_width))
        body = body.union(inner)
    if s.hub_d:
        body = body.union(cq.Workplane("XY").circle(s.hub_d / 2).extrude(max(s.hub_len, s.face_width)))
    if s.bore:
        body = body.cut(cq.Workplane("XY").circle(s.bore / 2).extrude(max(s.hub_len, s.face_width) + 1))
    meta = dict(asdict(s), kind="gear", tooth_type="helical" if s.helix_deg else "spur", **{k: round(v, 4) for k, v in radii.items()},
                d_tip=round(2 * radii["r_tip"], 4))
    return Part(s.name or ("GEAR_z%d_m%g%s" % (s.z, s.m, "_H%g%s" % (s.helix_deg, s.hand[0].upper()) if s.helix_deg else "")), body, meta)


def timing_pulley(z, pitch=2.0, width=6.0, bore=5.0, flange=True, belt="GT2"):
    """Polea dentada aproximada (GT2: paso 2 mm, PLD 0.254 mm; MXL: paso 2.032). Ranuras semicirculares; marcada aprox."""
    pld = {"GT2": 0.254, "MXL": 0.254}.get(belt, 0.254)
    od = z * pitch / math.pi - 2 * pld
    groove_r = 0.555 if belt == "GT2" else 0.51
    body = cq.Workplane("XY").circle(od / 2).extrude(width)
    body = body.cut(cq.Workplane("XY").polarArray(od / 2, 0, 360, z).circle(groove_r).extrude(width))
    if flange:
        for zz in (-1.0, width):
            body = body.union(cq.Workplane("XY").workplane(offset=zz).circle(od / 2 + 1.2).extrude(1.0))
    body = body.cut(cq.Workplane("XY").workplane(offset=-1.1).circle(bore / 2).extrude(width + 2.3))
    return Part("PULLEY_%s_z%d" % (belt, z), body, {"kind": "timing_pulley", "tooth_type": "timing_" + belt, "z": z, "pitch": pitch,
                                                 "od": round(od, 3), "approx": True})
