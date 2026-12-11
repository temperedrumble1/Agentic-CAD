"""Template GD-VERIFY (API real verificada 2026-10-10).

Verifica estructuralmente el cuerpo optimizado re-analizandolo con OptiStruct.
El cuerpo suavizado NO tiene caras planas -> no se pueden re-aplicar BCs por cara;
se usa run.reanalyze(density=...), que re-mapea las BCs originales.

HALLAZGO CRITICO: el resultado depende del umbral `density`. Verificado 2026-10-10:
  density=0.5  -> WARNING #3400 Singularity (7 DOFs) -> INVALIDO
  density=0.75 -> desplazamiento absurdo (~4e6 m)    -> INVALIDO
  density=0.9  -> 14 DOFs singulares                 -> INVALIDO
  density=0.3  -> solve LIMPIO, fisicamente coherente -> VALIDO

Este template usa density=0.3 y ADEMAS valida el .out del solver (no confiar solo
en las metricas). Ejecutar via bridge:
    python %TEMP%\\pmrpc.py exec --code-file <este archivo>
"""
import json
import os
import re
import time
import traceback

OUT = os.path.join(os.environ.get("TEMP", "."), "gd_verify_result.json")
DENSITY = 0.3

result = {"marker": "GD_VERIFY", "density": DENSITY}


def dump(obj):
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=2, default=str)


try:
    from hwx.inspire import TopologyOptimization, gui, usingUnits

    m = inspire.getModel()
    run = m.getChildren(type=TopologyOptimization)[-1]

    t0 = time.time()
    with gui.waitCursor(message="Reanalyzing..."):
        analysis = run.reanalyze(density=DENSITY)
    result["reanalyze_s"] = round(time.time() - t0, 1)
    wd = str(getattr(analysis, "workingDir", ""))
    result["workingDir"] = wd

    try:
        analysis.importResults()
    except Exception as e:
        result["import_err"] = repr(e)

    try:
        res = analysis.openResults()
        with usingUnits("gui"):
            result["displacement"] = str(res.getMinMax(0, "Displacement", units=True))
            result["von_mises"] = str(res.getMinMax(0, "von Mises Stress", units=True))
            result["fos"] = str(res.getMinMax(0, "Factor of Safety", units=True))
    except Exception as e:
        result["res_err"] = repr(e)

    # --- validacion del log del solver (obligatoria) ---
    out = os.path.join(wd, "optiAnalysis.out")
    if os.path.exists(out):
        txt = open(out, encoding="utf-8", errors="replace").read()
        m1 = re.search(r"Singularity detected at following (\d+) DOFs", txt)
        result["singular_dofs"] = m1.group(1) if m1 else "none"
        m2 = re.search(r"Sum-App\.\s+([-0-9.E+]+)\s+([-0-9.E+]+)\s+([-0-9.E+]+)", txt)
        result["sum_app_force"] = list(m2.groups()) if m2 else None
        result["warn_rigid"] = "compliance is negative or large" in txt
        result["warn_residual"] = "Residual Energy Ratio" in txt
    result["valid"] = (
        result.get("singular_dofs") == "none"
        and not result.get("warn_rigid")
        and not result.get("warn_residual")
    )
    result["ok"] = True
except Exception as e:
    result["ok"] = False
    result["err"] = repr(e)
    result["tb"] = traceback.format_exc()

dump(result)
print(json.dumps(result, indent=2, default=str))
