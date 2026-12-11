# Scilab 2025.0.0 — Capacidades verificadas (proyecto anfitrión)

Instalación: `C:\Program Files\scilab-2025.0.0` (winget `Scilab.Scilab`).
Uso previsto: dinámica/control, máquina de estados, G5-LR screening, pre-HIL.

## Headless verificado (2026-10-12)
- **CLI correcta**: `WScilex-cli.exe -nb -f <script.sce>` (el binario de consola es
  `WScilex-cli.exe`, NO `Scilex.exe`, que se cuelga esperando interacción).
- **Opción obsoleta**: `-nwni` ya no es soportada en 2025.x. No la uses.
- Si el script acaba sin `exit`, el proceso se queda en prompt `-->`: todo script
  headless debe terminar en `exit`. El wrapper `tools/wrappers/scilab.ps1`
  mata el proceso al timeout por si acaso.
- Cadenas: comillas dobles internas se duplican (`""`), NO `\"` (el JSON incrustado
  necesita ese escape de Scilab).
- Salida: emite marcador `PMOUT_JSON<json>`; el wrapper extrae la carga.

## Prueba de humo verificada
`tools/wrappers/smoke_ode.sce` integra `y'=-y` por `ode("rk",...)` → y(1)=e⁻¹ con
error relativo 2.31e-14. Re-ejecutable vía wrapper.

## Limitaciones registradas
- Xcos necesita GUI para diseño de bloques; para pura simulación/evaluación headless
  usar `.sce` plano.
- Sin tolerancia a scripts no terminados en `exit` (se cuelga; wrapper lo cubre).
