# Broker de SolidWorks con sesiones con nombre

Agentes (Claude, Codex, Gemini, subagentes) → **un** broker → **una sesión con nombre por instancia** (SLDWORKS.exe + su puente).
Solo biblioteca estándar de Python. Escucha solo en 127.0.0.1 y pide un token (`%LOCALAPPDATA%\Phase0SolidWorks\broker\token.txt`). Todo funciona offline. El diseño y sus límites están en `PLAN_MEJORA.md` §1.4.

## Reglas
- **Nombre de sesión obligatorio** (`<proyecto>-<agente>`, p. ej. `dinamica-claude`). Ningún trabajo corre sin él. Si el agente declara `SW_PROJECT` y no coincide con el de la sesión, se rechaza.
- Cada sesión tiene su cola, su tubería (`phase0-solidworks-<sesWin>-<nombre>`), su sandbox y su PID de SolidWorks. Las sesiones corren en paralelo; dentro de una sesión, un trabajo a la vez.
- Las reservas de documentos valen para todas las sesiones: otra instancia no puede escribir un documento reservado.
- Nunca se cierra ni se mata SLDWORKS.exe. `recover` reinicia solo el puente de esa sesión y `retire` solo deja de usarla.
- Broker, puente y SolidWorks deben correr **sin elevar**: la ROT no se ve entre niveles de integridad.
- Una instancia lanzada por el broker **no tiene AutoRecover** (journal compartido), así que hay que guardar seguido.

## Uso (NO arrancar mientras otro agente usa SolidWorks sin permiso del usuario)
    python broker\swbroker.py --port 8765 --principal principal --principal-project dinamica --max-instances 2
- Claude/MCP: `claude mcp add solidworks -e SW_AGENT_ID=claude-banda -e SW_PROJECT=banda -- python <ruta>\broker\mcp_proxy.py`
  y luego `sw_session_list` → `sw_session_use {name}` o `sw_session_open {name, project, sandbox, mode}`.
- CLI: `python broker\swq.py --agent codex-1 --project banda open banda-codex --sandbox "C:\...\cad\sandbox_banda_codex"`
  y `python broker\swq.py --agent codex-1 --session banda-codex --project banda submit documents.status --wait 30`.
- HTTP: `/v1/sessions` (GET, POST), `/v1/sessions/<n>/retire|recover`, `/v1/jobs` (requiere `session`), `/v1/queue`, `/v1/leases`, `/v1/audit`.

## Pruebas
`python -m unittest discover -s broker/tests` (18 pruebas, sin SolidWorks). La prueba con SolidWorks queda pendiente (ver el plan).
