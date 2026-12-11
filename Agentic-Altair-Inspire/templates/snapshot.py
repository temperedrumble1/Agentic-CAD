"""Template SNAPSHOT — captura visual FIABLE del viewport (corrige D1).

Sustituye a la llamada cruda `gui.saveSnapShot(path)` (que devuelve imágenes
obsoletas por caché de buffer, ver `capture.py`). Fuerza `redrawView`
(y opcional `fitView`) antes de capturar y VALIDA la imagen.

Parámetros (JSON) — se leen de la ruta en env `AGENTIC_INSPIRE_SNAP_PARAMS` (o la antigua `PMTVA_SNAP_PARAMS`) o, por defecto,
`%TEMP%\\agentic_inspire_snap_params.json`:
    {
      "path": "C:/ruta/salida.png",   # OBLIGATORIO
      "fit": true,                     # encuadrar objetos (default true)
      "redraw": true,                  # repintar antes de capturar (default true)
      "width": 1200, "height": 800,    # opcionales
      "differ_from": ["<sha256 previo>", ...]   # si coincide -> obsoleta (ok=False)
    }

Contrato exec: deja la salida en `result`.
"""
import json
import os
import sys
import traceback

REPO = (os.environ.get("AGENTIC_INSPIRE_REPO") or os.environ.get("PMTVA_REPO")
        or os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

PARAMS_FILE = os.environ.get("AGENTIC_INSPIRE_SNAP_PARAMS") or os.environ.get("PMTVA_SNAP_PARAMS") or os.path.join(
    os.environ.get("TEMP", "."), "agentic_inspire_snap_params.json")

result = {"marker": "SNAPSHOT", "params_file": PARAMS_FILE}

try:
    import capture as _cap

    params = {}
    if os.path.exists(PARAMS_FILE):
        with open(PARAMS_FILE, "r", encoding="utf-8") as fh:
            params = json.load(fh)
    result["params"] = params

    p = params.get("path")
    if not p:
        raise ValueError("missing 'path' in params")

    info = _cap.capture(
        p,
        fit=params.get("fit", True),
        redraw=params.get("redraw", True),
        process_events=params.get("processEvents", True),
        width=params.get("width"),
        height=params.get("height"),
        differ_from=params.get("differ_from"),
    )
    result.update(info)
    result["ok"] = bool(info.get("ok"))
except Exception as e:
    result["ok"] = False
    result["err"] = repr(e)
    result["tb"] = traceback.format_exc()
