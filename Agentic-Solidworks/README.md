# Puente SolidWorks (antes `phase0`)

Vive en `herramienta\puente_sw\` y lo comparten los dos proyectos. Rutas relativas a la raíz del repositorio. Ejecutar en la sesión interactiva de Windows que usa SOLIDWORKS. Se comprobó en Windows 10 x64 con SOLIDWORKS Premium 2025 SP2.0, .NET Framework 4.8.1 y Codex CLI 0.167.0-alpha.3.2.

**Carpeta de trabajo (sandbox).** `start.ps1 -Proyecto <ruta>` (por defecto `proyecto_1`) inicia el puente con `<proyecto>\cad\sandbox_puente\` como única carpeta donde se escribe; los prefijos `@cad/R1.3/...` se resuelven como `<proyecto>\cad\R1.3\...`. El sandbox histórico (`sandbox\phase0_cad_test`) está en `_archivo\sandbox\`. Las rutas de modelos de este documento son relativas a ese sandbox. Los informes de diagnóstico se escriben en `herramienta\puente_sw\logs\` e `informes\`.

La configuración de Codex (`%USERPROFILE%\.codex\config.toml`, `[mcp_servers.solidworks_phase0]`) apunta a `herramienta\puente_sw\mcp_server.py`; una sesión de Codex ya abierta antes de la reorganización debe reiniciarse.

~~~powershell
.\herramienta\puente_sw\setup.ps1 -InstallEmbeddedPython
.\herramienta\puente_sw\start.ps1 -LaunchSolidWorks
$py = Join-Path $env:LOCALAPPDATA 'Phase0SolidWorks\Python313\python.exe'
& $py .\herramienta\puente_sw\mcp_server.py ping
& $py .\herramienta\puente_sw\codex_acceptance.py
& $py .\herramienta\puente_sw\acceptance.py
~~~

Para verificar el STEP y renderizar el PDF, ejecutar `verify_exports.py <run_id>` con Poppler en PATH y un Python con pdfplumber. El runtime de Codex incluye ambos. El identificador aparece en la ruta de evidencia que imprime la prueba.

Si ya se dispone de Python 3.10 o posterior, usar .\herramienta\puente_sw\setup.ps1 -Python <ruta absoluta> y asignar esa ruta a $py. El cliente solo usa la biblioteca estándar. El binario x64 se compila con el csc del Framework y las Interop oficiales de api\redist. El argumento -InteropDirectory de build.ps1 permite seleccionar otra ruta de instalación. La instalación embebida se ejecuta sin elevación en LocalAppData. Codex registra una entrada de usuario con su CLI. Una sesión de Codex nueva o recargada puede descubrirla.

- .\herramienta\puente_sw\environment.ps1 vuelve a tomar el inventario local de solo lectura.
- .\herramienta\puente_sw\start.ps1 adjunta al único SOLIDWORKS de la sesión al llegar el primer trabajo. La opción -LaunchSolidWorks abre la aplicación si no hay un proceso existente. Esperar a que termine su arranque.
- & $py .\herramienta\puente_sw\mcp_server.py stop detiene el puente cuando su cola queda vacía. Guardar y cerrar mediante documents_close_owned los documentos propios que ya no se necesiten antes de detenerlo. El servicio mantiene propiedad de documentos durante su vida de proceso.
- Detener el puente antes de recompilar con build.ps1 o setup.ps1.
- codex mcp remove solidworks_phase0 retira la configuración de Codex.
- Si una operación tarda, consultar job_status y job_result con el mismo identificador. Para diagnósticos, la herramienta devuelve el identificador al enviar. Para escrituras, el operation_id ya es el job_id, incluso si se pierde la respuesta.

[Documentación oficial de OpenAI sobre MCP en Codex](https://developers.openai.com/codex/mcp) · [API ISldWorks 2025](https://help.solidworks.com/2025/English/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.ISldWorks.html)

## Contrato MCP y RPC

MCP JSON-RPC sobre stdio. tools/list publica los esquemas. Las operaciones de CAD se encolan y retornan el identificador inmediatamente después de persistir la solicitud. bridge_ping consulta el proceso del puente. diagnostics consulta PID de SOLIDWORKS, revisión, sesión, documentos y plantillas. Si diagnostics devuelve connected=false, tratar la conexión como fallida aunque el trabajo de diagnóstico haya producido un resultado.

| Herramienta MCP | Argumentos además de operation_id, si escribe |
|---|---|
| diagnostics, documents_list, flow_inspect | Ninguno |
| documents_open, documents_close_owned | path |
| part_create_parametric | path, width_m, height_m, depth_m |
| assembly_create_from_manifest | path, components con path, x_m, y_m, z_m por componente |
| drawing_create_from_spec | path, model_path opcional, notes y lines opcionales en coordenadas de hoja |
| drawing_inspect, geometry_mass_properties, geometry_component_tree, properties_read | path |
| document_rebuild, document_save | path |
| document_export | path y output_path. PDF para planos. STEP para piezas y ensambles |
| properties_write | path, name, value. Guardar explícitamente para persistir el cambio |
| flow_qualify | resume_job_id opcional para retomar un ensayo detenido antes de Solve2. Ejecuta el caso independiente del complemento |
| flow_read_result | solve_job_id. Lee el resultado final del solver existente sin recalcular |
| job_status, job_result | job_id |

Las rutas de modelos son relativas a la carpeta de trabajo del puente (`<proyecto>/cad/sandbox_puente`). Crear antes la carpeta de cada corrida. Las operaciones de creación guardan el documento nativo y rechazan destinos existentes. La API CAD usa metros, kg, m² y m³. Las entradas de drawing_create_from_spec son objetos con text, x_m, y_m para notas y x1_m, y1_m, x2_m, y2_m para líneas.

Python habla con un servicio C# independiente por la canalización local \\.\pipe\phase0-solidworks-<id de sesión de Windows>. Windows autentica por SID y la ACL deniega el acceso de red. No se abre un puerto TCP ni se necesita un secreto en archivos o variables. El protocolo es una solicitud y una respuesta JSON UTF-8 por conexión, delimitadas por salto de línea. Las respuestas incluyen ok y data, o ok=false y error.

- ping y stop operan sobre el servicio. stop requiere una cola vacía.
- submit recibe operation, arguments y operation_id para escrituras. Los nombres del RPC usan puntos, como part.create_parametric.
- status recibe job_id y devuelve estado y tiempos. result añade la respuesta CAD si existe.
- La cola ejecuta CAD en un solo hilo STA. La canalización puede responder a status mientras CAD sigue ocupado. La cola admite hasta 64 trabajos pendientes. Se guardan los registros en _jobs y los checkpoints en _checkpoints dentro del sandbox.
- Los estados son queued, running, succeeded, failed e interrupted. Los resultados se conservan tras reiniciar el puente. El mismo ID y contenido devuelven el trabajo original. El mismo ID con otro contenido es un conflicto.
- Si el servicio se interrumpe mientras hay trabajos pendientes, al reiniciar se marcan interrupted. Examinar before.json, respaldos, documentos abiertos y archivos generados. Confirmar el estado material antes de emitir una operación nueva. Un error COM puede llegar después de un efecto parcial.
- Los diálogos detectados se informan en el trabajo. Ante un diálogo durante una llamada, consultar el mismo job_id. El servicio carece de cancelación de llamadas COM en curso.
- Los respaldos de mutaciones sobre archivos guardados se crean antes de cambiar el modelo. Un documento previo a este puente puede consultarse. Su cierre, guardado o modificación requieren que el puente lo haya abierto o creado durante su vida de proceso.

Ejemplo de diagnóstico directo sin Codex.

~~~powershell
& $py .\herramienta\puente_sw\mcp_server.py submit '{"operation":"diagnostics","arguments":{}}'
& $py .\herramienta\puente_sw\mcp_server.py result '{"job_id":"<id devuelto>"}'
~~~

La ruta antigua de Q3DS en el puerto 5000 se conserva como dato histórico. Las capacidades funcionales se prueban contra la API oficial de SOLIDWORKS y el puente reconstruido. Los clientes HTTP del Q3DS requieren adaptación al contrato de esta implementación.

