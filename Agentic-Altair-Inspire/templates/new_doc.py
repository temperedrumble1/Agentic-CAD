"""Template NEW-DOC — creación NO destructiva de modelo (API real verificada 2026-10-10).

Inspire es de UN solo modelo: `inspire.getModel()` / `getActiveModel()` son
singletons ("Multiple models may be supported in future releases"). Por tanto
"documento nuevo sin destruir el actual" significa:

    1) Persistir el modelo actual  -> model.save(backup.stmod)
    2) Resetear                    -> inspire.newModel()   (deja parts=0)
    3) Al terminar, RESTAURAR      -> inspire.openFile(backup.stmod)

Verificado 2026-10-10 en la sesión viva (pid 9512): tras `newModel()` el modelo
queda vacío (parts=0, mass=0) SIN diálogo modal (porque se guardó antes), y
`openFile(backup)` devuelve exactamente el estado previo (parts/mass idénticos).

Uso vía bridge:
    $env:PMRPC_TO='120'
    python %TEMP%\\pmrpc.py exec --code-file <este archivo>

Contrato: dejar la salida en `result`. Ver docs/GENERATIVE_DESIGN.md §7.

ADVERTENCIA: si NO se llama `model.save(...)` antes de `newModel()` y el modelo
tiene cambios sin guardar, Inspire puede abrir un diálogo modal "guardar cambios?"
que BLOQUEA el MainThread (y el bridge da timeout). Guardar SIEMPRE primero.
"""
import os, json, traceback

BACKUP = os.path.join(os.environ.get("TEMP", "."), "agentic_inspire_model_backup.stmod")
OUT = os.path.join(os.environ.get("TEMP", "."), "new_doc_result.json")
result = {"marker": "NEW_DOC", "backup": BACKUP}


def dump(o):
    try:
        with open(OUT, "w", encoding="utf-8") as fh:
            json.dump(o, fh, indent=2, default=str)
    except Exception:
        pass


try:
    m = inspire.getActiveModel()
    result["file_before"] = m.getFilePath()
    parts = list(m.parts)
    result["parts_before"] = len(parts)
    result["mass_before"] = float(m.mass) if parts else 0.0

    # 1) Persistir el modelo actual (NO destruye el original en disco).
    if parts:
        m.save(BACKUP)
        result["backup"] = BACKUP
        result["backup_written"] = os.path.exists(BACKUP)
        result["backup_size"] = os.path.getsize(BACKUP) if os.path.exists(BACKUP) else None
    else:
        result["backup_written"] = None  # nada que respaldar

    # 2) Modelo nuevo (vacío).
    inspire.newModel()
    m2 = inspire.getActiveModel()
    result["parts_after"] = len(list(m2.parts))
    result["mass_after"] = float(m2.mass) if list(m2.parts) else 0.0

    # Fail-closed: solo OK si el modelo quedó efectivamente vacío.
    result["ok"] = (result["parts_after"] == 0)
except Exception as e:
    result["ok"] = False
    result["err"] = repr(e)
    result["tb"] = traceback.format_exc()

# Escribir a archivo (el flujo largo/polling lee este archivo).
try:
    p = os.path.join(os.environ.get("TEMP", "."), "new_doc_result.json")
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2, default=str)
except Exception:
    pass
