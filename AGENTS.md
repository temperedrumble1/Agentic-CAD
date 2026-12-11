# Agentic-CAD — guía para agentes (léela primero)

Agentic-CAD deja que un agente de IA (Claude Code, Codex, etc.) maneje software CAD/CAE de escritorio en Windows por medio de servidores MCP.
Versión oficial: **v3 (2026-11-18)**. El historial está en `CHANGELOG.md` y las tareas pendientes en `MEJORAS_FUTURAS.md`.

## Qué hay en cada carpeta

| Carpeta | Para qué | Cuándo usarla |
|---|---|---|
| `Agentic-Solidworks/` | Puente MCP para SOLIDWORKS (Phase0Bridge v3): piezas, ensambles, relaciones de posición, engranes, Motion, planos con cotas, exportación PDF/STEP/PNG, Flow Simulation | Cualquier tarea en SOLIDWORKS. **Es lo principal.** |
| `Agentic-Altair-Inspire/` | Puente para Altair Inspire (diseño generativo/optimización). Su guía está en `docs/START.md` | Solo si el usuario tiene Altair Inspire y pide optimización topológica o diseño generativo |
| `_legado_v1/` | Agentic-CAD original de octubre (controlador antiguo y FlowWorker) | Solo como referencia histórica. **No ejecutar**: lo reemplaza la v3 |

## Arranque rápido (SOLIDWORKS)
1. Lee `Agentic-Solidworks/LEEME PRIMERO.txt`, que explica la instalación y cómo registrar el MCP.
2. Revisa la conexión con `bridge_ping` y luego `diagnostics`. Si `connected=false`, no sigas: pide al usuario que abra SOLIDWORKS.
3. Las operaciones que escriben se encolan. Llama `job_status` y `job_result` con el `job_id` (es el mismo que el `operation_id`).
4. Al terminar, ejecuta `documents.close_all_owned` y después `mcp_server.py stop`.

## Qué herramienta usar para cada tarea
- **Conocer el estado:** `diagnostics`, `documents.list`, `documents.status` (handles y memoria).
- **Piezas:** `part.create_parametric` (prisma), `part.create_pipe`, `part.create_elbow`. Para formas complejas, importa un STEP hecho afuera (CadQuery, etc.).
- **Ensambles:** `assembly.add_components`, `assembly.list_faces` (da el `face_index`), `assembly.add_mate`, `assembly.add_gear_mate`, `assembly.set_fixed`, `assembly.mates`, `assembly.component_pose`.
- **Simulación de movimiento:** `motion.run`. Es EXPERIMENTAL: el cálculo corre, pero no genera el AVI. La velocidad va en rad/s.
- **Fluidos:** `flow.inspect`, `flow.qualify`, `flow.read_result`.
- **Planos:** `drawing.new`, `drawing.add_model_view`, `drawing.insert_model_dimensions`, `drawing.list_view_edges`, `drawing.add_dimension`, `drawing.notes`, `drawing.draw`, `drawing.export_png`, `document.export` (PDF o STEP).
- **Medir:** `geometry.mass_properties`, `geometry.component_boxes`, `geometry.component_tree`.

## Reglas de seguridad (obligatorias)
- **Nunca** cierres ni mates SLDWORKS.exe. **Nunca** toques documentos que el usuario tenga abiertos sin guardar.
- El puente solo cierra los documentos que él abrió. Puede tener hasta 3 visibles a la vez (`Safety.cs`).
- Vigila `documents.status`. Si los handles de SLDWORKS pasan de ~12 000, o GDI/USER de 8 500, cierra lo tuyo y pide reiniciar SOLIDWORKS.
- No uses `hidden:true` en `part.import_step`, porque deja documentos huérfanos.
- Todo se escribe dentro del sandbox `<proyecto>\cad\sandbox_puente\` (ver `start.ps1 -Proyecto`).

## Varios agentes a la vez (v3.2, en pruebas)
Si existe el broker (`Agentic-Solidworks/broker/`, ver su README), **no hables directo con el puente**: usa `mcp_proxy.py` o `swq.py`.
Cada agente debe elegir o crear una **sesión con nombre** (`<proyecto>-<agente>`, p. ej. `dinamica-claude`) antes de cualquier operación CAD, y declarar su proyecto (`SW_PROJECT`). Una sesión equivale a una instancia de SolidWorks; nunca mandes trabajo a la sesión de otro proyecto. Las instancias extra no tienen AutoRecover, así que guarda seguido.

## CAD a partir de fotos (obligatorio)
Sigue `Agentic-Solidworks/fidelity/PROTOCOLO_FOTO_A_CAD.md`: primero la ficha de rasgos (todo lo visible, con evidencia), luego modelar con `parts_lib`, después la trazabilidad (`revisar.py traza`) y por último la superposición (`revisar.py comparar`).
Los conteos (dientes, nervios, agujeros) **nunca se suponen**: los cuenta una persona o vienen de la ficha del fabricante. Si no se mide, se marca como supuesto y se dice. No presentes un CAD como "idéntico" si no pasó la compuerta.

## CAD realista = piezas redondeadas (obligatorio)
Una pieza manufacturada (fundida, forjada, estampada o maquinada) casi nunca tiene aristas vivas ni secciones cuadradas. Si el objetivo es un CAD realista o fiel a fotos:
- Toda pieza lleva redondeos: acuerdos interiores (R2–R6 en fundición/forja), aristas exteriores suavizadas (R0.5–R3) y chaflanes en bordes maquinados y agujeros. Una caja o un prisma sin redondeos se considera **incompleto**, no "simplificado".
- Bielas, manivelas, brazos y soportes: secciones con transiciones suaves (cuerpo en I con acuerdos, ojos tangentes al cuerpo), nunca uniones a escuadra.
- Ejes: escalones con acuerdo, chaflán de entrada, y la geometría real de los extremos (cilindro + cono, roscas, chavetas, tuerca o tornillo de fijación). Nada "encaja solo": modela el elemento de sujeción.
- Un ensamble que debe moverse lleva relaciones de posición que dejan los grados de libertad reales (concéntricas/coincidentes), no componentes fijos; comprueba el giro completo sin interferencias.
- Antes de entregar, revisa cada pieza buscando aristas vivas y cuenta cuántas tienen redondeo; menciona las que queden sin él y por qué.

## Geometría justificada (obligatorio)
Ninguna geometría se dibuja "porque sí". Cada forma, sección, perfil, altura y unión tiene una razón concreta: función, carga, fabricación, montaje, acceso, ergonomía, sensor o norma. Un prisma rectangular también necesita esa razón.
- **Sección según la carga:** torsión o carga que gira → tubo redondo; flexión en un plano → peralte en ese plano; marco soldado con paneles → PTR; solo tensión → solera, varilla o cable.
- **Primero lo que existe:** perfiles comerciales del catálogo del proveedor, piezas compradas con sus barrenos de montaje, piezas de reúso inventariadas. Las piezas impresas llevan nervios y acuerdos, no bloques macizos.
- **Prohibido:** bloques de relleno como soportes; piezas flotando sin unión; motores sin transmisión; montajes que anulan la función (una celda de carga apoyada completa no mide); medidas redondas sin origen.
- **Si se usa chatarra:** diseña con familias de medidas, identifica el material, mide el espesor real y calcula con él.
- **Entregable:** una ficha de justificación por pieza. No se entrega con filas SIN RAZÓN.

Detalle en `CRITERIO_GEOMETRIA_JUSTIFICADA.md`.

## PENDIENTE: cambiar la extensión instalada de Altair Inspire (anotado 2026-12-10)
En esta PC sigue instalada la extensión vieja `%APPDATA%\Altair\Inspire2026\extensions\PMTVAAgentBridge\`. El repositorio ya usa el nombre nuevo `Agentic-Altair-Inspire\bridge_ext\AgenticInspireBridge\`.
Antes de la próxima vez que se use Inspire, y **con Inspire cerrado**:
1. Copia `bridge_ext\AgenticInspireBridge\` (`plugin.py` y `plugin.xml`) a `%APPDATA%\Altair\Inspire2026\extensions\AgenticInspireBridge\`.
2. Mueve la carpeta vieja `PMTVAAgentBridge` a un respaldo, por ejemplo `extensions\_respaldo\`. No la borres hasta comprobar que la nueva funciona.
3. Abre Inspire y verifica que el puente responda en `127.0.0.1:58201`. Si se recarga en vivo, usa `em.load('AgenticInspireBridge')`.
4. Las variables `PMTVA_*` y el token `%TEMP%\pmtva_bridge.token` siguen aceptándose como respaldo, pero lo correcto ahora es `AGENTIC_INSPIRE_*`.
5. Si algún proyecto (por ejemplo PMTVA) llama `em.load('PMTVAAgentBridge')`, cámbialo al nombre nuevo.
Cuando esté hecho y verificado, borra esta sección de `CLAUDE.md` y de `AGENTS.md`.

## Mantener actualizado GitHub (solo el propietario)
Este repositorio es público y está en GitHub. La copia de GitHub solo cambia cuando alguien la sube.
Cada cierto tiempo, y siempre después de cambios importantes, el propietario debe hacer commit y push para que GitHub no quede atrasado.
Antes de subir, revisa que no entren tokens, contraseñas, rutas con nombres de usuario ni datos de otros proyectos.
Un agente solo hace push si el propietario se lo pide, y nunca con `--force`. Quien no sea propietario propone sus cambios con un fork o un pull request.

## Problemas conocidos
Revisa `Agentic-Solidworks/NOTAS_PRUEBAS_v3.md`, sección "Limitaciones pendientes", y `MEJORAS_FUTURAS.md`. Las unidades no son uniformes: algunas herramientas usan pulgadas o pies y otras metros o mm. Revisa el esquema de `tools/list` antes de llamar una herramienta.

## Si el puente no alcanza
Si una tarea necesita algo que el puente no tiene, agrégalo a `MEJORAS_FUTURAS.md` con la fecha y el caso de uso. Si el usuario te lo permite, impleméntalo: es un archivo `.cs` en `bridge/`, se registra en `mcp_server.py` y se compila con `build.ps1` con el puente detenido. Después súbele la versión en `CHANGELOG.md`.

## Auditoría geométrica nativa (obligatoria)
Antes de entregar un CAD: `fidelity/audit_brep.py` sin defectos, `geometry.check_bodies` con fallos = 0 y superficies = 0 en cada pieza importada, y revisión visual de cerca de cada pieza por arriba y por debajo. Detalle en `Agentic-Solidworks/fidelity/PROTOCOLO_FOTO_A_CAD.md`.
- Un sólido válido no prueba que el rasgo exista. En las roscas se cuentan los hilos sobre una generatriz (una booleana con hélice puede devolver el cilindro liso con `isValid()=True` si la costura del cilindro coincide con el arranque de la hélice; se gira el núcleo y se repite).
- `motion.run` recibe la velocidad en **rad/s** (10 rpm = 1.0472). La pose se lee cuando deja de cambiar, no justo después de calcular.
