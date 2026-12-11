# Inspire 2026 — Capacidades de API verificadas

Módulo: `hwx.inspire` (disponible dentro del proceso de Inspire / bridge).
Unidades: MKS (m kg N s) — geometría en METROS.
Verificado 2026-10-10 (ver `docs/GENERATIVE_DESIGN.md`).

## Geometría
- `inspire.createSolidBlock(name=, x=, y=, z=, material=, color=)`
  — dimensiones por eje (no `size`/`center`), centrado en X,Y, asentado en Z=0..h.
- `part.features` → lista de features; filtrar por clase:
  `FeaturePlanar` (tiene `.normal`, `.location`), `FeatureVolume` (cuerpos
  optimizados/suavizados → NO tienen caras planas).
- Métodos de `Part` disponibles: `getClosestPoint`, `getFeature`, `getFeatures`,
  `midSurface`, `removeIsland`, `makeSmooth`, `shrinkWrap`,
  `convertToTriangleMesh`, `getRayIntersections`.
  (Uso directo de `getFeature`/`getClosestPoint` sobre el sólido optimizado no
  dio resultados utilizables; `getFeature(location=)` no acepta ese kwarg.)

## Cargas y soportes
- `inspire.Constraint(face, dofs="")`; `support.fixed = True`.
- `inspire.Force(face, direction=[x,y,z], magnitude=, loadCase='current')`.
- `model.loads.extend([...])`.
- `Constraint`/`Force` tienen `applyToPoint`, `applyToFace`,
  `applyToCylindricalHoleCenter` (aplicación sobre puntos/caras).

## Análisis estructural (SimSolid / OptiStruct)
- `SimSolidAnalysis(SimSolidAnalysis.Params())` — envolver en `gui.waitCursor(...)`.
- `analysis.openResults()` → `results.getMinMax(0, 'Displacement' |
  'von Mises Stress' | 'Factor of Safety', units=True)`.
- `with usingUnits("gui"):` para unidades de presentación.
- Fallo de solver → `hwx.inspire.core.FEAnalysis.RunError`.

## Diseño generativo
- `TopologyOptimization.Params()` — defaults: `objective='MAXIMIZE_STIFFNESS'`,
  `massTarget=MassTargetData{'percent':30.0}`, `thicknessConstraints.min='auto'`,
  `safetyFactor=1.2` (float), `speedAccuracy='FASTER'`.
  NO existen `massTargets` ni `elementSize` aquí (son de `OptiStructAnalysis`).
- `inspire.MeshControl('<size>', parts=<Part o lista>, name=)` — refina/engrosa.
- `TopologyOptimization(params)` → corre el solver (bloqueante).
  - `run.status`, `run.importResults()`, `run.reanalyze(density=<0..1>)`.
- `model.switchToOptimizedParts(run.name)` / `model.switchToDesignParts()`.
- Reanálisis: `OptiStructReanalysis`; validar SIEMPRE leyendo el `.out`
  (singularidad / Sum-App).

## Hallazgos verificados 2026-10-11/12 (runs\live_acceptance\reopt_embed_*, geom_equiv_*, mesh_conv_*, hm_conv_*)

- **Regiones no optimizables (pads) con interfaces de carga: FUNCIONA.**
  Receta: partes abocadas (caras coincidentes exactas), contactos auto-detectados
  (`model.updateContacts()`, tipo bonded), cargas sobre las caras EXTERNAS de los
  pads, y **NO restringir `TopologyOptimization.Params.parts`** (dejar default).
  ⚠️ Restringir `params.parts=[DesignCore]` expulsa los pads del deck y produce
  `SPCADD defines empty set` / `LOAD SID does not exist` (ERROR #1755 fatal).
  ⚠️ Embutir pads dentro del core genera "partes intersecadas" → rechazado por
  Inspire. ⚠️ Caras coincidentes + contactos explícitos pueden fallar en la
  malla de síntesis ("features got merged"): la combinación ganadora es caras
  abocadas + contactos auto + sin `params.parts`.
- **El análisis plano (OptiStructAnalysis/SimSolidAnalysis) sobre un modelo en
  vista "optimized parts" REMALLA EL DesignSpace original** (bloque 5.76 kg),
  NO el candidato materializado. Reproducido 3× (OptiStruct y SimSolid).
  La única vía que analiza el candidato: `run.reanalyze(density=...)`.
- **`density` en `reanalyze` = umbral de isosuperficie OSSmooth** (iso threshold
  sobre el campo de densidades; laplacian smoothing fijo). La malla del
  reanálisis es AUTO-derivada de la malla de la optimización (~1.94 mm en nuestra
  corrida) y NO responde a `model.maxMeshSize`, ni a `RunOptions`, ni a
  `OptiStructReanalysis.Params`. La materialización `importResults()` equivale
  al umbral ISO ≈ 0.5: para análisis fiel al sólido materializado usar
  **`density=0.51`** (masa −0.7 %, IoU 0.97 verificado). `density=0.3` produce
  un sólido ENGORDADO +36 % vs el materializado: no usar como "la" geometría.
- ⚠️ extractores de resultados por punch: el bloque CTETRA CENTER del `.pch`
  tiene VM en el campo 7; al acumular por bloque resetear por elemento
  (bug detectado y corregido: doble disparo mezclaba la tensión principal media).
- **Control de malla real del candidato solo existe OFFLINE**: exportar geometría
  OSSmooth (shell CTRIA3 + pads), remallar con gmsh (STL→volumen, tamaños
  controlados), ensamblar deck OptiStruct (reutilizar pads/SPC/PLOAD4 del deck
  de referencia, regenerar SURF del core por plano) y correr
  `inspiresolvers\2025.1\hwsolvers\scripts\optistruct.bat` directo con `-check`.
  3 niveles reales (2.8/2.0/1.5 mm) ya demostrados (δ converge 0.057 %).
- **HyperMesh batch (hmbatch) no sirve para controlar tamaño en metros**: la
  tolerancia de nodo de sesión queda fija en 0.1 (no hay setter en batch);
  *defaultremeshelems/*tetmesh modos no la respetan. Escalar a mm no lo arregla.
- **Regla de recursos en esta PC (i5-6200U, 16 GB)**: prohibido voxelización
  global >10M celdas, EDT/marching-cubes global, `trimesh.contains` sobre
  millones de puntos — congelan la máquina (incidente registrado). Jobs >2 GB
  estimados: rediseñar o correr fuera.

## Notas
- Extension Developer Tools (Inspire):
  `C:\Program Files\Altair\2026\Inspire2026\hwx\scripts\python\hwx\gui\demo\files\Developer\plugin.py`
  (activa Python debug / API demos / UI designer).
- Catálogo de APIs base completo: `...\hwx\inspire\__init__.py`.
- Demos oficiales: `...\hwx\scripts\python\hwx\inspire\demo\Structure.py`.
