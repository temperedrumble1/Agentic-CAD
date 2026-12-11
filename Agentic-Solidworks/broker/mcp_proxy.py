r"""Servidor MCP stdio: mismas herramientas que mcp_server.py, enrutadas por el broker a una SESION CON NOMBRE.
Registro:  claude mcp add solidworks -e SW_AGENT_ID=claude-dinamica -e SW_PROJECT=dinamica -- python <ruta>\broker\mcp_proxy.py
Antes de cualquier herramienta CAD el agente DEBE elegir sesion: sw_session_list -> sw_session_use (o sw_session_open).
SW_SESSION en el entorno la preselecciona. SW_PRIORITY = 0 alta .. 9 baja.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mcp_server as m          # noqa: E402
from client import BrokerClient  # noqa: E402

NUM = {"type": "number"}
STR = {"type": "string"}
NAME = {"type": "string", "pattern": "^[a-z][a-z0-9-]{2,47}$", "description": "Nombre de la sesion/instancia, p. ej. 'dinamica-claude' (<proyecto>-<agente>)."}
m.register("sw_session_list", "Lista las sesiones (instancias de SolidWorks con nombre): proyecto, dueno, PID, estado, cola.")
m.register("sw_session_use", "OBLIGATORIO antes de usar herramientas CAD: elige la sesion (instancia) a la que este agente manda trabajo. "
           "Si se indica project y no coincide con el de la sesion, se rechaza.", {"name": NAME, "project": STR}, optional=("project",))
m.register("sw_session_open", "Abre una sesion nueva: mode=launch lanza un SLDWORKS.exe nuevo (sin AutoRecover; guarde seguido), "
           "mode=attach ata un puente a un SLDWORKS.exe ya abierto (sw_pid). sandbox = carpeta absoluta propia de la sesion.",
           {"name": NAME, "project": STR, "sandbox": STR, "mode": {"type": "string", "enum": ["launch", "attach"]}, "sw_pid": {"type": "integer"}},
           optional=("mode", "sw_pid"))
m.register("sw_session_retire", "Saca una sesion de servicio (no cierra SolidWorks).", {"name": NAME})
m.register("sw_lease_acquire", "Reserva documentos para este agente en la sesion actual; nadie mas (ni otra instancia) podra escribirlos hasta liberar o vencer el TTL.",
           {"paths": {"type": "array", "items": STR}, "ttl_s": NUM}, optional=("ttl_s",))
m.register("sw_lease_release", "Libera reservas de documentos de este agente.", {"paths": {"type": "array", "items": STR}})
m.register("sw_queue", "Estado del broker: sesiones, cola y reservas.")
m.register("sw_cancel", "Cancela un trabajo propio en cola.", {"job_id": m.ID})
m.register("sw_recover", "Si la sesion actual quedo en needs_attention: reinicia SOLO su puente (nunca SolidWorks).")

_client = None


def client():
    global _client
    if _client is None:
        _client = BrokerClient()
    return _client


def call(name, arguments):
    operation, _, schema = m.TOOLS[name]
    if not isinstance(arguments, dict):
        raise ValueError("Expected an arguments object.")
    if arguments.keys() - schema["properties"].keys() or set(schema["required"]) - arguments.keys():
        raise ValueError("Arguments do not match the declared tool schema.")
    c = client()
    a = arguments
    try:
        if operation == "bridge_ping":
            return c.health()
        if operation == "sw_session_list":
            return c.sessions()
        if operation == "sw_session_use":
            match = [s for s in c.sessions() if s["name"] == a["name"] and s["status"] != "retired"]
            if not match:
                raise ValueError("No existe la sesion '%s'. Use sw_session_list o sw_session_open." % a["name"])
            proj = a.get("project") or c.project
            if proj and match[0].get("project") and proj != match[0]["project"]:
                raise ValueError("La sesion '%s' es del proyecto '%s', no '%s'." % (a["name"], match[0]["project"], proj))
            c.session, c.project = a["name"], proj or match[0].get("project")
            return {"session": c.session, "project": c.project, "info": match[0]}
        if operation == "sw_session_open":
            r = c.open_session(a["name"], a["project"], a["sandbox"], a.get("mode", "launch"), a.get("sw_pid"))
            c.session, c.project = a["name"], a["project"]
            return r
        if operation == "sw_session_retire":
            r = c.retire(a["name"])
            if c.session == a["name"]:
                c.session = None
            return r
        if operation == "job_status":
            j = c.get(a["job_id"]); j.pop("result", None); return j
        if operation == "job_result":
            return c.get(a["job_id"])
        if operation == "sw_lease_acquire":
            return c.lease(a["paths"], a.get("ttl_s"))
        if operation == "sw_lease_release":
            return c.release(a["paths"])
        if operation == "sw_queue":
            return c.queue()
        if operation == "sw_cancel":
            return c.cancel(a["job_id"])
        if operation == "sw_recover":
            return c.recover()
        args = dict(a)
        oid = args.pop("operation_id", None)
        return c.submit(operation, args, operation_id=oid, priority=int(os.environ.get("SW_PRIORITY", "5")))
    except OSError as e:
        raise ValueError("Broker no disponible (%s). Arranque broker\\swbroker.py" % e)


m.call = call
if __name__ == "__main__":
    m.serve()
