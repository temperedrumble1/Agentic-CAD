# Matriz de reutilización SolidWorks → Inspire

Estado: **`[IMP]` + `[TEST]`** (auditoría 2026-10-10). Fuente: `Agentic-Solidworks`
(solo lectura). Objetivo: reutilizar en Inspire solo los **patrones** probados,
no copiar código específico de SolidWorks/COM.

Regla: **documentado ≠ implementado ≠ probado**. La columna «Evidencia SW» indica
si el patrón está respaldado por un artefacto en el repo SolidWorks.

## Matriz

| # | Capacidad | Fuente en SolidWorks | Patrón (transferible) | Evidencia SW | Aplicado en Inspire (dónde) |
|---|---|---|---|---|---|
| 1 | Contrato de evidencia fail-closed | `automation/arsenal/core.py` (`result()` exige `verification.passed` para PASS) | Un resultado **no** es PASS sin verificación explícita; duda → no-PASS | `test_core.py` | `templates/gd_validate.py` (veredicto `PASS` solo si TODOS los checks son `True`) |
| 2 | Idempotencia / no reejecutar | `automation/arsenal/transaction.py` (`SKIPPED_IDEMPOTENT`) | No repetir una operación con efectos secundarios | `test_transaction.py` | Bridge `plugin.py` `_call_main`: en timeout **NO** reejecuta (ya existía); guardas `parts_pre==0` en `p4_setup.py` |
| 3 | Estado/evidencia escrito atómicamente | `AGENTS.md`+`*.cs` (temp+Replace) | Escribir la salida a **archivo** para jobs largos | `artifacts/...run.json` | Plantillas escriben JSON a archivo (`new_doc.py`, `gd_validate.py`) |
| 4 | Procedencia / run IDs | `checkpoints/*/manifest.json` (transaction_id, sha256, parent) | Cada artefacto ligado a un `run_id` y a su fuente | checkpoints | `gd_validate.py`: `run_id` + `validate_result.json` con bloque `provenance` |
| 5 | Watchdog / timeout acotado | `invoke-controller-bounded.ps1` (`TimeoutSeconds`, `taskkill`) | Timeout explícito + finalización tardía detectada | script | Bridge: timeout fijo 120 s + `job_late_done` en `%TEMP%\agentic_inspire_bridge_plugin.log` |
| 6 | Attach-only + no duplicar proceso | `NativeR14Session.cs` (gate de PID ROT, 1 instancia) | Reconectar a la instancia viva por PID, no abrir otra | R14Session | `bridge_ext/plugin.py`: `%TEMP%\agentic_inspire_bridge.state.json` (pid/port) + `_reap_prior` |
| 7 | V&V / comparación con referencia | `evaluate-nafems.ps1`, `RunStatic1MeshConvergence.cs` | Verificar con fuente independiente, no con la propia ejecución | `artifacts/cad-live-probe/*.json` | `gd_validate.py` cruza 3 fuentes (masa, `optiAnalysis.out`, `topoOpt.out`) |
| 8 | `creation: clean vs rerun_preconfigured` | `automation/schemas/simulation-study.schema.json` | Distinguir estudio **nuevo** de uno **reejecutado** | `test_contracts.py` | `new_doc.py` (modelo nuevo) vs reproducción sobre modelo existente |
| 9 | Checkpoint antes de transacción | `checkpoints/checkpoint-*` | Guardar estado recuperable antes de mutar | checkpoints | `new_doc.py`: `model.save(backup)` **antes** de `newModel()` |

## Patrones **NO** reutilizados (específicos de SolidWorks/COM)

- Bridge COM STA con interops (`RunStatic1MeshConvergence.cs`, `ISwAddin`,
  `IInterferenceDetectionMgr`): Inspire usa **RPC TCP + plugin Python/Qt** (ya
  funcional; no se toca).
- Modal-guard de diálogos COM (`dialog-read/dialog-respond`): no implementado en
  el bridge de Inspire. **Riesgo conocido**: `newModel()` sobre un modelo *sucio*
  podría abrir un diálogo modal y colgar el MainThread. Mitigación aplicada:
  `new_doc.py` **siempre** guarda antes de `newModel()` (evita el diálogo).
- CFD `NIKCommonApi2` / C++ `FlowWorker`: sin equivalente en el alcance de Inspire.

## Brecha de disponibilidad en el repo SolidWorks (contexto)

Los PASS históricos del registro dependen de evidencia en `reports\`/`runs\`/`state\`
que **no están** en el checkout actual; solo `artifacts\` es verificable. No afecta
a los patrones arriba (que se apoyan en código y tests presentes).

> Auditoría 2026-10-10. Inventario completo: `docs/` de este repo + este documento.

## Hallazgos medidos del COM de SolidWorks 2025 (2026-10-15)

Sonda y build reales del paquete CAD de ejemplo del proyecto anfitrión
(SW2025, `win32com` en el Python del sistema; typelib `{83A33D31-...}`, major 33).
Verificados en vivo, no inferidos:

- **`FeatureExtrusion2` rechaza croquis con una dimensión < ~8 mm** (devuelve falsy, sin
  excepción). Medido: lados de 2/3/5/6 mm fallan; 10 mm pasa. Regla: **el lado delgado
  (p. ej. 3 mm) debe ser siempre la PROFUNDIDAD de extrusión**, y el croquis ≥10 mm por
  lado. Es lo que hacía el paquete Fresnel sin documentarlo.
- **Multi-contorno con círculos no extruye**: dos `CreateCircle` concéntricos en un
  croquis → `FeatureExtrusion2` devuelve falsy. No hay tubos por esta vía; usar cajas.
- **`AddComponent(name, x, y, z)` coloca el ORIGEN del componente en (x,y,z)**, no su
  centro de masa. Verificado: COM de ensamble 192.371 mm = modelo "origen en
  `place`". Para posicionar por centroide, sumar el COM local de la pieza.
- **Un documento sin guardar de una corrida fallida «envenena» la sesión**: la
  siguiente extrusión falla en silencio. Mitigación: cerrar los documentos propios al
  inicio y en `finally`; **nunca** `CloseAllDocuments` (el owner puede tener trabajo
  abierto). Un `time.sleep` tras cerrar evita una carrera COM.
- **Mapeo de planos por COM** (croquis u×v, extrusión +depth):
  `Alzado`: u→X, v→Y, +Z · `Planta`: u→X, v→−Z, +Y · `Vista lateral`: u→−Z, v→+Y, +X.
- **Verificación de geometría por COM**: `Extension.CreateMassProperty().Volume`
  (por pieza) y `.CenterOfMass` (ensamble) comparados contra el modelo analítico; el
  volumen es independiente de la orientación y detecta defectos de croquis.

