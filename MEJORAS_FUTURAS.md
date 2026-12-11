# Mejoras futuras de Agentic-CAD (lista de tareas)

Si un agente tiene tiempo y permiso, debe resolver estas tareas en orden de prioridad. Al terminar una, márcala [x] y anótala en CHANGELOG.md.
Si encuentras una tarea que el puente no puede hacer, agrégala aquí con la fecha y el caso de uso.

## Complementos de SOLIDWORKS por integrar (inventario 2026-12-10)
- [ ] Revisar `Agentic-Solidworks/COMPLEMENTOS_SOLIDWORKS.md`. Ahí están los complementos instalados, su prioridad y qué investigar antes de integrarlos. Hasta hoy solo se han usado CAM y Flow Simulation.
- [ ] **CircuitWorks (interés prioritario del propietario):** meter sus propias placas PCB al sistema, revisar que quepan en la carcasa y estudiar su refrigeración con Flow Simulation.

## Alta prioridad (fallas conocidas)
- [ ] **motion.run: generar el AVI y leer resultados.** `SaveToAVI` devuelve False, `SetTime` se queda en 0.25 s y la pose no cambia. Probar `Play()` antes del AVI, `study_type` 2 o 4, e `IMotionStudyResults`. Alternativa: exportar N cuadros PNG y unirlos con ffmpeg.
- [ ] **Quitar las rutas fijas del proyecto en `Safety.cs`.** `close_discard` solo acepta `cad\R3` y `cad\R2\piezasB`. Debe aceptar el sandbox configurable.
- [ ] **assembly.interference** falla con "InterferenceDetectionManager unavailable". Investigar o reemplazarla por un chequeo de cajas o volúmenes.
- [ ] **drawing.new oculto** no permite insertar vistas (`CreateDrawViewFromModelView3` falla). Buscar la forma de hacer planos sin ventana.
- [ ] **part.import_step con hidden** deja documentos huérfanos. Agregar limpieza automática y una herramienta formal `part.import_step` documentada.

## Media prioridad (huecos funcionales)
- [ ] Unificar las unidades: todo en mm o en m, con conversión interna, y dejar las pulgadas y pies solo como opción.
- [ ] Croquis y operaciones genéricas: extruir o revolver cualquier perfil, barrenos, redondeos, chaflanes y patrones.
- [ ] Tabla de materiales (BOM) nativa y cajetín con formato de hoja en los planos.
- [ ] Asignar materiales a piezas (para la masa real y para Simulation).
- [ ] SOLIDWORKS Simulation (FEA estático): cargas, sujeciones, malla y lectura de esfuerzos y FS.
- [ ] Engranes con involuta reales (Toolbox o una ecuación) en vez de dientes trapezoidales.
- [ ] `assembly.list_faces` es lento en piezas con más de 1000 caras (≈1 min). Agregar filtros o caché.
- [ ] Herramienta de auto-chequeo que cuente handles y cierre los documentos huérfanos.

## Baja prioridad (comodidad)
- [ ] Script `install.ps1` único: instala, compila, registra el MCP en Claude Code o Codex y hace ping.
- [ ] Compilar automáticamente contra la versión de SOLIDWORKS instalada (2023, 2024, 2025…).
- [ ] Pruebas de aceptación en una PC limpia, documentando qué falla.
- [ ] Actualizar Agentic-Altair-Inspire con el mismo protocolo MCP y job_id que el de SOLIDWORKS.
- [ ] Traducir las descripciones de las herramientas a un solo idioma.

## Añadido 2026-11-22 (ver PLAN_MEJORA.md)
- [ ] [SW libre] Probar `broker/` contra el puente real (latencia, `recover` con el proceso real, 3 agentes concurrentes).
- [ ] [SW libre] Importar los STEP de `parts_lib/out/` con `part.import_step` y comparar `geometry.mass_properties` con el volumen de CadQuery.
- [ ] Confrontar `parts_lib/specs.py` (verified=false) con fichas del fabricante del proyecto de tuberías.
- [ ] Operaciones C# P1: croquis con restricciones + `IsFullyDefined`, revolución/barrido/recubrimiento, redondeo/chaflán, patrones, BOM, configuraciones/tablas de diseño.
- [ ] `MaterialDb` fija en español en `R2Parts.cs`: leerla de `GetMaterialDatabases`.
- [ ] Operación `diagnostics.addins` (qué módulos hay con licencia) y Simulation/Routing/Flow completo (ver §2.2 del plan).
- [ ] [SW libre] Probar sesiones con nombre (PLAN_MEJORA §1.4, 5 pasos): licencia de la 2.ª instancia, aviso de journal, RAM, paralelo real, reservas entre instancias.
- [ ] Investigar si otra cuenta de Windows da a cada instancia su propio journal (AutoRecover).
- [ ] Decisión del usuario: ¿clave del Document Manager API (lecturas en paralelo sin abrir SolidWorks)? ¿tipo de licencia (varias instancias)?
- [ ] [SW libre] Importar engranes de `parts_lib/gears.py`, comparar masa y exportar PNG frontal para pasar la misma compuerta de superposición contra la foto.
- [ ] Probar el protocolo foto→CAD con fotos ORIGINALES (sin anotar), una pieza por foto, de una válvula real y de un engrane; reportar IoU y la desviación.
- [ ] Opcional: fotogrametría offline (COLMAP o Meshroom) más comparación malla↔CAD (distancia de Hausdorff) para piezas 3D complejas.

- 2026-12-02: `motion.run` con AVI en instancia oculta (SaveToAVI=False); `assembly.list_faces` con índices estables (hoy cambian entre cargas; proponer identificar caras por geometría dentro del propio puente); operación para activar la pestaña Modelo tras un estudio de movimiento.
