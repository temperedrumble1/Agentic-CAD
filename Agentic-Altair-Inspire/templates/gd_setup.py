"""Template GD-SETUP (API real verificada 2026-10-10).

Crea el design space, material y condiciones de frontera para un voladizo.
Ejecutar vía bridge:  python %TEMP%\\pmrpc.py exec --code-file <este archivo>
El ejecutor DEBE dejar su salida en la variable `result`.
Unidades MKS (geometria en METROS).

Parametros (editar segun el caso):
"""
import json
import os
import traceback

# --- parametros ---
OUT = os.path.join(os.environ.get("TEMP", "."), "gd_setup_result.json")
NAME = "DesignSpace"
F = 200.0                      # N, direccion -Z en el extremo libre
L, B, H = 0.2, 0.06, 0.06      # m  (largo X, ancho Y, alto Z)
MAT = "Steel (AISI 304)"

result = {"marker": "GD_SETUP", "name": NAME, "F": F, "L": L, "B": B, "H": H, "material": MAT}


def dump(obj):
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=2, default=str)


try:
    # `inspire` ya esta disponible en el namespace del bridge; import explicito por claridad
    from hwx.inspire import Constraint, Force  # noqa: F401

    m = inspire.getModel()
    for p in list(m.parts):
        p.destroy()

    # bloque: dimensiones por eje, centrado en X,Y, asentado en Z=0..H
    ds = inspire.createSolidBlock(name=NAME, x=L, y=B, z=H, material=MAT)
    ds.designSpace = True

    # caras planas por normal
    planar = [f for f in ds.features if type(f).__name__ == "FeaturePlanar"]
    face_fixed = min([f for f in planar if f.normal[0] < -0.9], key=lambda f: f.location[0])
    face_free = max([f for f in planar if f.normal[0] > 0.9], key=lambda f: f.location[0])

    support = Constraint(face_fixed, loadCase="current")
    support.fixed = True
    force = Force(face_free, direction=[0.0, 0.0, -1.0], magnitude=F, loadCase="current")
    m.loads.extend([support, force])

    try:
        m.switchToDesignParts()
    except Exception as e:
        result["switch_design_err"] = repr(e)

    result["mass_kg"] = float(m.mass)
    result["volume_m3"] = float(m.volume)
    result["loads"] = [type(x).__name__ + ":" + x.name for x in m.loads]
    try:
        inspire.fitView()
    except Exception:
        pass
    result["ok"] = True
except Exception as e:
    result["ok"] = False
    result["err"] = repr(e)
    result["tb"] = traceback.format_exc()

dump(result)
print(json.dumps(result, indent=2, default=str))
