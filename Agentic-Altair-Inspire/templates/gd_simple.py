"""Template GD-SIMPLE (API real verificada 2026-10-10).

Ejemplo minimo: crear un bloque con el API real de Inspire 2026.
NO existe insp.part.create_block(size=, center=); el API real es
inspire.createSolidBlock(name=, x=, y=, z=, material=, color=) con dimensiones
por eje, centrado en X,Y y asentado en Z=0..h. Unidades MKS (metros).

Ejecutar via bridge:  python %TEMP%\\pmrpc.py exec --code-file <este archivo>
"""
import json
import traceback

result = {"marker": "GD_SIMPLE"}
try:
    m = inspire.getModel()
    for p in list(m.parts):
        p.destroy()

    beam = inspire.createSolidBlock(name="Beam", x=0.08, y=0.02, z=0.01,
                                    material="Steel (AISI 304)")
    result["part"] = beam.name
    result["mass_kg"] = float(m.mass)
    result["volume_m3"] = float(m.volume)
    result["ok"] = True
except Exception as e:
    result["ok"] = False
    result["err"] = repr(e)
    result["tb"] = traceback.format_exc()

print(json.dumps(result, indent=2, default=str))
