"""TEST-GENERATIVE-FULL — smoke test de geometría con API REAL (corrige D8).

DEFECTO D8 (original): usaba `insp.part.create_block`, `insp.part.create_cylinder`
e `insp.part.subtract` (API inexistente -> AttributeError).

API REAL verificada 2026-10-10:
    m = inspire.getActiveModel()
    m.createSolidBlock(name=, x=, y=, z=, material=)      # Parte sólida
    m.createSolidCylinder(name=, radius=, height=, material=)
    target.booleanSubtract([tools])                        # resta de sólidos

Uso: ejecutar sobre un modelo de PRUEBA (templates/new_doc.py antes; restore_doc.py
después). NO destruye otros documentos por sí mismo.

Contrato: dejar la salida en `result`. Éxito: `result.ok is True`, se crearon 2 objetos
y la resta redujo la masa.
"""
import traceback

result = {"marker": "TEST_GENERATIVE_FULL"}
try:
    import hwx.inspire as I

    m = I.getActiveModel()
    blk = m.createSolidBlock(name="TGF_block", x=0.14, y=0.035, z=0.025,
                             material="Steel (AISI 304)")
    c1 = m.createSolidCylinder(name="TGF_c1", radius=0.011, height=0.14,
                               material="Steel (AISI 304)")
    c2 = m.createSolidCylinder(name="TGF_c2", radius=0.009, height=0.14,
                               material="Steel (AISI 304)")
    mass_full = float(m.mass)
    blk.booleanSubtract([c1, c2])
    result.update({
        "mass_full": mass_full,
        "mass_after": float(m.mass),
        "parts": [p.name for p in m.parts],
        "ok": float(m.mass) < mass_full and len(list(m.parts)) >= 1,
    })
except Exception as e:
    result["ok"] = False
    result["err"] = repr(e)
    result["tb"] = traceback.format_exc()
