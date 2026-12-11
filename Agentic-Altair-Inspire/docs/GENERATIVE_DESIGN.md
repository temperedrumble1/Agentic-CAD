# GENERATIVE_DESIGN — Guía autosuficiente (Inspire 2026 vía bridge)

Estado: **`[IMP]` + `[TEST]`** (optimización topológica + verificación estructural
reproducidas y verificadas el 2026-10-10). Evidencia (rutas absolutas, fuera del
árbol del repo): `<RUNS_ROOT>\live_acceptance\generative_design_20261010_1733\`
(ensayo original) y `<RUNS_ROOT>\live_acceptance\mission_20261010_audit\`
(reproducción **no destructiva** E2E del 2026-10-10, con `new_doc`/`gd_validate`).
Regla: documentado ≠ implementado ≠ probado.

Esta guía permite a un agente nuevo **reproducir** un ciclo de diseño generativo
(optimización topológica / reducción de masa) contra un Altair Inspire 2026 ya
arrancado, sin mirar el resto del repo.

---

## 1. Arranque (RUNTIME real)

Launcher validado (PowerShell):

```
& "C:\Program Files\Altair\2026\Inspire2026\hwx\bin\win64\ExecWinEnvInsp.exe" `
  -c Inspire -v Inspire2026 -ef Insp.env -ex hwx.exe -l es_MX
```

- La extensión del bridge vive en
  `%APPDATA%\Altair\Inspire2026\extensions\AgenticInspireBridge\plugin.py`
  (fuente versionada: `bridge_ext/AgenticInspireBridge/plugin.py`).
  **No reescribir** el bridge funcional.
- Cadena: `plugin.py` crea un `_Dispatcher(QObject)` en el **MainThread** y una
  señal `_wake` despachada con `Qt.ConnectionType.QueuedConnection`; una hebra
  servidor (`_serve`) atiende el socket y encola en el MainThread.
  **NO ejecutar API de Inspire desde un hilo worker** (provoca crash
  `0xc0000005` en `Qt6Core.dll`).

## 2. Bridge RPC

- **Transporte:** TCP `127.0.0.1:58201`, token `TOK1`.
- **Cliente**: `%TEMP%\pmrpc.py`.
  ```
  python %TEMP%\pmrpc.py <method> [json | --code-file <archivo.py>]
  ```
  Socket timeout configurable con la variable de entorno `PMRPC_TO` (segundos,
  por defecto 30). Para jobs largos: `$env:PMRPC_TO='120'`.
- **Métodos (HANDLERS):** `ping`, `state`, `exec`, `snapshot`, `shutdown`.
- **Contrato de `exec`:** el código enviado DEBE dejar su salida en la variable
  **`result`**. El namespace `_EXEC_NS` persiste entre llamadas → si no se
  reasigna `result`, devuelve el valor anterior cacheado.
- **`snapshot`** → `hwx.inspire.gui.saveSnapShot(path)`. ⚠️ Captura el BUFFER CACHEADO:
  sin `redrawView()` previo devuelve el frame **anterior** (obsoleto). Handler corregido
  para redibujar (D1, 2026-10-10); para capturas por script: `templates/snapshot.py` / `capture.py`.
- **Log:** `%TEMP%\agentic_inspire_bridge_plugin.log`. **Estado:** `%TEMP%\agentic_inspire_bridge.state.json`.

### Patrón para jobs > 120 s (timeout fijo del bridge)
1. En el `exec`, al terminar, **escribir el resultado a un archivo** (JSON).
2. El cliente recibirá `TimeoutError` — **NO se re-ejecuta** el trabajo.
3. Hacer polling de `job_late_done` en el log (mismo `id`), o esperar y leer el
   archivo de resultado.
⚠️ La optimización de este repo tardó ~137 s (`job_late_done` a los pocos s de
expirar). No confundir el timeout con un fallo.

---

## 2. Unidades y material

- Unidades GUI/base/current = **MKS (m kg N s)** → toda geometría en **METROS**.
  (El solver reporta `unitName` en `MMKS`, pero la API de modelo usa MKS.)
- Material usado: `"Steel (AISI 304)"` → E = 1.95e11 Pa, ρ = 8000 kg/m³,
  límite elástico ≈ 215 MPa.

---

## 2.bis. API validada (resumen)

Geometría:
- **`model.createSolidBlock(...)` es un MÉTODO DEL MODELO, no del módulo.**
  `inspire.createSolidBlock(...)` **NO existe** (`AttributeError`). Forma correcta:
  `m = inspire.getActiveModel(); ds = m.createSolidBlock(name=, x=, y=, z=, material=)`.
  Dimensiones por eje; centrado en X,Y, asentado en Z=0..h.
  Idem para `createEmptyPart`, `createSolidCylinder`, etc. (son métodos de `Model`).
- Caras: filtrar `part.features` por `FeaturePlanar`; usar `.normal` (tuple) y
  `.location` para elegir la cara. **El cuerpo optimizado (importResults) NO
  expone caras planas**: solo `FeatureVolume`.

Setup de análisis:
- `inspire.Constraint(face, dofs="")`; `support.fixed = True`.
- `inspire.Force(face, direction=[x,y,z], magnitude=, loadCase='current')`.
- `model.loads.extend([support, force])`.
- `SimSolidAnalysis(SimSolidAnalysis.Params())` bajo `gui.waitCursor(...)`.
- `analysis.openResults()`; `results.getMinMax(0, 'Displacement' |
  'von Mises Stress' | 'Factor of Safety', units=True)`.
- Unidades de presentación: envolver en `with usingUnits("gui"):`.

Diseño generativo (topología):
- `p = TopologyOptimization.Params()` — defaults reales:
  `objective='MAXIMIZE_STIFFNESS'`, `massTarget=MassTargetData{'percent':30.0}`,
  `thicknessConstraints.min='auto'`, `safetyFactor=1.2` (escalar float),
  `speedAccuracy='FASTER'`.
  - Para la fracción de masa: setear `p.massTarget.percent = 30.0`
    (NO asignar un dict a `p.massTarget` → pierde `percent` → OptiStruct
    ERROR #2150 "Invalid Volume or Mass Constraint").
  - Espesor mínimo: `p.thicknessConstraints.min = 0.004` (sub-atributo).
  - `safetyFactor` es float, NO dict (`TypeError` si se pasa dict).
- `inspire.MeshControl('8 mm', parts=designSpace, name='MC_coarse')` → malla
  más gruesa (el run pasa de ~286 s a ~137 s).
- `TopologyOptimization(params)` → corre el solver (BLOQUEANTE, ~140 s).
- `run.importResults()`; `model.switchToOptimizedParts(run.name)` /
  `model.switchToDesignParts()` para alternar cuerpo.
- `run.reanalyze(density=<0..1>)` → `OptiStructReanalysis` (ver §4).
- Fallo del solver → excepción `hwx.inspire.core.FEAnalysis.RunError`.

---

## 2. Cliente RPC — ejemplo mínimo

```powershell
# ping
python "$env:TEMP\pmrpc.py" ping
# ejecutar un script (el script define `result`)
$env:PMRPC_TO='120'
python "$env:TEMP\pmrpc.py" exec --code-file "C:\ruta\gd_run2.py"
```

Ejemplo de `exec` que escribe a disco (para jobs largos):

```python
result = {'status': None}
try:
    from hwx.inspire import TopologyOptimization, MeshControl, gui
    m = inspire.getModel()
    p = TopologyOptimization.Params()
    p.massTarget.percent = 30.0
    p.thicknessConstraints.min = 0.004
    ds = m.getChild('DesignSpace')
    MeshControl('8 mm', parts=ds, name='MC_coarse')
    run = TopologyOptimization(p)
    result['status'] = str(run.status)          # 'SUCCESS' | 'ERROR'
    run.importResults()
    result['mass_kg'] = float(m.mass)
except Exception as e:
    result['err'] = repr(e)
```

---

## 3. Ciclo reproducible (probado)

1. **Setup en modelo no destructivo** — primero `templates/new_doc.py`
   (respalda el modelo vivo con `model.save(backup)` y hace `inspire.newModel()`
   → modelo vacío), **luego** crear bloque/material/design space/empotramiento/carga
   (ver `templates/gd_setup.py`). Al terminar, `templates/restore_doc.py` reabre el
   backup (`inspire.openFile`) y deja la sesión como estaba. Detalles y evidencia:
   **§7**. Para crear sin `destroy()` sobre un modelo ya vacío, basta
   `m.createSolidBlock(...)`.
   - ⚠️ `templates/gd_setup.py` **destruye todos los `parts` del modelo**
     (`for p in list(m.parts): p.destroy()`): úsalo **solo** sobre un modelo vacío
     (tras `new_doc.py`), nunca sobre una sesión con trabajo previo.
2. **Correr optimización topológica** con `TopologyOptimization` (§2). Escribir
   la salida a archivo (timeout 120 s). Esperar `job_late_done`.
3. **Importar** con `run.importResults()` y medir masa optimizada
   (`switchToOptimizedParts` / `switchToDesignParts`).
4. **Verificar** (§4).
5. **Evidencia**: captura visual **válida** con `templates/snapshot.py`
   (`capture.py`: redibuja antes de capturar y valida; NO usar `saveSnapShot`
   crudo, que devuelve imágenes obsoletas — D1), JSON de métricas, y los `.out`
   del solver:
   - optimización: `Documents\Altair\2026\Inspire\optimization\<run>\topoOpt.out`
     (aquí se ve `Design Volume Fraction`, `Mass`, `OPTIMIZATION HAS CONVERGED`).
   - reanálisis: `Documents\Altair\2026\Inspire\analysis\<run>\optiAnalysis.out`
     (aquí se valida singularidad / `Sum-App`; ver §4).

Resultado de la corrida de referencia (voladizo 0.2×0.06×0.06, 200 N):

| | Bloque completo | Optimizado |
|---|---|---|
| Masa | 5.76 kg | 1.572 kg (-72.7%) |
| δ_max | 2.73 µm | ~4.0 µm (carga efectiva ≈172 N, NO 200 N) |
| σ_vm,max | 1.232 MPa | ~1.41 MPa (idem) |
| FoS_min | 174.5 | 152.9 (a ≈172 N) |

> **Dos masas distintas (no confundir):**
> - **Masa de diseño del solver** (topología): **1.728 kg** = 0.300 × 5.76 → la
>   fracción de volumen 0.30 SÍ corresponde al 30% de la masa inicial **en el
>   volumen de diseño del solver**. Reducción 70.0%.
> - **Masa del sólido suavizado importado** (`importResults`): **1.572 kg = 27.3%**
>   de la inicial. Reducción **72.7%**. Es la cifra de la tabla y la que se cita.
> - La fracción 0.30 **NO** es una afirmación de que la masa del cuerpo final será
>   el 30% de la inicial (el sólido reconstruido difiere).

**Qué artefacto respalda qué** (importante — hay artefactos inconsistentes):
- Reducción 72.7% → `verify_result.json`, `verify5_result.json`,
  `density_scan.json` (masa 1.5721436665964095 kg tras `importResults()`).
- **`run2_result.json` y `postrun_result.json` reportan `mass_reduction_pct=0.0`**
  (y postrun inspeccionó por error el run FALLIDO). **NO usarlos** para la masa.

---

## 4. Verificación estructural del cuerpo optimizado (IMPORTANTE)

> **⚠️ ACTUALIZACIÓN 2026-10-12 (corrige el párrafo histórico que sigue):**
> `density` en `reanalyze` es el **umbral de isosuperficie OSSmooth**, no un
> parámetro neutro. La evidencia posterior (`geom_equiv_20261011_171909`) muestra
> que `density=0.3` produce una reconstrucción **+36 % más pesada** que el sólido
> materializado → las cifras δ=4.0 µm / σ=1.41 MPa / FoS=152.9 del "density=0.3
> limpio" pertenecen a esa geometría engordada, NO al candidato 1.572 kg.
> Umbral fiel al materializado: **`density≈0.51`** (IoU 0.97, Δmasa −0.7 %).
> Además: la carga "172 N" histórica se resolvió introduciendo la fuerza sobre
> un **pad no optimizable** (200 N efectivos exactos), y el análisis plano sobre
> la vista optimizada remalla el bloque original — ver
> `knowledge/inspire_capabilities.md` §"Hallazgos verificados 2026-10-11/12".

El cuerpo optimizado tras `importResults()` es un sólido suavizado (OSSmooth) que
**no tiene caras planas** (no se puede re-aplicar `Constraint`/`Force` por cara).
La vía es `run.reanalyze(density=...)`, que re-mapea las BCs originales.

**Hallazgo verificado (2026-10-10): el resultado depende críticamente de `density`:**
- `density=0.5` → WARNING #3400 Singularity (7 DOFs) → inválido.
- `density=0.75` → desplazamiento absurdo (~4e6 m) → inválido.
- `density=0.9` → 14 DOFs singulares → inválido.
- **`density=0.3` → solve LIMPIO**: sin singularidad, sin avisos de energía
  residual; carga re-mapeada ≈172 N; δ_max=4.0 µm, σ_vm,max=1.406 MPa,
  **FoS_min=152.9** (coherente: 152.9 × 1.406 MPa = 215 MPa = límite AISI 304).
- La re-applicación de la carga como presión sobre la cara re-mapeada reduce la
  resultante (172 N vs 200 N); escalar a 200 N es indicativo (σ≈1.64 MPa,
  FoS≈131).

**Cómo validar un reanálisis (obligatorio):** leer el `.out` de la carpeta de
análisis (`...\Inspire\analysis\<run>...\optiAnalysis.out`) y comprobar:
- ausencia de `Singularity detected at following N DOFs`,
- `Sum-App` ≈ carga aplicada (equilibrio),
- ausencia de warnings de energía residual.
- ⚠️ Artefacto **engañoso**: `verify_result.json` (marker `GD_VERIFY`) tiene
  `loads=[]` y devuelve cifras **idénticas al baseline del bloque completo**
  (δ 2.728e-6, σ 1.232e6, FoS 174.5) → **NO** es una verificación del cuerpo
  optimizado. La verificación válida es `density_scan.json` (density=0.3).

---

## 5. Matriz PASS / FAIL / BLOCKED (Objetivo A/B)

| # | Capacidad | Estado | Evidencia |
|---|---|---|---|
| A1 | Arranque calculator+bridge, ping | **PASS** | `ping` OK, log bridge |
| A2 | Crear geometría + material (bloque) | **PASS** | gd_setup, masa 5.76 kg |
| A3 | BCs (empotramiento + fuerza 200 N) | **PASS** | gd_setup |
| A4 | Análisis SimSolid (baseline) | **PASS** | baseline_result.json (δ 2.73 µm, σ 1.232 MPa) |
| A5 | Optimización topológica (OptiStruct) | **PASS** | run2_result.json SUCCESS; topoOpt.out convergido+feasible |
| A6 | Importar resultado + medir reducción de masa | **PASS** | 1.572 kg (-72.7%) |
| A7 | Verificación estructural del cuerpo optimizado | **PASS (con receta)** | reanalyze density=0.3 limpio; FoS 152.9 |
| A8 | reanalyze con densities 0.5/0.75/0.9 | **FAIL (documentado)** | WARNING #3400 / absurdo en `.out` |
| B1 | Doc autosuficiente (START/RUNTIME/capacidades) | **PASS** | este doc + START.md/RUNTIME.md |
| B2 | Plantillas gd reproducibles con API real | **PASS** | templates/gd_*.py |
| B3 | `exec` de jobs > 120 s sin re-ejecutar | **PASS** | patrón job_late_done (§2) |
| B4 | BCs sobre caras del cuerpo optimizado (API directa) | **BLOCKED** | cuerpo sin `FeaturePlanar`; usar reanalyze |
| B5 | Reproducir el estudio en un **modelo nuevo** sin destruir el actual | **PASS** | `templates/new_doc.py` (backup+`newModel`) + `restore_doc.py`; E2E en `mission_20261010_audit` (§7) |
| B6 | Artefactos de evidencia consistentes sobre la reducción de masa | **FAIL (documentado)** | `run2_result.json`/`postrun_result.json` dan `0.0%`; usar `verify*.json`/`density_scan.json` (§3) |
| B7 | Validador fail-closed (masa + reanálisis + solver) con `run_id`/procedencia | **PASS** | `templates/gd_validate.py` → `verdict=PASS` (10/10 checks) |
| B8 | Snapshots como evidencia visual del modelo | **PASS (corregido, D1)** | Causa: `saveSnapShot` captura el buffer cacheado → sin redraw repite el frame previo. Fix: `redrawView()` antes de capturar (`templates/snapshot.py`/`capture.py`). Verificado: vacío vs bloque → SHA y dimensión distintos, 26.9% píxeles y B no vacío (`reliability_20261010`) |

---

## 6. Trampas ya pagadas
- **Passing JSON por PowerShell (PS 5.1) a un exe nativo manglea las comillas.**
  Para `snapshot`/params JSON usar el token de parada `--%` y escapar con `\"`:
  ```
  python --% %TEMP%\pmrpc.py snapshot "{\"path\":\"C:/ruta.png\"}"
  ```
- No invocar API de Inspire desde un hilo worker → crash `0xc0000005`.
- No asignar dict a `params.massTarget`/`params.safetyFactor` (§2).
- `exec` sin reasignar `result` → devuelve el resultado anterior.
- El sufijo del nombre de run (`...MaxStiff0%`) es cosmético; el target real lo
  fija `massTarget.percent`.
- Timeout 120 s ≠ fallo: el job termina y se detecta por `job_late_done`.
- `part.getFeature(location=...)` → `TypeError`; `getClosestPoint`/`getRayIntersections`
  no devolvieron selección utilizable en el cuerpo optimizado.

---

## 7. Reproducción en modelo independiente — BLOCKED

Brecha documental detectada en la prueba de autonomía (2026-10-10,
`runs/live_acceptance/autonomy_test_20261010_182706/REPORT.md`):

- El único setup documentado (`templates/gd_setup.py`) hace
  `for p in list(m.parts): p.destroy()` → **borra el modelo vivo**. Ejecutarlo
  sobre una sesión con trabajo previo **destruye evidencia**.
- **No está documentado** cómo crear un **modelo nuevo/independiente**
  (`inspire.newModel()` u otro) sin destruir lo existente, ni si es seguro.

**Consecuencia:** no se puede reproducir el estudio en frío de forma segura
siguiendo solo esta guía → **BLOCKED**.

**RESUELTO (2026-10-10).** Inspire es de **un solo modelo** (`getModel`/
`getActiveModel` son singleton; «multiple models may be supported in future
releases»). Por tanto «no destructivo» = **respaldar → resetear → restaurar**:

1. `templates/new_doc.py`: `model.save(BACKUP)` (respalda el modelo vivo a un
   `.stmod` en `%TEMP%`) y `inspire.newModel()` (deja `parts=0`). Verificado: no
   abre diálogo modal **porque se guardó antes**.
2. Trabajar en el modelo nuevo (setup/optimización/verificación).
3. `templates/restore_doc.py`: `inspire.openFile(BACKUP)` restaura el estado
   previo (verificado: `parts`/`mass` idénticos a antes).

**Evidencia E2E no destructiva** (`<RUNS_ROOT>\live_acceptance\mission_20261010_audit\`):
`e2e_new_doc_result.json` (parts_before=1→0, backup 10.3 MB), `p4_setup_result.json`
(DesignSpace 5.76 kg), `p4_run_result.json` (SUCCESS, −72.71%), `e2e_gd_validate_result.json`
(`verdict=PASS`), `e2e_restore_doc_result.json` (parts_after=1, mass 5.76). Estado
final de la sesión = **idéntico al inicial**.

> ⚠️ **Riesgo modal:** si NO se llama `model.save()` antes de `newModel()` sobre un
> modelo *sucio*, Inspire puede abrir un diálogo modal y colgar el MainThread
> (timeout del bridge). `new_doc.py` siempre guarda primero.

### Validación (defecto de integridad corregido, Fase 5)
`templates/gd_validate.py` es un **validador fail-closed**: cruza 3 fuentes
independientes (masa, `optiAnalysis.out`, `topoOpt.out`) y emite `PASS` **solo** si
todas cuadran; deja un manifiesto con `run_id` y bloque `provenance` (qué archivo
respalda qué afirmación). Nota: el análisis tarda en escribir su `.out`; el
validador usa el `workingDir` que devuelve la API (no una ventana temporal).

> Historial: este documento se corrigió a partir de una prueba de autonomía en frío
> (`runs/live_acceptance/autonomy_test_20261010_182706/REPORT.md`) y luego se
> **resolvió** B5 con la reproducción no destructiva del 2026-10-10.
