# PLAN_MEJORA — Agentic-CAD (2026-11-22)

Autor: sesión de investigación/diseño. **Regla de la sesión:** hasta que el usuario lo autorice, nada de lo de aquí se ejecuta contra SolidWorks. Todo lo "[SW]" queda como pendiente de prueba.
**Criterio permanente del usuario:** todo **offline** (sin 3DEXPERIENCE ni servicios en la nube, sin claves de API de LLM en el puente), y la investigación debe apoyarse en la **comunidad** (GitHub, foros, testimonios) más la documentación oficial local de SolidWorks.

---
## 0. Resumen ejecutivo
| # | Objetivo | Decisión | Estado |
|---|---|---|---|
| 1 | Concurrencia ordenada | **Broker** local (`broker/`) delante del puente: un único dueño de la cola, prioridades, identidad de agente, arrendamientos (leases) por documento, timeouts, auditoría JSONL, API HTTP (127.0.0.1 + token), CLI `swq.py` y proxy MCP (`mcp_proxy.py`). El puente C# sigue siendo el único dueño de COM. | Fase 1 — implementado y probado sin SW |
| 2 | Más funciones de ingeniería | Inventario y prioridad en §2. Primero lo que ya tiene API estable y documentación oficial local (revolución, barrido, recubrimiento, redondeos/chaflanes, patrones, propiedades, BOM, configuraciones, Pack and Go), luego Simulation/Flow/Routing. | Fase 3 — diseño; código tras SW libre |
| 3 | Calidad del CAD | Estándar de detalle (§3) + biblioteca paramétrica en CadQuery (`parts_lib/`) que genera STEP de **un solo sólido** a partir de fichas (ASME B16.5, ISO 4014/4032/7089, NPT…), con verificación geométrica automática y render. | Fase 2 — implementado y probado sin SW |

---
## 1. Concurrencia: investigación y diseño

### 1.1 Qué dice la comunidad (con fuentes)
- **Todos los proyectos MCP de SolidWorks serializan en un solo hilo STA.** `haunchen/solidworks-mcp` (HTTP, singleton STA, `sw.execute(func)` con asyncio+Future; **sin autenticación**, escucha por defecto en LAN), `hjbaard/SolidWorks-MCP` (`com_worker.py`, STA dedicado, early binding obligatorio, 764 tests con cálculo a mano), `Radityaaa04/Solidworks-MCP` (cola STA con `PumpWaitingMessages`, `swShowErrorsEveryRebuild=False`, `swOpenDocOptions_Silent`), `EdwardNguyen2854/dnk-mcp-solidworks` (STA + **timeout por llamada 180 s** que marca el worker como bloqueado; guardia de diálogo modal; checkpoints y rollback; Apache-2.0).
- **Ninguno resuelve multi-agente** (cola con prioridades, identidad, bloqueo por documento). Es el hueco que cubre el broker. Issue #131 de `lqepoch/solidworks_mcp` pide justo "HTTP solo con autenticación, sin listener no-loopback por defecto, Worker local/privado": lo adoptamos (127.0.0.1 + token).
- **Lecciones de fallos reportados:** `HoleWizard5` crasheó SolidWorks (mfc140u.dll) y `rib` no construye en SW2026 SP0 (dnk); congelamientos tras muchas llamadas de dibujo → desactivar "Enhanced graphics performance" (hjbaard); caché `gen_py` corrupta → borrarla; plantilla de pieza Y-up vs Z-up en 2025+ (hjbaard). Los guardamos como riesgos conocidos (§4).
- **Varias instancias de SLDWORKS.exe**: foros de SolidWorks (3dswym) y CodeStack: es posible (hasta ~9 en segundo plano en un caso), pero un usuario lo califica de "terriblemente feo", `CreateObject("SldWorks.Application")` **no garantiza** proceso nuevo (a veces se engancha a la instancia existente; hay que arrancar el proceso con `Start-Process` y tomarlo del Running Object Table por PID), cada instancia pelea por el **mismo archivo de journal** (hay que dar a cada una un directorio de journal distinto vía registro) y se reportaron cierres inesperados de instancias en segundo plano. PTC documenta 2+ workers por host como configuración soportada, pero eso es para sus adaptadores, no para la API general.
- **Document Manager API** (oficial, `swdocmgrapi`): lee propiedades, configuraciones, referencias **sin abrir SolidWorks ni consumir licencia**, pero exige una *license key* aparte (portal de soporte, requiere suscripción) y no puede abrir archivos de versiones más nuevas. Útil como carril de **lectura paralela** si el usuario consigue la clave. [pendiente: decisión del usuario]

### 1.2 Límites reales
1. **Un hilo STA por instancia**: la API COM de SolidWorks no es multihilo. Dos agentes nunca ejecutan en paralelo en la misma instancia; solo se ordenan. (El puente ya cumple: un worker STA.)
2. **Licencia**: una licencia standalone/red normalmente permite **una sesión interactiva por equipo**; instancias adicionales dependen del tipo de licencia (red/SNL permite varias si hay asientos). No se asume nada: la Fase 4 solo se activa si el usuario confirma su tipo de licencia.
3. **Memoria y handles**: el puente ya mide handles (~12 000 = alerta) y GDI/USER (8 500). Cada instancia extra multiplica el consumo (la sesión de Dinámica llegó a 1.6–1.9 GB con un solo ensamble grande).
4. **Modal/CommandInProgress**: un diálogo modal bloquea todo el hilo; ninguna cola lo resuelve por sí sola → timeouts + supresión de diálogos + recuperación (§1.3).
5. **Diálogos de 3DEXPERIENCE/Connected** (offline): usar *Work Offline* (documentado en ayuda local de SW 2025, máx. 30 días consecutivos en licencias online) o licencia standalone; bloquear salida por firewall si se quiere garantía. Pendiente: confirmar el tipo de licencia del usuario.

### 1.3 Arquitectura elegida (Fase 1, hecha)
```
Agente A (Claude)  ─MCP stdio─ mcp_proxy.py ─┐
Agente B (Codex)   ─CLI swq.py───────────────┼─HTTP 127.0.0.1+token─ broker.py ─named pipe─ Phase0Bridge.exe ─COM─ SLDWORKS.exe
Agente C (Gemini)  ─HTTP/curl────────────────┘     │ cola con prioridad, leases, timeouts, auditoría JSONL, estado en disco
```
- **Broker** (`broker/broker.py`, solo biblioteca estándar de Python): un despachador, una operación activa a la vez; prioridad 0–9 con *aging* (nadie se muere de hambre); tope por agente; `operation_id` idempotente (== `job_id`, mismo contrato que en `CLAUDE.md`).
- **Leases por documento**: `POST /v1/leases` reserva rutas con TTL (renovable). Un agente que no tiene el lease no puede escribir en ese documento (su trabajo espera hasta `lock_wait_s` y falla con `lock_timeout`); lecturas siempre permitidas. Sin lease explícito, el broker toma uno automático solo durante el trabajo.
- **Timeouts sin matar SolidWorks**: `timeout_s` por trabajo. Al vencer: estado `timed_out`, el broker **pausa el despacho** (el hilo STA sigue ocupado) y sigue consultando al puente hasta `hard_timeout_s`; si no termina → estado del broker `needs_attention` y ruta de recuperación **solo del proceso puente** (nunca SLDWORKS; el código se niega si el proceso se llama sldworks): `POST /v1/recover` mata el PID del puente, marca el trabajo como `interrupted` (el puente ya lo hace al reiniciar) y arranca con `restart_cmd`. SolidWorks y sus documentos quedan intactos.
- **Auditoría**: `audit.jsonl` (agente, trabajo, operación, resumen de argumentos, estado, duración, resultado/err).
- **Persistencia**: cada trabajo en `state/jobs/<id>.json`; al reiniciar el broker los `queued` se reencolan y los `running` se reconcilian consultando al puente por `operation_id`.
- **Interfaces**: HTTP (cualquier agente, incluso `curl`), CLI `swq.py`, y `mcp_proxy.py` (mismas herramientas que `mcp_server.py` + `sw_lease_acquire/release/list`, `sw_queue`). Identidad por `SW_AGENT_ID`.
- ~~Fase 4: pool de instancias~~ → rediseñado e implementado como **sesiones con nombre** (§1.4).

### 1.4 Sesiones con nombre = varias instancias de SolidWorks (v3.2, implementado; sin probar con SW)
**Por qué sí se puede** (evidencia de la comunidad, aunque nadie lo combina con una cola multi-agente):
- Cada `SLDWORKS.exe` se registra en la Running Object Table como `SolidWorks_PID_<pid>` y, al terminar de arrancar, como `SolidWorks_LaunchComplete_PID_<pid>`. Esto lo usan xCAD (`SwApplicationFactory.FromProcess` → `GetMonikerName` = `SolidWorks_PID_{id}`), CodeStack ("connect to specific session") y `ycpss91255-lab/Solidworks-MCP` (4 sesiones simultáneas en SW 2023).
- `GetActiveObject("SldWorks.Application")` (lo que hacía el puente) **se pega a cualquier instancia**: con 2 procesos se conectó a la equivocada (`anthonyedgar30000/Solidworks` PR #11). Por eso el puente ahora se ata por PID vía ROT (`bridge/Instance.cs`).
- Argumentos de arranque (código de xCAD): `/r` = silencioso (sin splash ni ventanas emergentes), `/b` = segundo plano (Task Scheduler, Professional+), `/SWSafeMode /SWDisableExitApp` = modo seguro.

**Límites reales encontrados:**
1. **Journal/AutoRecover:** la 2.ª instancia y siguientes muestran "Unable to create the journal file… Another SOLIDWORKS process may be running". Cambiar la clave `HKCU\Software\SolidWorks\SOLIDWORKS <año>\ExtReferences\SolidWorks Journal Folders` **no funcionó** en SW 2023 (probado por ycpss91255-lab), ni con `SetUserPreferenceStringValue`, APPDATA distinto ni `RegOverridePredefKey`. Lo único que funcionó fue cerrar el aviso por PID (botón 2). ⇒ las instancias extra **no tienen AutoRecover**: hay que guardar seguido. Pendiente: probar con otra cuenta de Windows.
2. **Nivel de integridad:** la ROT no se ve entre procesos elevados y no elevados (Seiraiyu/solidworks-mcp #38). Puente, broker y SolidWorks deben ir **sin "Ejecutar como administrador"**; el gestor se niega si corre elevado.
3. **Licencia:** con SNL (red) cada sesión ocupa un asiento; con standalone no hay documentación clara (los revendedores dicen "1 máquina, 1 usuario"). **Hay que probarlo en esta PC** (¿abre una 2.ª instancia sin pedir licencia?).
4. **Memoria:** medido hoy: **5.8 GB libres** con el SolidWorks de Dinámica abierto. Cada instancia vacía ocupa ~0.5–1 GB y con un ensamble grande llegó a 1.6–1.9 GB ⇒ en esta PC caben **1–2 instancias extra** como mucho. El gestor exige ≥ 3.5 GB libres y un tope (`--max-instances`, 2 por defecto).
5. **RAM compartida y add-ins:** el aislamiento por PID no aísla memoria (ycpss91255-lab). Flow Simulation/Simulation pueden tener su propio límite de una sesión de cálculo; probar.

**Diseño implementado:**
- **Sesión** = nombre obligatorio + proyecto + `SLDWORKS.exe` (PID) + puente propio (`Phase0Bridge.exe <sandbox> <pipe> <pid>`) + tubería propia `phase0-solidworks-<sesiónWindows>-<nombre>` + sandbox propio (los `_jobs` del puente chocarían si se compartiera).
- **Nombre obligatorio:** `^[a-z][a-z0-9-]{2,47}$`; convención `<proyecto>-<agente>` (p. ej. `dinamica-claude`, `banda-codex`). Sin sesión no se ejecuta ningún trabajo. Si el agente declara su proyecto (`SW_PROJECT`) y no coincide con el de la sesión, el broker lo rechaza. En MCP, el agente debe llamar `sw_session_use`/`sw_session_open` antes de cualquier herramienta CAD.
- **Modos:** `launch` (el broker arranca un SolidWorks nuevo con `/r`, cierra el aviso de journal de ESE PID y ata un puente) y `attach` (ata un puente a un SolidWorks ya abierto por PID). La instancia del usuario se registra como `principal` con el puente clásico.
- **Un carril por sesión:** paralelo entre instancias, en serie dentro de cada una; un cuelgue pausa solo su sesión.
- **Reservas globales:** un documento reservado no puede escribirse desde otra instancia, ni siquiera por el mismo agente (SolidWorks lo abriría como solo lectura en la segunda).
- **Nunca se cierra SolidWorks**, tampoco el lanzado por el broker: `retire` solo saca la sesión de servicio; cerrar la ventana lo decide el usuario.
- **Pruebas sin SW:** 18 en `broker/tests` (paralelismo entre sesiones, serie dentro, nombre y proyecto obligatorios, reservas entre instancias, cuelgue aislado, recuperación, gestor con procesos simulados). El puente C# compila (`csc` en una carpeta temporal; no se ejecutó).
- **Prueba propuesta con SW libre (en orden):** (1) puente nuevo en modo clásico = mismo comportamiento; (2) `attach` por PID a la instancia del usuario; (3) `launch` de una 2.ª instancia: licencia, aviso de journal, RAM; (4) dos agentes en paralelo en sesiones distintas; (5) el mismo archivo desde dos sesiones → `lock_timeout`.

---
## 2. Funciones de ingeniería (API de SolidWorks)

### 2.1 Inventario de lo que hay hoy (v3, 87 operaciones)
Piezas: prisma, tubo, codo, tee, reductor/buje, unión, válvula genérica, bomba, tanques, torre, placa; `part.build` (revolución/boss/corte con círculo, rect, polígono, hex, roscas cosméticas, material, propiedades, color); `part.import_step`.
Ensambles: componentes, mates (7 tipos + engranes), fijar, poses, Pack and Go, retransform, reemplazar. Dibujos: hojas, vistas modelo/detalle, cotas (modelo y por arista), notas, PNG/PDF. Medir: masa, cajas, árbol. Propiedades personalizadas. Flow Simulation (inspect/qualify/read_result). Motion (experimental).

### 2.2 Faltantes priorizados (utilidad en ingeniería ÷ riesgo)
| P | Función | API oficial (ayuda local de SW) | Notas / riesgo conocido por la comunidad |
|---|---|---|---|
| P1 | **Croquis genéricos + restricciones + comprobación "totalmente definido"** | `ISketchManager`, `AddConstraint`, `ISketch.GetStatus`/`IsFullyDefined` (`andrewbartels1` implementa `check_sketch_fully_defined`) | Base de todo lo demás. |
| P1 | **Revolución, barrido, recubrimiento (loft), extrusión/corte genéricos** | `FeatureRevolve2`, `InsertProtrusionSwept4`, `InsertProtrusionBlend2`, `FeatureCut4` | Radityaaa04 y hjbaard ya los usan. |
| P1 | **Redondeos, chaflanes, cascarón, patrones, simetría** | `FeatureFillet3`, `InsertFeatureChamfer`, `InsertFeatureShell`, `FeatureLinearPattern4`, `FeatureCircularPattern5`, `MirrorFeature` | `rib` no construye en SW2026 SP0 (dnk): evitar nervios por API; modelarlos como extrusión. |
| P1 | **Propiedades de masa + material + BOM nativa** | `IMassProperty`, `SetMaterialPropertyName2`, `InsertBomTable4` | BOM en planos pendiente en MEJORAS_FUTURAS. |
| P1 | **Configuraciones y tablas de diseño** | `AddConfiguration3`, `InsertFamilyTableNew`/Excel `InsertDesignTable` | Excel es local, sin red. Permite una pieza paramétrica con N tamaños. |
| P2 | **Interferencias** | `IInterferenceDetectionMgr` (falla hoy: "unavailable") | Alternativa: volumen de intersección por `Body2.Operations2(swBodyIntersect)` sobre `GetBodies`. |
| P2 | **Hole Wizard / roscas** | `HoleWizard5`, roscas cosméticas `InsertCosmeticThread` | **`HoleWizard5` crasheó SW2026 SP0 en dnk**: probar en copia, con guarda de timeout. Alternativa robusta: cilindros de rosca en la biblioteca. |
| P2 | **Toolbox / piezas de biblioteca** | No hay API de "insertar tornillo"; el *Toolbox API* es solo para PDM. Vía práctica: abrir el .sldprt del Toolbox con `OpenDoc6` + `AddComponent5` + mates por cara (`assembly.list_faces`). | Offline: Toolbox es local. |
| P2 | **Planos normalizados**: cajetín con formato de hoja, símbolos, tolerancias, GD&T, globos | `InsertBOMBalloon`, `InsertGtol`, hojas con formato `.slddrt` | |
| P2 | **Pack and Go / exportaciones** (STEP, IGES, DXF, STL, PDF, eDrawings) | `ModelDocExtension.SaveAs3`, `swExportDxf` | |
| P3 | **Simulation (FEA estático)** | `SolidWorks.Interop.cosworks`: `CosmosWorks`, `ActiveDoc`, `CreateStudy`, `AddMaterial`, `AddRestraint`, `AddLoad`, `CreateMesh`, `RunAnalysis`, resultados (`ICWResults`). Ejemplos oficiales "Analyze Part" y "Run Studies in Batch Mode" | Add-in a cargar con `LoadAddIn`; en foros hay quejas de que no carga: verificar `SetAddinCallbackInfo`/habilitar en Herramientas>Complementos. Requiere licencia Simulation. |
| P3 | **Flow Simulation completo** (proyecto, condiciones de frontera, metas, malla, resultados) | `FlowSimulation` COM; la comunidad (Univ. Fulda, MATLAB↔FloEFD) lo hizo con adaptador C++; ya hay `flow.qualify/read_result` | Ya parcialmente en el puente. Extender con CFD paramétrico. |
| P3 | **Routing de tuberías** | `SolidWorks.Interop.SWRoutingLib`: `IRouteManager` (via `IAssemblyDoc.GetRouteManager`), `AddToRoute`, `ExportPipeData`, `CreateFlattenRoute`; add-in `sldrtadd.dll`; ejemplos oficiales "Add to Route", "Export Pipe Data" | Requiere licencia Premium. Muy útil para el proyecto de tuberías. |
| P3 | **Motion** (arreglar AVI) | `MotionStudy`, `IMotionStudyResults` | Alternativa ya usada: N PNG + ffmpeg. |
| P3 | **Plastics, Electrical, Composer, CAM, PDM** | Solo si la licencia los incluye. Se inspecciona con `LoadAddIn`/`GetAddInObject` y se reporta en `diagnostics`; no se promete soporte completo sin ver la licencia. | |

### 2.3 Enfoque "control total"
- **Escalón 1 (hecho en diseño):** operaciones tipadas y seguras en el puente C# (lo que ya existe).
- **Escalón 2 [SW]:** operación genérica `com.invoke` limitada y auditada para **leer** cualquier objeto COM (introspección: `TypeLib`, nombres de métodos) y una operación `macro.run` que ejecute un script C#/VBA **desde la carpeta sandbox** con aprobación del usuario por script. Da acceso a todos los submódulos sin esperar a que se escriba cada herramienta.
- **Escalón 3 [SW]:** descubrimiento de módulos con licencia (`diagnostics.addins`: lista de add-ins registrados y cargados).
- Prueba de contexto de la comunidad: `hjbaard` y `dnk` validan **con medidas** (masa, bbox, What's Wrong) en vez de fiarse del valor de retorno; adoptamos ese principio (`verify.*`).

---
## 3. Calidad del CAD: estándar de detalle
**Nivel de detalle (LOD):** L0 caja (hoy) · L1 silueta correcta · **L2 (mínimo exigido)** dimensiones de ficha, chaflanes, redondeos, hexágonos, roscas (representadas) · L3 detalle fabricante (marcas, asientos).
Reglas (cumplidas por `parts_lib`):
1. Toda pieza nace de una **ficha** (`parts_lib/specs/*.json` con la norma y la fuente de cada cota). Sin cota de ficha → se marca `assumed:true`.
2. **Un solo sólido válido** por STEP (si no, SolidWorks lo abre como ensamble: ya pasó en Dinámica).
3. **Detalle mínimo por familia:** tornillo (cabeza hex con chaflán 30°, vástago, punta, rosca cosmética con Ø menor), tuerca (hex con chaflán doble, barreno), brida B16.5 (cara realzada, círculo de tornillos, agujeros, cubo cónico), válvula de compuerta (cuerpo con bridas, bonete, vástago, yugo, volante de radios), codo/te de rosca NPT con hexágonos de agarre, nervios.
4. **Verificación automática:** `is_valid`, 1 sólido, volumen > 0 y dentro de ±1 % del cálculo analítico donde existe, bbox contra la ficha, sin caras degeneradas, exportación STEP e importación de vuelta; **render PNG** (z-buffer matplotlib) revisable por humanos/IA; opcional [SW]: `geometry.mass_properties` contra el volumen CadQuery.
5. Orientación estándar: eje de la pieza = Y de SolidWorks por defecto del puente; origen en el punto de conexión; documentado en el JSON de cada pieza (puertos).
6. Cada pieza lleva propiedades personalizadas (norma, designación, material, masa).

### 3.1 Fidelidad foto→CAD (v3.3, implementado; sin SolidWorks)
Fallo diagnosticado en el proyecto de la banda: las fotos mostraban alma rebajada, nervios, anillo, cubo, ventanas, dientes helicoidales y poleas dentadas, y el CAD salió con discos macizos de dientes trapezoidales rectos; los dientes se "estimaron por FFT" (±2–10). Solución en `Agentic-Solidworks/fidelity/` (protocolo en `PROTOCOLO_FOTO_A_CAD.md`):
- **Ficha de rasgos obligatoria** con evidencia y fuente por valor: los conteos nunca se suponen; un helicoidal exige ángulo, mano y foto de lado; una medida de foto exige escala e incertidumbre.
- **Trazabilidad ficha↔CAD**: bloquea rasgos visibles no modelados, valores distintos y rasgos inventados.
- **Medición** (OpenCV, offline): escala por cuadrícula (FFT con peine de armónicos y aviso de perspectiva), rectificación por homografía, borrado de anotaciones, conteo de dientes **solo de apoyo** con tira marcada para contar a mano.
- **Superposición** de siluetas CAD/foto con IoU y desviación en mm; compuerta IoU ≥ 0.97 y p95 ≤ 0.3 mm.
- **Engranes reales** en `parts_lib/gears.py`: involuta, rectos o helicoidales con mano, más llanta, alma, nervios, anillo, cubo, ventanas, agujeros y polea GT2/MXL.
- **Rango de validez medido:** ≥ 8 px por diente → 10/10. En la foto real anotada del tren el automático falló con alto acuerdo interno, por eso **nunca** es la fuente final.
- **Pendiente [SW libre]:** importar engranes de `gears.py` y comparar masa; `drawing`/PNG de SolidWorks contra la foto con la misma compuerta. Opcional: fotogrametría offline (COLMAP/Meshroom) para piezas 3D complejas como cuerpos de válvula.

---
## 4. Fases y pruebas
| Fase | Contenido | Pruebas sin SW | Necesita SW libre |
|---|---|---|---|
| 1 | Broker + swq + mcp_proxy + docs | `broker/tests/test_broker.py` (backend simulado, HTTP real) | Prueba contra puente real; `recover` con proceso puente real |
| 2 | `parts_lib` (hex, brida, válvula, rosca…) + verificación + render | `parts_lib/tests` (CadQuery) | Importar STEP y comparar masa; mirar en SW |
| 3 | Operaciones C# nuevas (§2.2 P1) | Compilar contra interops [SW instalado, no ejecutar], revisión; esquemas MCP | Todas las ejecuciones |
| 4 | Simulation, Routing, Flow completo, pool de instancias | — | Todo |

Riesgos documentados: handles/memoria; `HoleWizard5` crash; hojas ocultas sin vistas; ruta `MaterialDb` fija en español en `R2Parts.cs` (corregir: leer del registro/`GetMaterialDatabases`); `Safety.cs` con rutas fijas (ya en MEJORAS_FUTURAS).

## 5. Fuentes (comunidad y oficiales)
GitHub: haunchen/solidworks-mcp; EdwardNguyen2854/dnk-mcp-solidworks; hjbaard/SolidWorks-MCP; Radityaaa04/Solidworks-MCP; andrewbartels1/SolidworksMCP-python; raylanlin/Millwright (usa API de LLM: **no cumple offline**); lqepoch/solidworks_mcp#131; ThomasNeve/pySldWrap; kalyanpi4/pySW; Nilove2018/solidworks-api-skill. Foros: 3dswym "How to open second SolidWorks from C#", "Create new instance of SOLIDWORKS", "two solidworks application instances…"; Hymma.Solidworks `MultiInstanceSolidworksManager`; CodeStack (stand-alone). Oficial (ayuda local/instalada): API Help `swsimulationapi` (Analyze Part, Run Studies in Batch Mode), `routingapi` (Add to Route, Export Pipe Data), `swdocmgrapi`, `toolboxapi`, `ISldWorks.SetUserPreferenceToggle` (suprimir diálogos), "Offline Mode for SOLIDWORKS Connected".
