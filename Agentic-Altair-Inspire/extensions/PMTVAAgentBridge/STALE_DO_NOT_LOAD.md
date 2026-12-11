# STALE — NO CARGAR (desactivado 2026-10-10, defecto D6)

Esta carpeta contiene una versión **obsoleta** de la extensión `PMTVAAgentBridge`
(implementación antigua, `PORT=58200`, **sin** dispatcher de MainThread y con un
**bloqueador de imports globales** `_Blocker` en `sys.meta_path`).

- **Fuente CANÓNICA:** `C:\PMTVA\Agentic-CAD\Agentic-Altair-Inspire\bridge_ext\PMTVAAgentBridge\`
  (puerto **58201**, dispatcher por MainThread, handlers `ping/state/exec/snapshot/shutdown`).
  Es la que la sesión funcional de Inspire carga realmente (log `stage=import`).
- **Riesgo:** si esta copia obsoleta se cargara, registraría un servidor en 58200 y
  bloquearía imports globales de Python dentro del proceso de Inspire.
- **Estado:** desactivada renombrando `plugin.xml` → `plugin.xml.disabled`.
  El código (`plugin.py`) se conserva como referencia (no se borra).
- **Reactivar (NO recomendado):** renombrar `plugin.xml.disabled` → `plugin.xml`.

Ver `docs/RUNTIME.md` (§ Rutas de evidencia / arquitectura) y el informe de la misión
`reliability_20261010` para el detalle.
