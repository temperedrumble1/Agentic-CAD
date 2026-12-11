# LONG_JOBS_PROTOCOL — Seguimiento de trabajos largos en el bridge de Inspire

> `[IMP]`+`[TEST]` · 2026-10-10 · `proto=2`. Implementado en
> `bridge_ext\AgenticInspireBridge\plugin.py` (`127.0.0.1:58201`).
> Evidencia: `<RUNS_ROOT>\live_acceptance\long_jobs_20261010_214809\REPORT.md`.

## Problema que resuelve

Antes, si una operación (p. ej. `reanalyze`, ~315 s) superaba la espera del RPC, el cliente recibía
un error genérico y **no podía recuperar el resultado sin volver a ejecutar** la operación
(re-ejecutar podía duplicar efectos). `job_timeout` era indistinguible de un fallo real.

## Modelo

- Cada operación en hilo principal recibe un **`job_id` estable** (entero monótono).
- Estados: `queued → running → {succeeded | failed}`; un registro terminado puede pasar a
  `expired` (resultado purgado) y, tras la gracia, se descarta (→ `unknown`).
- **`cancelled` no existe**: la API de Inspire no detiene operaciones en curso de forma segura; no
  se afirma lo contrario.

## Handlers

| Método | Params | Devuelve |
|---|---|---|
| `exec` | `{code, wait?}` | `{result, job_id, _exec_thread, _rpc_thread}`; en timeout `ok=False code=job_timeout job_id=…` |
| `exec_async` | `{code}` | `{job_id, state, method}` (retorna ya; el trabajo sigue) |
| `job_status` | `{job_id}` | `{job_id, state, exec_thread, t_queued, t_started, t_finished, duration, timed_out, over_limit, exec_limit}` |
| `job_result` | `{job_id}` | `succeeded` → `{result, duration}`; `job_active`/`job_failed`/`unknown_job`/`job_expired` → error con `code` |
| `job_config` | `{rpc_wait?, exec_limit?, ttl?, expiry_grace?, max?}` | política efectiva |
| `ping` | — | `{pid, port, proto:2, jobs}` |

### Códigos de error (`code`)

`bad_token`, `unknown_method`, `no_dispatcher`, `job_timeout` (espera del cliente agotada, el
trabajo sigue), `job_active`, `job_failed`, `unknown_job`, `job_expired`, `exec_error`.

## Patrón cliente recomendado (operaciones largas)

```python
r = rpc("exec", {"code": code, "wait": 5})          # espera corta
if not r["ok"] and r.get("code") == "job_timeout":
    jid = r["job_id"]                                # NO reejecutar
    while True:
        st = rpc("job_status", {"job_id": jid})["result"]
        if st["state"] in ("succeeded", "failed"):
            break
        time.sleep(1)
    res = rpc("job_result", {"job_id": jid})          # mismo id → resultado final
```

## Política y límites (por defecto)

| Constante | Env | Defecto | Significado |
|---|---|---|---|
| `RPC_WAIT` | `AGENTIC_INSPIRE_RPC_WAIT` | 120 s | Espera del cliente antes de `job_timeout` (no aborta el trabajo) |
| `EXEC_LIMIT` | `AGENTIC_INSPIRE_EXEC_LIMIT` | 0 (off) | Techo de ejecución **informativo** (marca `over_limit`; no cancela) |
| `JOB_TTL` | `AGENTIC_INSPIRE_JOB_TTL` | 1800 s | El resultado sobrevive este tiempo tras terminar |
| `JOB_EXPIRE_GRACE` | `AGENTIC_INSPIRE_JOB_EXPIRE_GRACE` | 600 s | Se conserva el registro `expired` (distingue de `unknown`) |
| `JOB_MAX` | `AGENTIC_INSPIRE_JOB_MAX` | 500 | Tope de registros retenidos |

- El resultado se retiene **hasta `JOB_TTL`** y es recuperable **varias veces** (no se consume).
- El trabajo se ejecuta **exactamente una vez** por operación; la recuperación **nunca** reejecuta.
- `state`/`exec`/`snapshot` siguen corriendo en el **MainThread**; los handlers de consulta se
  sirven en hebras de conexión, por lo que **no bloquean** mientras una operación corre.

## Recarga en vivo (sin reiniciar Inspire)

```python
from hwx.inspire import gui
em = gui.getExtensionManager()
em.unload('AgenticInspireBridge'); em.load('AgenticInspireBridge')   # reconecta 58201, idempotente
```

Verificado 2026-10-10: puerto 58201→58201, `ping.proto=2`, `unload`/`load` OK.
