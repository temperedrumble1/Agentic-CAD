"""GEOM-COMPLEX — geometría compleja con API REAL (corrige D8).

DEFECTO D8 (original): usaba `insp.part.create_block(...)`, `insp.part.create_cylinder`
e `insp.part.subtract(...)`, que NO existen (AttributeError). `hwx.inspire` no tiene
`part` ni esas funciones.

API REAL verificada 2026-10-10 (sesión viva pid 9512):
    m = inspire.getActiveModel()
    blk = m.createSolidBlock(name=..., x=, y=, z=, material=...)      # -> Part (x,y,z = tamaño)
    cyl = m.createSolidCylinder(name=..., radius=, height=, material=...)  # -> Part
    blk.booleanSubtract(tools, keepTools=False, removeImprints=True)  # bloque MENOS tools -> Part

Uso (NO destructivo respecto a otros documentos si se corre en un modelo NUEVO):
    python %TEMP%\\pmrpc.py exec --code-file templates/new_doc.py   # backup + reset
    python %TEMP%\\pmrpc.py exec --code-file templates/geom_complex.py
    python %TEMP%\\pmrpc.py exec --code-file templates/restore_doc.py

Contrato: dejar la salida en `result`. Verificado midiendo `model.mass` y nº de partes.
Éxito: `result.ok is True` y la masa baja respecto del bloque inicial (se restó material).
"""
import traceback

result = {"marker": "GEOM_COMPLEX"}
try:
    import hwx.inspire as I

    m = I.getActiveModel()
    parts0 = len(list(m.parts))

    blk = m.createSolidBlock(name="GC_block", x=0.10, y=0.05, z=0.03,
                             material="Steel (AISI 304)")
    mass_block = float(m.mass)
    c1 = m.createSolidCylinder(name="GC_c1", radius=0.008, height=0.12,
                               material="Steel (AISI 304)")
    c2 = m.createSolidCylinder(name="GC_c2", radius=0.006, height=0.12,
                               material="Steel (AISI 304)")
    mass_full = float(m.mass)

    blk.booleanSubtract([c1, c2])
    result.update({
        "parts_before": parts0,
        "mass_block": mass_block,
        "mass_full": mass_full,
        "mass_after_subtract": float(m.mass),
        "parts_after": [p.name for p in m.parts],
        "blk_type": type(blk).__name__,
        "ok": float(m.mass) < mass_full,
    })
except Exception as e:
    result["ok"] = False
    result["err"] = repr(e)
    result["tb"] = traceback.format_exc()
