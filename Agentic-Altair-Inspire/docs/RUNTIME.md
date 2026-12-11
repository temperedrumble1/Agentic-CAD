# RUNTIME - Estado de implementación y operación

> Verificado el 2026-10-10. Ver `docs/GENERATIVE_DESIGN.md` para el detalle y la
> evidencia en `C:\PMTVA\runs\live_acceptance\generative_design_20261010_1733\` (ver `pmtva_paths.py`, D2).

## Rutas de evidencia (`[IMP]` D2)
Regla ÚNICA y determinista (independiente del cwd), resuelta por `pmtva_paths.py`
(raíz del repo). No depende del directorio de trabajo actual.
- `WORKSPACE_ROOT` = env `PMTVA_ROOT` o derivado de la ubicación del módulo.
- `RUNS_ROOT` = env `PMTVA_RUNS` o `WORKSPACE_ROOT/runs`.
- `LIVE_ACCEPTANCE` = `RUNS_ROOT/live_acceptance`.
En esta máquina: `RUNS_ROOT` = `C:\PMTVA\runs`, `LIVE_ACCEPTANCE` = `C:\PMTVA\runs\live_acceptance`.
Compatibilidad: `resolve_evidence(...)` prefiere `RUNS_ROOT` y cae a `<repo>/runs` (legado).
Las referencias `runs/...` de documentos antiguos apuntan a `<repo>/runs` (audit/gate)
o a `C:\PMTVA\runs` (live_acceptance). No mover ni borrar evidencia histórica.
Verificado: idéntico resultado invocado desde el repo y desde `C:\Windows`.

## Arquitectura de ejecución
- **Bridge por extensión (VERIFICADO, `[IMP]`+`[TEST]`)**: `PMTVAAgentBridge/plugin.py`
  se carga dentro de Inspire 2026 y expone un servidor RPC en
  `127.0.0.1:58201` (token `TOK1`). Despacho por MainThread:
  `_Dispatcher(QObject)` + `_wake` (`pyqtSignal`) con `QueuedConnection`;
  `state`/`exec`/`snapshot` se ejecutan vía el registro de trabajos → MainThread.
  HANDLERS (`proto=2`): `ping`, `state`, `exec`, `exec_async`, `job_status`,
  `job_result`, `job_config`, `snapshot`, `shutdown`.
  - Cliente: `python %TEMP%\pmrpc.py <metodo> [json|--code-file f.py]`.
  - `exec` deja su salida en `result`; `snapshot` usa `gui.saveSnapShot` **precedido de
    `redrawView()`** (fix D1: sin redibujar devuelve imágenes OBSOLETAS del buffer;
    ver `pmtva_capture.py` y el handler `_snap`).
  - **Seguimiento de trabajos largos (D9, 2026-10-10)**: `exec`/`state`/`snapshot` esperan a
    `RPC_WAIT` (**120 s** por defecto, ajustable por llamada con `wait`). Si una operación
    excede la espera, **no se reejecuta**: la respuesta trae `code=job_timeout` + `job_id`, y el
    resultado tardío se recupera con `job_status`/`job_result` por el mismo id. Estados
    `queued|running|succeeded|failed|expired`; **no hay cancelación** (la API no detiene
    operaciones). Servidor **una hebra por conexión** (consultas concurrentes OK).
    Protocolo y límites completos en `docs/LONG_JOBS_PROTOCOL.md`. Evidencia:
    `C:\PMTVA\runs\live_acceptance\long_jobs_20261010_214809\REPORT.md` (17/17 + 9/9).
  - **Recarga en vivo sin reiniciar Inspire**: `em.unload('PMTVAAgentBridge')` +
    `em.load('PMTVAAgentBridge')` (el plugin reconecta el mismo puerto; verificado proto 2).
  - Log: `%TEMP%\pmtva_bridge_plugin.log`; estado: `%TEMP%\pmtva_bridge.state.json`.
  - **Fuente CANÓNICA (D6)**: `bridge_ext\PMTVAAgentBridge\` (58201, dispatcher). La sesión
    funcional la carga desde ahí (log `stage=import`, `server_started`). Copias:
    `extensions\PMTVAAgentBridge\` es **obsoleta** (58200, sin dispatcher, con bloqueador
    de imports) y está **desactivada** (`plugin.xml.disabled`; ver `STALE_DO_NOT_LOAD.md`).
    `%APPDATA%\Altair\Inspire2026\extensions\PMTVAAgentBridge\` es una copia idéntica a la
    original de `bridge_ext`; si algún día se carga desde ahí, **sincronizar** con la canónica.
    No hay duplicados activos: un único listener (58201) y un único `stage=import`.
  - **Controlador UIA (D7)**: `automation\InspireAutomationController.cs` se compila con
    `automation\run-inspire.ps1` (`csc` .NET Framework x64, refs WPF UIAutomation + System.Web.Extensions).
    El método `IsInspireProcess` (usado por `DialogRead`) se había perdido y dejaba el cuerpo huérfano
    tras la clase → **no compilaba**; restaurado 2026-10-10. El exe se despliega en `automation\bin\controller\`.
- **Bridge in-proc (RPC 58200)**: mecánica probada pero ejecución contra hwx real
  NO verificada (`e1_activate.json` rpc=null). No usar como referencia.
- **NIVEL 1b - batch**: `ExecWinEnvInsp.exe -b -f script.py -rs`. Probado.
- **NIVEL 2 - UIA/PostMessage** dirigido a HWND/PID (C#). Existente/targeted.
- **NIVEL 3 - visual** solo dentro de desktop aislado.

## Aislamiento / concurrencia
- No hay input global. Guards activos (`safety/guards.py`).
- **Regla dura**: NO llamar la API de Inspire desde hilos worker → crash
  `0xc0000005` (`Qt6Core.dll`). Todo va por el MainThread del bridge.
- `SimSolidAnalysis(SimSolidAnalysis.Params())` **debe** envolverse en
  `gui.waitCursor(...)` para serializar con el event loop de Qt.

## Sistema de unidades
- GUI/base = MKS (m kg N s). Geometría en **METROS**.
- Material de prueba: Steel AISI 304 (E=1.95e11 Pa, ρ=8000 kg/m³).

## Operación probada
- Análisis estructural SimSolid in-process (resultados leídos con
  `getMinMax(0, <métrica>, units=True)`).
- Optimización topológica OptiStruct (2025.1) dentro de Inspire.
- Importar resultado (`importResults`), medir masa, snapshot.

Evidencia: `C:\PMTVA\runs\live_acceptance\` (misiones recientes) y
`<repo>\runs\audit\` (auditoría histórica). Resolver con `pmtva_paths.py` (D2).
