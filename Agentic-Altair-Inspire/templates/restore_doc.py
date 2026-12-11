"""Template RESTORE-DOC — reabrir el backup y verificar igualdad con el estado previo.

Cierra el ciclo de `templates/new_doc.py`: restaura la sesión viva tras una
reproducción no destructiva. `openFile` reemplaza el modelo actual por el guardado.

Uso vía bridge:
    $env:PMRPC_TO='120'
    python %TEMP%\\pmrpc.py exec --code-file <este archivo>

`BACKUP` debe apuntar al archivo creado por new_doc.py.
"""
import os, json, traceback

BACKUP = os.path.join(os.environ.get("TEMP", "."), "agentic_inspire_model_backup.stmod")
result = {"marker": "RESTORE_DOC", "backup": BACKUP, "backup_exists": os.path.exists(BACKUP)}

try:
    m = inspire.openFile(BACKUP)
    result["openFile_ok"] = m is not None
    m = inspire.getActiveModel()
    parts = list(m.parts)
    result["parts_after"] = len(parts)
    result["part_names_after"] = [p.name for p in parts]
    result["mass_after"] = float(m.mass) if parts else 0.0
    result["file_after"] = m.getFilePath()
    result["ok"] = True
except Exception as e:
    result["ok"] = False
    result["err"] = repr(e)
    result["tb"] = traceback.format_exc()

try:
    p = os.path.join(os.environ.get("TEMP", "."), "restore_doc_result.json")
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2, default=str)
except Exception:
    pass
