# START - Instrucciones exactas

> Guía completa y verificada: **`docs/GENERATIVE_DESIGN.md`**. Este archivo es el
> arranque mínimo; el detalle de API y el ciclo de diseño generativo están allí.

## Aislamiento / seguridad
- No hay `SendInput`/input global. C# usa `SendMessage` dirigido a HWND.
- Guards activos (`safety/guards.py`).
- **No ejecutar API de Inspire desde hilos worker** (crash `0xc0000005` en
  `Qt6Core.dll`). Todo pasa por el MainThread del bridge.

## Arranque
1. Lanzar Inspire 2026 con el launcher validado:
   ```
   & "C:\Program Files\Altair\2026\Inspire2026\hwx\bin\win64\ExecWinEnvInsp.exe" `
     -c Inspire -v Inspire2026 -ef Insp.env -ex hwx.exe -l es_MX
   ```
   (carga la extensión `AgenticInspireBridge/plugin.py` desde
   `%APPDATA%\Altair\Inspire2026\extensions\`).
2. El bridge queda escuchando en `127.0.0.1:58201` (token `TOK1`).
3. Verificar con el cliente RPC:
   ```
   python "$env:TEMP\pmrpc.py" ping
   ```

## RPC
- Cliente: `python %TEMP%\pmrpc.py <metodo> [json | --code-file <file.py>]`.
- Métodos: `ping`, `state`, `exec`, `snapshot`, `shutdown`.
- `exec` debe dejar su salida en la variable **`result`**.
- Timeout fijo de `exec` = 120 s. Jobs más largos: escribir salida a archivo y
  esperar `job_late_done` (ver `docs/GENERATIVE_DESIGN.md` §2).
- Socket timeout: env `PMRPC_TO` (segundos; default 30).

## Diseño generativo (resumen)
Ver `templates/gd_setup.py`, `templates/gd_run.py`, `templates/gd_verify.py` y
`docs/GENERATIVE_DESIGN.md`. Corrida de referencia verificada 2026-10-10:
voladizo 0.2×0.06×0.06 m, 200 N → optimización topológica OptiStruct convergida,
masa 5.76 → 1.572 kg (**-72.7%**), FoS ≈ 153.
