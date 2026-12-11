# Agentic-CAD

Herramientas para que un agente de IA trabaje con software CAD en Windows. Se apoyan en las API que ya ofrecen
los propios programas (API COM de SOLIDWORKS, extensiones de Altair Inspire); no los reemplazan.

- `Agentic-Solidworks/`: puente y *broker* para operar SOLIDWORKS desde un agente (crear piezas, guardar en un sandbox, exportar, verificar).
- `Agentic-Altair-Inspire/`: puente por extensión para Altair Inspire (sesiones, trabajos largos, diseño generativo).
- `AGENTS.md` / `CLAUDE.md`: instrucciones para el agente. `PLAN_MEJORA.md`, `MEJORAS_FUTURAS.md`: pendientes.

Requisitos: Windows, el programa CAD instalado con su licencia, Python 3 y .NET Framework 4.8. Las DLL Interop de
SOLIDWORKS se toman de la instalación local; no se incluyen en el repositorio.

## Variables de entorno

| Variable | Uso | Por defecto |
|---|---|---|
| `SW_EXE` | Ejecutable de SOLIDWORKS | `%ProgramFiles%\SOLIDWORKS Corp\SOLIDWORKS\SLDWORKS.exe` |
| `SW_MATERIAL_DB` | Base de materiales de SOLIDWORKS | instalación en español |
| `SW_BROKER_URL`, `SW_BROKER_TOKEN`, `SW_BROKER_STATE` | Conexión del cliente al broker | `127.0.0.1`, `token.txt` del estado, `%LOCALAPPDATA%\Phase0SolidWorks\broker` |
| `SW_AGENT_ID`, `SW_SESSION`, `SW_PROJECT`, `SW_PRIORITY` | Identidad y prioridad del agente | — |
| `AGENTIC_CAD_SANDBOX` | Sandbox de las pruebas en vivo | `pruebas_broker\cad\sandbox_puente` |
| `ALTAIR_HOME` | Instalación de Altair | `C:\Program Files\Altair\2026` |
| `ALTAIR_INSPIRE_EXEC`, `ALTAIR_PYTHON` | Ejecutable de Inspire y su Python | derivados de `ALTAIR_HOME` |
| `AGENTIC_INSPIRE_BRIDGE_HOST`, `AGENTIC_INSPIRE_BRIDGE_PORT`, `AGENTIC_INSPIRE_BRIDGE_TOKEN_FILE` | Puente de Inspire (se siguen aceptando los nombres antiguos `PMTVA_BRIDGE_*` como fallback) | `127.0.0.1`, `58200`/`58201`, `%TEMP%\agentic_inspire_bridge.token` (si no existe, se usa el antiguo `pmtva_bridge.token`) |
| `AGENTIC_INSPIRE_ROOT`, `AGENTIC_INSPIRE_RUNS`, `AGENTIC_INSPIRE_REPO` | Raíz del workspace, evidencia y repo (antes `PMTVA_ROOT`/`PMTVA_RUNS`/`PMTVA_REPO`) | derivados de la ubicación del módulo |
| `AGENTIC_INSPIRE_RPC_WAIT`, `_EXEC_LIMIT`, `_JOB_TTL`, `_JOB_EXPIRE_GRACE`, `_JOB_MAX` | Política de trabajos largos del puente (antes `PMTVA_*`) | `120`, `0`, `1800`, `600`, `500` |

Los tokens nunca van en el código: se leen de la variable o de un archivo local excluido por `.gitignore`.
