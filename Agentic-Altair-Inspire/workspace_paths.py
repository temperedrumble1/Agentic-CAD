"""Resolución CENTRALIZADA de rutas del workspace (corrige defecto D2).

REGLA ÚNICA (determinista, independiente del cwd):
    WORKSPACE_ROOT = AGENTIC_INSPIRE_ROOT (env; antes PMTVA_ROOT) o la raíz del workspace derivada de este archivo
    RUNS_ROOT      = AGENTIC_INSPIRE_RUNS (env; antes PMTVA_RUNS) o WORKSPACE_ROOT/runs
    LIVE_ACCEPTANCE= RUNS_ROOT/live_acceptance

Layout de referencia:
    <WORKSPACE_ROOT>/Agentic-CAD/Agentic-Altair-Inspire/workspace_paths.py   (este archivo)
    <WORKSPACE_ROOT>/Agentic-CAD/Agentic-Altair-Inspire/...  (repo)
    <WORKSPACE_ROOT>/runs/live_acceptance/<mision>/          (evidencia real)

Por qué: la evidencia real vive en `<RUNS_ROOT>` (fuera del repo), pero algunos
documentos/plantillas usaban rutas relativas al repo -> dependían del cwd y no
resolvían a los artefactos reales. Con este módulo la ruta se resuelve SIEMPRE igual,
se invoque desde donde se invoque.

Compatible hacia atrás: `repo_runs()` apunta a <repo>/runs (ubicación local legada) y
`resolve_evidence()` prefiere RUNS_ROOT y cae a repo/runs si el primero no existe.

No mueve ni borra evidencia histórica. Solo resuelve rutas.
"""
import os
from pathlib import Path

_FILE = Path(__file__).resolve()
def _env(nuevo, viejo):
    """Variable AGENTIC_INSPIRE_* con fallback a la antigua PMTVA_*."""
    return os.environ.get(nuevo) or os.environ.get(viejo)


REPO_ROOT = Path(_env("AGENTIC_INSPIRE_REPO", "PMTVA_REPO") or _FILE.parent)


def _derive_workspace_root():
    env = _env("AGENTIC_INSPIRE_ROOT", "PMTVA_ROOT")
    if env:
        return Path(env).resolve()
    # Este archivo está en la raíz del repo (<WS>/Agentic-CAD/Agentic-Altair-Inspire).
    # Damos prioridad a un ancestro que contenga `runs` y `Agentic-CAD`.
    for cand in REPO_ROOT.parents:
        if (cand / "Agentic-CAD").is_dir():
            return cand
    # fallback: abuelo del repo
    return REPO_ROOT.parents[1] if len(REPO_ROOT.parents) > 1 else REPO_ROOT


WORKSPACE_ROOT = _derive_workspace_root()
RUNS_ROOT = Path(_env("AGENTIC_INSPIRE_RUNS", "PMTVA_RUNS") or (WORKSPACE_ROOT / "runs"))
LIVE_ACCEPTANCE = RUNS_ROOT / "live_acceptance"
REPO_RUNS = REPO_ROOT / "runs"


def runs_root():
    return RUNS_ROOT


def live_acceptance_dir():
    return LIVE_ACCEPTANCE


def mission_dir(name, create=True):
    """Directorio de evidencia para una misión, bajo runs/live_acceptance/<name>."""
    d = LIVE_ACCEPTANCE / name
    if create:
        d.mkdir(parents=True, exist_ok=True)
    return d


def repo_runs(create=True):
    if create:
        REPO_RUNS.mkdir(parents=True, exist_ok=True)
    return REPO_RUNS


def resolve_evidence(*parts, must_exist=False):
    """Resuelve evidencia: prefiere RUNS_ROOT; cae a <repo>/runs (compat legada)."""
    rel = Path(*[str(p) for p in parts]) if parts else Path()
    primary = RUNS_ROOT / rel
    if primary.exists() or not must_exist:
        return primary
    legacy = REPO_RUNS / rel
    return legacy if legacy.exists() else primary


def describe():
    return {
        "file": str(_FILE),
        "cwd": os.getcwd(),
        "REPO_ROOT": str(REPO_ROOT),
        "WORKSPACE_ROOT": str(WORKSPACE_ROOT),
        "RUNS_ROOT": str(RUNS_ROOT),
        "LIVE_ACCEPTANCE": str(LIVE_ACCEPTANCE),
        "REPO_RUNS": str(REPO_RUNS),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(describe(), indent=2))
