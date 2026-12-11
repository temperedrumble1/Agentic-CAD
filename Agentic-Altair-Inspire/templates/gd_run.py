"""Template GD-RUN (API real verificada 2026-10-10).

Corre la optimizacion topologica (OptiStruct) sobre el design space y mide la
reduccion de masa. Ejecutar via bridge:
    $env:PMRPC_TO='120'
    python %TEMP%\\pmrpc.py exec --code-file <este archivo>

IMPORTANTE: el run tarda ~140 s > timeout fijo del bridge (120 s). El bridge NO
re-ejecuta; el job termina y se detecta por `job_late_done` en
%TEMP%\\agentic_inspire_bridge_plugin.log. La salida se escribe a archivo al terminar.

Contrato: dejar la salida en `result`.
"""
import json
import os
import time
import traceback

OUT = os.path.join(os.environ.get("TEMP", "."), "gd_run_result.json")
MASS_PERCENT = 30.0            # fraccion de masa objetivo (%)
MIN_THICK = 0.004              # m, espesor minimo de miembros
MESH = "8 mm"                  # MeshControl para acelerar (None para omitir)
RUN_NAME = "GD_Cantilever_Mass30_v2"

result = {"marker": "GD_RUN", "mass_percent": MASS_PERCENT, "run_name": RUN_NAME}


def dump(obj):
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=2, default=str)


try:
    from hwx.inspire import TopologyOptimization, MeshControl, gui

    m = inspire.getModel()
    try:
        m.switchToDesignParts()
    except Exception as e:
        result["switch_design_err"] = repr(e)

    ds = m.getChild("DesignSpace")

    if MESH:
        try:
            mc = inspire.MeshControl(MESH, parts=ds, name="MC_coarse")
            result["meshcontrol"] = getattr(mc, "name", "MC")
        except Exception as e:
            result["meshcontrol_err"] = repr(e)

    params = TopologyOptimization.Params()
    params.runName = RUN_NAME
    # defaults reales: objective='MAXIMIZE_STIFFNESS', speedAccuracy='FASTER'
    # ojo: NO asignar dict a massTarget/safetyFactor (ver docs/GENERATIVE_DESIGN.md)
    params.massTarget.percent = MASS_PERCENT
    params.thicknessConstraints.min = MIN_THICK
    result["params_repr"] = repr(params)

    result["mass_before_kg"] = float(m.mass)

    t0 = time.time()
    try:
        with gui.waitCursor(message="Optimizing..."):
            run = TopologyOptimization(params)          # BLOQUEANTE
        result["elapsed_s"] = round(time.time() - t0, 1)
        result["status"] = str(getattr(run, "status", None))
        result["solver_type"] = str(getattr(run, "solverType", None))
        result["run_name_full"] = getattr(run, "name", None)

        run.importResults()                              # materializa el cuerpo
        try:
            m.switchToOptimizedParts(run.name)
        except Exception:
            pass
        result["mass_optimized_kg"] = float(m.mass)
        result["volume_optimized_m3"] = float(m.volume)
        if result["mass_before_kg"]:
            result["reduction_pct"] = round(
                100.0 * (result["mass_before_kg"] - result["mass_optimized_kg"])
                / result["mass_before_kg"], 2)
    except Exception as e:
        result["elapsed_s"] = round(time.time() - t0, 1)
        result["run_err"] = repr(e)
        result["run_tb"] = traceback.format_exc()

    try:
        inspire.fitView()
    except Exception:
        pass
    result["ok"] = result.get("status") == "SUCCESS"
except Exception as e:
    result["ok"] = False
    result["err"] = repr(e)
    result["tb"] = traceback.format_exc()

with open(OUT, "w", encoding="utf-8") as fh:
    json.dump(result, fh, indent=2, default=str)
print(json.dumps(result, indent=2, default=str))
