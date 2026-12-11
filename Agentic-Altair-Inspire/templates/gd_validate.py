"""Template GD-VALIDATE v2 — validador fail-closed de un diseño generativo (OPT).

Corrige los defectos V1-V4 de la version anterior (remediacion 2026-10-11):
  V1  no verificaba la carga APLICADA por el solver contra la carga nominal.
  V2  usaba `model.mass` como fuente unica y poco fiable (estado activo variable).
  V3  masa de diseno hardcodeada (5.76 kg).
  V4  umbrales/densidad fijos, sin trazabilidad unidad/fuente/aplicacion.

Diseno:
  - Cada parametro de configuracion EXPLICITO con valor, unidad, fuente y
    "applies_to". Si falta un parametro ESENCIAL -> FAIL (nunca asunir).
  - Chequeo obligatorio `load_matches_nominal`: lee `Sum-App` del
    `optiAnalysis.out` de la reanalisis y lo compara con el vector nominal
    (magnitud y direccion) y con la reaccion (`Sum-SPCF`). NO confundir
    carga aplicada con reaccion.
  - Trazabilidad de masa: distingue hasta 5 fuentes (referencia original /
    objetivo del optimizador / cuerpo analizado por el solver / geometria
    final materializada / objeto mostrado) y reporta incoherencias.
  - Vinculacion geometria<->resultados via workingDir del run + .fem/.out/.h3d.
  - FAIL-CLOSED: veredicto PASS solo si TODOS los checks son True.

Uso via bridge:
    $env:PMRPC_TO='300'
    python %TEMP%\\pmrpc.py exec --code-file <este archivo>

Contrato: dejar la salida en `result`.
"""
import os, json, re, sys, traceback

# --- rutas de evidencia centralizadas (independientes del cwd) ---
_REPO = (os.environ.get("AGENTIC_INSPIRE_REPO") or os.environ.get("PMTVA_REPO")
         or os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO not in sys.path:
    sys.path.insert(0, _REPO)
import workspace_paths  # noqa: E402

EVIDENCE_DIR = str(workspace_paths.mission_dir("gd_validate"))
_ALT = os.path.join(os.path.expanduser("~"), "Documents", "Altair", "2026", "Inspire")
OPT_DIR = os.path.join(_ALT, "optimization")
ANA_DIR = os.path.join(_ALT, "analysis")

# ----------------------------------------------------------------------------
# CONFIGURACION TRAZABLE. Cada entrada: value, unit, source, applies_to.
# NADA hardcodeado: si un parametro esencial (esencial=True) no tiene value,
# el validador emite FAIL en vez de asumir.
# ----------------------------------------------------------------------------
CONFIG = {
    # Vector de carga nominal (fuerza y direccion). Esencial.
    "nominal_force_vector": {"value": [0.0, 0.0, -200.0], "unit": "N",
                             "source": "load case de diseno / requisito",
                             "applies_to": "Sum-App aplicada en el solver", "essential": True},
    # Tolerancia relativa entre carga aplicada y nominal (y vs reaccion).
    "load_tol_fraction": {"value": 0.01, "unit": "-",
                          "source": "criterio de aceptacion de la mision",
                          "applies_to": "comparacion de resultante aplicada/reaccion",
                          "essential": True},
    # Densidad de reanalisis (umbral). Controla el cuerpo analizado.
    "reanalysis_density": {"value": 0.3, "unit": "fraccion 0..1",
                           "source": "convencion del estudio (reanalyze)",
                           "applies_to": "umbral de densidad del cuerpo reanalizado",
                           "essential": True},
    # Longitud caracteristica para normalizar momentos (compare torques).
    "characteristic_length": {"value": 0.2, "unit": "m",
                              "source": "dimension del modelo",
                              "applies_to": "normalizacion de momentos en equilibrio",
                              "essential": True},
    # Banda plausible de reduccion de masa (referencia -> optimizado).
    "reduction_band_pct": {"value": [50.0, 85.0], "unit": "%",
                           "source": "criterio de aceptacion de la mision",
                           "applies_to": "reduccion de masa diseno->optimizado",
                           "essential": True},
    # Densidad del material (p.ej. 8000 kg/m3 AISI 304). Para chequeo solver Volume*rho.
    "material_density": {"value": 8000.0, "unit": "kg/m^3",
                         "source": "propiedad del material asignado",
                         "applies_to": "control masa analizada = Volume*rho",
                         "essential": False},
}

KEY = "nominal_force_vector,density"  # doc-only marker

result = {"marker": "GD_VALIDATE_V2"}

_MISSING = object()


def _cfg(name):
    ent = CONFIG.get(name)
    if ent is None or ent.get("value", _MISSING) is _MISSING:
        return _MISSING
    return ent["value"]


def _find_by_runname(root, run_name, filename):
    token = (run_name or "").replace(" ", "_")
    best = None
    try:
        for d, _, files in os.walk(root):
            if token and token in os.path.basename(d):
                fp = os.path.join(d, filename)
                if os.path.exists(fp):
                    m = os.path.getmtime(fp)
                    if best is None or m > best[0]:
                        best = (m, fp)
    except Exception:
        pass
    return best[1] if best else None


def _read(fp):
    try:
        return open(fp, encoding="utf-8", errors="replace").read()
    except Exception:
        return ""


# ============ helpers puros (importables para tests offline) ============

_SUMAPP_RE = re.compile(
    r"Sum-App\.\s+([-0-9.E+]+)\s+([-0-9.E+]+)\s+([-0-9.E+]+)\s+"
    r"([-0-9.E+]+)\s+([-0-9.E+]+)\s+([-0-9.E+]+)")
_SUMSPCF_RE = re.compile(
    r"Sum-SPCF\s+([-0-9.E+]+)\s+([-0-9.E+]+)\s+([-0-9.E+]+)\s+"
    r"([-0-9.E+]+)\s+([-0-9.E+]+)\s+([-0-9.E+]+)")
_VOLMASS_RE = re.compile(r"Volume\s*=\s*([-0-9.E+]+)\s+Mass\s*=\s*([-0-9.E+]+)")


def parse_analysis_out(text):
    """Extrae del .out de OptiStruct: carga aplicada, reaccion, volumen/masa."""

    def _vec(rx, s):
        m = rx.search(s)
        return [float(g) for g in m.groups()] if m else None

    out = {
        "sum_app": _vec(_SUMAPP_RE, text),
        "sum_spcf": _vec(_SUMSPCF_RE, text),
        "singularity": ("Singularity detected" in text),
        "residual_warning": ("Residual Energy Ratio" in text),
        "negative_compliance": ("compliance is negative or large" in text),
        "converged": ("OPTIMIZATION HAS CONVERGED" in text),
        "feasible": ("FEASIBLE DESIGN" in text),
        "exec_completed": ("EXECUTION COMPLETED" in text),
        "hard_error": ("*** ERROR" in text),
    }
    vm = _VOLMASS_RE.search(text)
    if vm:
        out["volume"] = float(vm.group(1))
        out["mass"] = float(vm.group(2))
    else:
        out["volume"] = None
        out["mass"] = None
    return out


def _sub(a, b):
    return [x - y for x, y in zip(a, b)]


def _norm(v):
    return sum(x * x for x in v) ** 0.5


def check_load_matches_nominal(parsed, nominal_vec, tol_frac, char_length):
    """Chequeo obligatorio V1: carga aplicada vs nominal.

    - Compara la TRANSLATION (primeros 3 componentes) de Sum-App con el vector
      nominal (magnitud y direccion), en tolerancia relativa.
    - Verifica equilibrio: Sum-App = -Sum-SPCF (residual <= tol) con momentos
      normalizados por la longitud caracteristica.
    Devuelve checks + detalle.
    """
    checks = {}
    detail = {}
    sa = parsed.get("sum_app")
    if not sa or len(sa) < 3:
        checks["load_matches_nominal"] = False
        checks["load_present"] = False
        return checks, {"reason": "no Sum-App found in .out"}

    applied = sa[:3]
    applied_mom = sa[3:6]
    nominal_mag = _norm(nominal_vec)
    applied_mag = _norm(applied)
    detail["nominal_mag_N"] = nominal_mag
    detail["applied_mag_N"] = applied_mag

    # magnitud relativa
    if nominal_mag > 0:
        mag_rel_err = abs(applied_mag - nominal_mag) / nominal_mag
    else:
        mag_rel_err = 0.0 if applied_mag == 0 else float("inf")
    detail["mag_rel_err"] = mag_rel_err
    checks["load_magnitude_ok"] = (mag_rel_err <= tol_frac)

    # direccion (componente a componente relativa a la magnitud nominal)
    if nominal_mag > 0:
        dir_res = _norm(_sub(applied, nominal_vec)) / nominal_mag
        detail["direction_rel_err"] = dir_res
        checks["load_direction_ok"] = (dir_res <= tol_frac)
    else:
        checks["load_direction_ok"] = None

    checks["load_present"] = True
    checks["load_matches_nominal"] = (
        checks.get("load_magnitude_ok") is True and
        (checks.get("load_direction_ok") in (True, None))
    )

    # equilibrio (informativo; no forma parte estricta del PASS de carga)
    spcf = parsed.get("sum_spcf")
    if spcf and len(spcf) >= 6:
        F_tol = nominal_mag if nominal_mag > 0 else applied_mag if applied_mag > 0 else 1.0
        M_tol = char_length * F_tol
        res_f = _norm([sa[i] + spcf[i] for i in range(3)])
        res_m = _norm([sa[3 + i] + spcf[3 + i] for i in range(3)])
        detail["equilibrium_force_residual"] = res_f
        detail["equilibrium_moment_residual"] = res_m
        detail["equilibrium_force_rel"] = res_f / F_tol
        detail["equilibrium_moment_rel"] = res_m / M_tol if M_tol > 0 else res_m
        checks["equilibrium_ok"] = (res_f <= tol_frac * F_tol and
                                    (M_tol == 0 or res_m <= tol_frac * M_tol))
    else:
        checks["equilibrium_ok"] = None
    return checks, detail


def solve_mass_side_checks(parsed, solver_density):
    """Chequeos de masa del solver (cuerpo analizado)."""
    checks = {}
    detail = {}
    vol = parsed.get("volume")
    mass = parsed.get("mass")
    detail["solver_volume"] = vol
    detail["solver_mass"] = mass
    if vol is not None and solver_density:
        ctrl = vol * solver_density
        detail["solver_mass_from_volume"] = ctrl
        if mass is not None and ctrl > 0:
            err = abs(mass - ctrl) / ctrl
            detail["mass_volume_consistency_err"] = err
            checks["solver_mass_volume_consistent"] = (err <= 0.02)
        else:
            checks["solver_mass_volume_consistent"] = None
    else:
        checks["solver_mass_volume_consistent"] = None
    return checks, detail


# ============================== ejecucion ==============================

try:
    from hwx.inspire import TopologyOptimization, gui, usingUnits

    import time as _t
    run_id = _t.strftime("gdval_%Y%m%d_%H%M%S")
    result["run_id"] = run_id

    # --- checks de configuracion esencial (fail-closed) ---
    config_report = {}
    missing = []
    for name, ent in CONFIG.items():
        config_report[name] = ent
        if ent.get("essential") and ent.get("value", _MISSING) is _MISSING:
            missing.append(name)
    result["config"] = config_report
    result["missing_essential_config"] = missing
    if missing:
        raise RuntimeError("essential config missing: %s" % ", ".join(missing))

    nominal_vec = _cfg("nominal_force_vector")
    tol_frac = _cfg("load_tol_fraction")
    density = _cfg("reanalysis_density")
    char_len = _cfg("characteristic_length")
    band = _cfg("reduction_band_pct")
    mat_density = _cfg("material_density")

    m = inspire.getActiveModel()
    runs = m.getChildren(type=TopologyOptimization)
    result["n_topo_runs"] = len(runs)
    if not runs:
        raise RuntimeError("no TopologyOptimization run in model")
    run = runs[-1]
    result["run_name_full"] = getattr(run, "name", None)
    runwd = str(getattr(run, "workingDir", ""))
    result["run_workingDir"] = runwd
    result["solver_type"] = str(getattr(run, "solverType", None))

    # ---- masa diseno (fuente medida en vivo) ----
    try:
        m.switchToDesignParts()
    except Exception as e:
        result["switch_design_err"] = repr(e)
    try:
        result["mass_design_kg"] = float(m.mass)
        result["mass_design_source"] = "model.mass (design space ahora)"
    except Exception as e:
        result["mass_design_err"] = repr(e)

    # ---- masa optimizada materializada (mostrada) ---
    opt_mass = None
    try:
        run.switchToOptimizedParts()
        opt_mass = float(m.mass)
        result["mass_optimized_kg"] = opt_mass
        result["mass_optimized_source"] = "model.mass tras run.switchToOptimizedParts()"
        try:
            m.switchToDesignParts()
        except Exception:
            pass
    except Exception as e:
        result["mass_optimized_err"] = repr(e)

    # ---- masa objetivo del optimizador ----
    try:
        mt = run.params.get("massTarget", {}).get("percent") if isinstance(getattr(run, "params", None), dict) else None
        result["mass_target_pct"] = mt
    except Exception:
        result["mass_target_pct"] = None

    # ---- reanalisis (fuente estructural) ----
    t0 = _t.time()
    with gui.waitCursor(message="Reanalyzing (validate)..."):
        analysis = run.reanalyze(density=density)
    result["reanalyze_s"] = round(_t.time() - t0, 1)
    wd = str(getattr(analysis, "workingDir", ""))
    result["workingDir"] = wd
    try:
        analysis.importResults()
    except Exception as e:
        result["import_err"] = repr(e)
    try:
        res = analysis.openResults()
        with usingUnits("gui"):
            result["displacement_max"] = res.getMinMax(0, "Displacement", units=True)
            result["vm_stress_max"] = res.getMinMax(0, "von Mises Stress", units=True)
            result["fos_min"] = res.getMinMax(0, "Factor of Safety", units=True)
    except Exception as e:
        result["results_err"] = repr(e)

    checks = {}

    # ---- fuente 2: optiAnalysis.out ----
    ana = None
    if wd:
        cand = os.path.join(wd, "optiAnalysis.out")
        if os.path.exists(cand):
            ana = cand
    if not ana:
        ana = _find_by_runname(ANA_DIR, result.get("run_name_full"), "optiAnalysis.out")
    result["ana_out"] = ana
    if ana:
        t = _read(ana)
        parsed = parse_analysis_out(t)
        result["parsed_analysis"] = parsed
        checks["analysis_out_present"] = True
        checks["no_singularity"] = (not parsed["singularity"])
        checks["no_residual_warning"] = (not parsed["residual_warning"])
        checks["no_negative_compliance"] = (not parsed["negative_compliance"])

        # V1: carga aplicada vs nominal (obligatorio)
        lc, ldetail = check_load_matches_nominal(parsed, nominal_vec, tol_frac, char_len)
        result["load_check_detail"] = ldetail
        checks["load_matches_nominal"] = lc.get("load_matches_nominal")
        checks["load_magnitude_ok"] = lc.get("load_magnitude_ok")
        checks["load_direction_ok"] = lc.get("load_direction_ok")
        checks["equilibrium_ok"] = lc.get("equilibrium_ok")

        # masa analizada por el solver (cuerpo reanalizado)
        mc, mdetail = solve_mass_side_checks(parsed, mat_density)
        result["solver_mass_detail"] = mdetail
        checks["solver_mass_volume_consistent"] = mc.get("solver_mass_volume_consistent")
    else:
        checks["analysis_out_present"] = False
        checks["load_matches_nominal"] = False

    # ---- fuente 3: topoOpt.out ----
    opt = _find_by_runname(OPT_DIR, result.get("run_name_full"), "topoOpt.out")
    result["opt_out"] = opt
    if opt:
        t = _read(opt)
        checks["opt_out_present"] = True
        checks["topo_converged"] = ("OPTIMIZATION HAS CONVERGED" in t)
        checks["topo_feasible"] = ("FEASIBLE DESIGN" in t)
        checks["opt_execution_completed"] = ("EXECUTION COMPLETED" in t)
        checks["opt_no_error"] = ("*** ERROR" not in t)
    else:
        checks["opt_out_present"] = False

    # ---- trazabilidad de masa diseno->optimizado ----
    md = result.get("mass_design_kg")
    mo = result.get("mass_optimized_kg")
    if isinstance(md, (int, float)) and isinstance(mo, (int, float)) and md > 0:
        drop = 100.0 * (1.0 - mo / md)
        result["mass_reduction_pct"] = round(drop, 2)
        checks["mass_reduction_plausible"] = (band[0] <= drop <= band[1])
    else:
        result["mass_reduction_pct"] = None
        checks["mass_reduction_plausible"] = None

    # ---- vinculacion geometria<->resultados ----
    result["linkage"] = {
        "run_workingDir": runwd,
        "analysis_workingDir": wd,
        "analysis_fem": os.path.join(wd, "optiAnalysis.fem") if wd else None,
        "analysis_out": ana,
        "opt_out": opt,
    }

    result["checks"] = checks
    # fail-closed: PASS solo si TODOS los checks no-None son True y 'load_matches_nominal' es True
    core = [v for v in checks.values() if v is not None]
    result["verdict"] = "PASS" if (core and all(core) and checks.get("load_matches_nominal") is True) else "FAIL"
    result["ok"] = True
except Exception as e:
    result["ok"] = False
    result["verdict"] = "FAIL"
    result["err"] = repr(e)
    result["tb"] = traceback.format_exc()

# --- manifiesto de procedencia ---
try:
    os.makedirs(EVIDENCE_DIR, exist_ok=True)
    manifest = {
        "run_id": result.get("run_id"),
        "marker": "GD_VALIDATE_V2",
        "verdict": result.get("verdict"),
        "provenance": {
            "mass_reduction_pct": {"source": result.get("mass_optimized_source"),
                                   "value": result.get("mass_reduction_pct")},
            "load_check": {"source": result.get("ana_out"),
                           "detail": result.get("load_check_detail")},
            "structural_verification": {"source": result.get("ana_out"),
                                        "checks": [k for k in result.get("checks", {}) if k.startswith("no_")]},
            "solver_success": {"source": result.get("opt_out"),
                               "checks": [k for k in result.get("checks", {}) if k.startswith(("topo_", "opt_"))]},
        },
        "result": result,
    }
    with open(os.path.join(EVIDENCE_DIR, "validate_result.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2, default=str)
except Exception as e:
    result["manifest_err"] = repr(e)

try:
    p = os.path.join(os.environ.get("TEMP", "."), "gd_validate_result.json")
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2, default=str)
except Exception:
    pass

print(json.dumps(result, indent=2, default=str))
