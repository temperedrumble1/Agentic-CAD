## v3.8 (2026-12-03)
- Nuevo `CRITERIO_GEOMETRIA_JUSTIFICADA.md`:
  - cada geometría lleva una razón (función, carga, fabricación, montaje, ergonomía, sensor);
  - tabla de sección según la carga;
  - perfiles comerciales y reúso primero;
  - tratamiento de material de chatarrería;
  - errores de lógica prohibidos;
  - ficha de justificación obligatoria por pieza.
- Regla nueva "Geometría justificada" en `CLAUDE.md` y `AGENTS.md`.
- Verificación de apoyos (pares pieza-apoyo con distancia ≤ 0.2 mm) añadida al flujo del criterio §7.
- Origen: revisión del S1 del clasificador CPR-1. Había soportes macizos sin razón, un lector flotando, un motor sin transmisión y una celda de carga apoyada completa.

## v3.7 (2026-12-02)
- `geometry.check_bodies` (nuevo, `bridge/Check.cs`): comprobador nativo de SolidWorks (`IBody2.Check3`) por cuerpo, con número de caras, superficies sueltas y posición de cada fallo. Probado en vivo: detecta las piezas rotas del compresor v9 y da 0 fallos en las nuevas.
- `fidelity/audit_brep.py` (nuevo): auditoría topológica del STEP antes de importar.
- Compilado en `broker/test_bin_v37/`; `bin/` sin cambios.
- Regla nueva "Auditoría geométrica nativa" en `CLAUDE.md`, `AGENTS.md` y `PROTOCOLO_FOTO_A_CAD.md`.
- Documentado: `motion.run` usa rad/s (comprobado: 10 durante 6 s deja el eje a 60 rad de la pose inicial).

## v3.6 (2026-12-02)
- `motion.run`:
  - La lista de vigilancia ya no viene fija de otro proyecto ("E09-1", "E08-1"), que hacía fallar cualquier otro ensamble. Ahora es el componente más un parámetro opcional `watch`.
  - El motor toma la cara desde la selección (contexto de ensamble) y reintenta con tipo de movimiento, accionamiento y magnitud explícitos, registrando cada intento. Antes `motor_feature` siempre era False.
  - Se compiló en `broker/test_bin_v36/` sin detener los puentes en uso.
- Pendiente conocido: `SaveToAVI` devuelve False si la ventana de SolidWorks no está visible. Alternativa: exportar fotogramas con `document.export` en varias posiciones.
- Regla nueva en `CLAUDE.md`/`AGENTS.md`/`PROTOCOLO_FOTO_A_CAD.md`: "CAD realista = piezas redondeadas".

# Historial de versiones
- **v3.5 (2026-12-02)**: apariencia y luces (caso: compresor Bernabe, colores de SolidWorks apagados). Causa raiz: (a) OCC `Quantity_TOC_RGB` escribe en el STEP el valor sRGB de un color tomado como lineal (colores mas claros de lo pedido) y (b) SolidWorks muestra los colores de STEP a ~0.4 de su valor con las luces por defecto (ambiente 0.3). Nuevo `bridge/Appearance.cs`: `appearance.inspect` (luces y apariencias), `appearance.light {index, values}` (`ModelDoc2.LightSourcePropertyValues`; indice 15 de la luz Ambiental = brillo), `appearance.set` (coeficientes por cuerpo), `appearance.faces {component, xr:[x0,x1]mm | from/tol, to:[r,g,b 0..1]}` (override de color en contexto de ensamble por rango X o color, sin tocar el archivo de la pieza) y `appearance.toggle {names:{swUserPreferenceToggle_e:bool}}` (p. ej. `swDisplayShadowsInShadedMode`). `document.export` PNG acepta `perspective` (true/false -> `IModelView.AddPerspective/RemovePerspective`). Compilado a `cad/sandbox_conjunto/bridge_bin` (no se tocaron `bin/` ni `broker/test_bin`, en uso por otras sesiones). Nota: la perspectiva por defecto de SolidWorks se parece mucho a una foto de celular; la ortografica no.
- **v3.4 (2026-12-02)**: `document.export` PNG acepta `orientation` (matriz 3x3 fila a fila: ejes derecha/arriba/hacia el observador del modelo, x_vista = R*x_modelo) y la aplica con `IModelView.Orientation3` tras la vista nombrada y antes del zoom a todo: permite exportar el ensamble desde la pose de camara de una foto (caso: compresor Bernabe). Archivos: `Agentic-Solidworks/bridge/Cad.cs`, `mcp_server.py`. Compilado a `broker/test_bin` (no se reemplazo `bin/` porque la sesion bernabe-sonnet2 lo tiene en uso).
- **v3.3.2 (2026-11-25, PROBADO EN VIVO con SW 2025 SP2)**: el broker con sesiones con nombre pasa 7/7.
  - Funcionó: atarse por PID (`target_pid` correcto en cada instancia), piezas creadas y guardadas en dos instancias, paralelismo real (6.1 s contra 7.3 s en serie), un archivo reservado desde otra sesión termina en `lock_timeout` y se rechazan el proyecto ajeno y la sesión inexistente.
  - Correcciones: el puente exige rutas relativas al sandbox, así que el broker ahora resuelve las reservas contra el sandbox de cada sesión. Una instancia recién lanzada tarda en registrarse en la ROT después de mostrar su ventana: hay que reintentar diagnostics hasta 240 s.
  - Lanzar con `/r` funcionó y no hubo aviso de licencia (quedó RAM libre de 3.9 GB con 3 SLDWORKS).
- **v3.3.1 (2026-11-23, sin SolidWorks)**: prueba en vivo preparada. `broker/build_test_bridge.ps1` compila el puente v3.2 en `broker/test_bin/`, sin tocar `bin\`. `broker/tests/prueba_en_vivo.py` cubre los pasos P0–P6 (atar por PID, segunda instancia, paralelo, mismo archivo desde dos sesiones → lock_timeout, proyecto ajeno rechazado). Trae candados fijos: no cierra nada, solo escribe en el sandbox y aborta ante documentos del usuario. Pasa en `--simulado`. `test_candados.py` agrega 2 pruebas (20 en total en el broker).
- **v3.3 (2026-11-23, sin SolidWorks)**: fidelidad foto→CAD. Nuevo `Agentic-Solidworks/fidelity/` (`ficha.py`, `foto.py`, `comparar.py`, `sintetico.py`, `revisar.py`, `PROTOCOLO_FOTO_A_CAD.md`; 12 pruebas). Nuevo `parts_lib/gears.py` (involuta recta/helicoidal con alma, nervios, anillo, cubo, ventanas; polea GT2/MXL; 4 pruebas). Rango de validez del conteo automático medido (≥ 8 px/diente) y fallo documentado en la foto real anotada.
- **v3.2 (2026-11-22, SIN probar contra SolidWorks)**: sesiones con nombre = varias instancias de SolidWorks. Puente: `bridge/Instance.cs` (conexión por PID con el moniker de ROT `SolidWorks_PID_<pid>`), `Program.cs` acepta un tercer argumento `<pid>` (mutex y tubería por instancia; sin él funciona igual que antes), `Cad.cs` llama `AttachByPid`. Broker reescrito con un carril por sesión, nombre y proyecto obligatorios, reservas globales entre instancias y `recover`/`retire` por sesión. Nuevo `broker/instances.py` (lanzar con `/r` o atar por PID; se niega si corre elevado, si hay poca RAM o si se pasa del tope; cierra el aviso de journal por PID). `client.py`, `swq.py` y `mcp_proxy.py` exigen la sesión (`sw_session_list/use/open/retire`, `sw_recover`). 18 pruebas sin SolidWorks. El puente compila (csc a una carpeta temporal); no se reemplazó `bin\`.
- **v3.1 (2026-11-22, SIN probar contra SolidWorks)**: `PLAN_MEJORA.md` (investigación comunitaria, límites reales, prioridades). Nuevo `Agentic-Solidworks/broker/` (swbroker.py, client.py, swq.py, mcp_proxy.py): cola con prioridades y aging, identidad de agente, leases por documento, timeouts sin matar SolidWorks, recuperación solo del puente, auditoría JSONL, API HTTP loopback+token; 10 pruebas con backend simulado. Nuevo `Agentic-Solidworks/parts_lib/` (CadQuery): tornillo/tuerca/rondana ISO, brida ASME B16.5 WN, válvula de compuerta con volante, niple hexagonal, cartela; verificación automática, STEP, PNG; 8 pruebas. No se modificó el puente C# ni `mcp_server.py`.
- **v3 (2026-11-18)**, proyecto banda transportadora: assembly.add_mate / add_gear_mate / delete_mate / set_fixed / mates / list_faces / component_pose; motion.run (experimental); drawing.insert_model_dimensions / list_view_edges / add_dimension; límite de 3 documentos visibles; documents.close_discard.
- **v2 (2026-11-17)**, proyecto Dinámica: Phase0Bridge (servidor MCP + puente .NET por named pipe), piezas, ensambles, planos, exportación, Flow Simulation integrado.
- **v1 (2026-10)**, Agentic-CAD original: controlador de SOLIDWORKS, FlowWorker y puente de Altair Inspire (este último sin cambios desde entonces).
