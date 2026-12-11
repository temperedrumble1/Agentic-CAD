# SolTrace (NREL) v4.0.0-beta_v3 — Capacidades verificadas (proyecto anfitrión)

Instalación: `<TOOLS_ROOT>\SolTrace\` (portable; bootstrap
`tools\fetch_tools.ps1`). Build **Embree CPU** correcta para esta PC (no NVIDIA).
Ejecutables: `bin\SolTrace.exe` (GUI) y `bin\simdriver.exe` (batch).

Uso previsto: G2-O0/O1 (matriz Fresnel, spillage, mapa q″, errores de tracking).

## CLI batch verificada (2026-10-12)
- `simdriver.exe <input.json|input.stinput> [<out_base>] [--threads N] [--rays N]`,
  salida `<out_base>.csv` con columnas: Ray Number, Pos X/Y/Z, Cos X/Y/Z, Element, Event.
- Acepta el formato clásico `.stinput` (ver ejemplos instalados en
  `share\SolTrace\assets\examples\*.stinput` — p. ej. `simple_test_case.stinput`).
- Smoke: 10 000 rayos → 100 % trazados, sin pérdidas (`all_rays_traced:true`).
- Wrapper: `tools\wrappers\soltrace.py run <escena.stinput> [--rays N]
  [--threads N] [--out <dir>]` — imprime SOLO JSON; chequeos: CSV existe,
  rayos lanzados == trazados, eventos CREATE/REFLECT consistentes.
  Tarjeta de precaución: el driver nativo es CPU (Embree); la presencia de
  `--optix` en el help NO cubre esta build.

## Limitaciones registradas
- El release estático v3.4.0 no tiene binarios; usar la beta v3 (única con
  Windows x64 publicada). La GUI no se ha lanzado aquí (política de no alterar
  sesión del usuario); el uso agente es por CLI.
- El .stinput no documenta potencia por fila: la energía se infiere por conteo
  de rayos (SolTrace asume rayos equiponderados por defecto).

## NO hay todavía
- Escena óptica real del proyecto anfitrión (matriz 2×2 Fresnel con pitch 350.91 mm y envelope
  345.91×345.91×2 mm ¿a confirmar por proveedor; HOLD del maestro). Cuando haya
  CAD/STEP del proveedor o escena proxy explícita, se construye `o1_*.sun/.stinput`.
