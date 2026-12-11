# TESPy + iapws + CoolProp — Capacidades verificadas (PMTVA)

Entorno aislado: `C:\PMTVA\tools\pmtva-env` (venv, NO versionado; bootstrap con
`tools\fetch_tools.ps1` y `python\requirements-pmtva.txt`).

Uso previsto: cierres IF97 (G1-M0), ciclos Rankine de M-LP0, NPSH de P-101/P-102.
todo según MEAS-001 (SIM, no MEDIDO).

## Entry point verificado (2026-10-12)
`tools\wrappers\pmtva_thermo.py` (imprime SOLO un JSON):
- `if97 --P <MPa_abs> --T <K>` → propiedades por iapws + cross-check CoolProp.
  Verificado contra el punto DB-MLP0 (0.4 MPa, 421 K → h=2747.87 kJ/kg,
  fase Vapor; iapws vs CoolProp difieren 1.5e-6 → `cross_ok`:true).
- `cycle-mlp0` → h_fg(4bar)=2133.33 kJ/kg, Qmax 12 kW → mdot_max ≈ 20.25 kg/h
  (cabeza de 4.25 kg/h sobre el diseño de 16 kg/h del maestro; sin η_is del
  scroll — ése sigue HOLD-VENDOR).

## Trampas pagadas/lección registrada
- iapws devuelve a veces numpy scalars → castear a float/str antes de
  JSON (si no: TypeError no serializable al lanzar, detectado y corregido).
- Nunca instalar paquetes pesados globalmente: siempre `tools\pmtva-env`.
- El punto M-LP0 del documento es SOBRE ATMÓSFERA en el maestro (registrar
  siempre si la entrada al wrapper es absoluta o manométrica: este wrapper usa
  ABSOLUTA; M-LP0 dice P_in=4.0 bar_abs).

## Lo que esto NO permite todavía
No hay modelo M-LP0 en TESPy todavía: sólo propiedades y chequeo energético del
duty de vapor. Tampoco FMUs de control (eso es Scilab/U95-otro carril).
