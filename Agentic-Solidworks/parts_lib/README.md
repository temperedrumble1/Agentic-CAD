# parts_lib — piezas paramétricas detalladas (CadQuery, offline)
Estándar de detalle L2 (ver PLAN_MEJORA.md §3). `python build_catalog.py` genera `out/*.step|json|png`; `python -m unittest discover -s parts_lib/tests` verifica (sin SolidWorks).
Piezas: `hex_bolt`, `hex_nut`, `washer` (ISO), `flange_wn` (ASME B16.5 150), `gate_valve` (cuerpo, bridas, bonete, yugo, vástago, volante), `handwheel`, `hex_nipple`, `rib_plate`.
Reglas: un solo sólido válido por STEP; cada pieza lleva `meta` con norma, puertos y `verified`/`assumed`. Las tablas de `specs.py` NO están confrontadas con ficha de fabricante.
Limitaciones: roscas como anillos (no hélice); el PNG usa z-sorting simple (pueden verse artefactos en caras ocultas); pendiente [SW] importar y comparar masa.
