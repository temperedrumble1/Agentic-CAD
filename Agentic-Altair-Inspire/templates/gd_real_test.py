"""Template GD-REAL-TEST (API real verificada 2026-10-10).

Geometria de referencia para un ensayo GD: crea dos bloques con el API real.
El API anterior (insp.part.create_block / create_cylinder / subtract) NO existe
en Inspire 2026. La creacion de solidos verificada es:

    inspire.createSolidBlock(name=, x=, y=, z=, material=, color=)

Las operaciones booleanas (restar/cortar solidos) deben descubrirse contra el
proceso real antes de usarse; no se incluyen aqui para no inventar API.

Ejecutar via bridge:  python %TEMP%\\pmrpc.py exec --code-file <este archivo>
"""
import json
import traceback

result = {"marker": "GD_REAL_TEST"}
try:
    m = inspire.getModel()
    for p in list(m.parts):
        p.destroy()

    part_complex = inspire.createSolidBlock(name="PartComplex", x=0.2, y=0.1, z=0.06,
                                            material="Steel (AISI 304)")
    part_simple = inspire.createSolidBlock(name="PartSimple", x=0.16, y=0.04, z=0.025,
                                           material="Steel (AISI 304)")
    result["parts"] = [p.name for p in m.parts]
    result["mass_kg"] = float(m.mass)
    result["ok"] = True
except Exception as e:
    result["ok"] = False
    result["err"] = repr(e)
    result["tb"] = traceback.format_exc()

print(json.dumps(result, indent=2, default=str))
