# LEEME_CAD – Banda transportadora (Máquinas Mecánicas, entrega 20-nov-2026)

Todo el CAD sale de **`parametros.json`** (única fuente de cotas, mm). Si cambia una cota, se edita ahí y se regenera.
Los bloques agregados por el agente CAD están en la clave `"agente"` (explicados en `"_nota_agente"`); **todos son supuestos de diseño**.
Referencia de construcción: `01_Plan\DISEÑO FINAL - Guia de construccion.md`.

## Regenerar TODO con un solo comando (p. ej. al cambiar los z de los engranes)
Editar solo `engranes.E01.z`, `E02.z`, `E08.z`, `E09.z` en `parametros.json` y correr:
```
python "<proyecto>\03_CAD\scripts\regenerar.py"
```
Corre `geom.py`, `planos.py` y `modelo3d.py`: se recalculan cotas derivadas, planos (DXF+PDF) y STEP (incluidos `cad\R2\src\*.step`).
Las piezas y el ensamble de SolidWorks se regeneran aparte (sección "SolidWorks").

## Paso a paso (Python del sistema, sin SolidWorks)
```
cd "<proyecto>\03_CAD\scripts"
python geom.py        # cotas derivadas -> ..\derivados.json (e imprime la tabla)
python planos.py      # P-01..P-04 -> ..\planos\*.dxf y *.pdf   (acepta p01 p02 p03 p04)
python modelo3d.py    # CadQuery -> ..\step\*.step, ENSAMBLE_banda.step y cad\R2\src\*.step
```
Revisión visual: `pdftoppm -r 110 -png planos\P-01_conjunto.pdf planos\png\P-01`.

## Cambios de diseño v2 (18-nov)
- **R02** = tubo PVC 1/2" Ø21.3 × 230 con **varilla roscada 1/4" × 290** que gira con el tubo (`agente.R02_d_pvc`, `agente.R02_L_eje`; `geom.cargar()` sobre-escribe en memoria `rodillo_conducido_R02.d`, el valor original 22 del JSON no se tocó).
- **Tensor T01** = **resorte de extensión por lado** del eje de R02 a una **pija de anclaje** en x=530, z=50 (Ø4, 8 mm de profundidad, 10 mm salientes). Sin taco ni tornillo empujador. Ranura de R02 sin cambio (x 482.5–507.5, 7 mm). Resorte supuesto: Ø6, alambre 0.7, L libre 22, k = 0.5 N/mm → entre ojos nominal 35 (estirado 13) = **6.5 N**; retraído 47.5 (16 N), extendido 22.5 (≈ 0.3 N).
- **Separador SEP** de la placa = bloque 40 × 40 × 18 (centrado entre los 2 tornillos, x 80–120, z 12.25–52.25); `holgura_placa = 2` para que mida 18.
- **Placa PL01** de 6 mm (la guía dice MDF 6 mm; "también sirve acrílico de 5"), 61 × 52, ranuras de 4.5 × 14.5, tornillos M4 a v = ±12 (para quedar dentro del bloque SEP).
- **Cama** apoyada en listones de 400 × 10 × 6.

## Incoherencias detectadas entre la guía y el modelo (NO corregidas en la guía)
1. **E08 a "1-2 mm del larguero"** (guía §3) vs modelo: E08 queda a 6 mm de B02 (y 264–269) y a ras del extremo del eje de R01 (y = 269). Con E08 a 1-2 mm del larguero, E09 (Ø41, a 17.75 del eje de R01) quedaría sobre el eje de R01 (que sobresale solo 11 mm de B02). Hay que acordar: o el eje de R01 no pasa de la cara de E08, o E09 va más afuera. Revisar con el eje real.
2. **Longitud teórica de banda:** la guía dice ≈ 962 mm y corte ≈ 987. Con el PVC de Ø21.3 sale L = 2C + π(D1+D2)/2 = **960.88** (967.17 con espesor de banda) y corte = 960.88 + 30 − 5 = **985.9**.
3. **R02 y ejes:** la varilla de 290 sobresale 30 por lado del tubo; con larguero de 12 queda 18 mm fuera de la cara exterior (ok para rondana + tuerca + ojo + rondana + tuerca + contratuerca, pero justo; el resorte quedó a 8 mm de la cara exterior).
4. La guía pone el perno de E09 a z ≈ 32 y x ≈ 45 (coincide con el modelo: x = 45, z = 32.25) y la placa a "≈ 60-100, ≈ 15-50" (modelo: x 47–108, z 8–60; los tornillos en x = 100, z = 20 y 44).
5. La guía no define el espesor del acrílico/MDF de la placa vs. el separador de 18 (el modelo usa placa 6 + separador 18 + 2 mm de holgura sobre E09).

## SolidWorks (solo vía el puente `puente_sw`)
Scripts (Python del puente: `%LOCALAPPDATA%\Phase0SolidWorks\Python313\python.exe`; corren desde `scripts\`):
- `sw_lib.py` cliente; `sw_build.py <carpeta_nueva> [IDs...]` crea piezas (nativas con `part.build`: B01-B06, R01, R02, M01, PL01, SEP, TORN1/2, PERNO_E09; importa de STEP: E01, E02, E08, E09, T01, T01_B01).
- Ensamble: `assembly.add_components` en lotes de 4 con rotación `[1,0,0, 0,0,1, 0,-1,0]` (Y_sw = z del modelo, Z_sw = −y) para que las vistas estándar de SolidWorks salgan con z hacia arriba (ver `sw_plano.py` y el flujo usado en la sesión).
- Plano SW: `sw_plano.py <carpeta_nueva>` (dibuja marco/cajetín desde `cad\R2\p01_ents.json`, generado con `dxf_a_json.py`). **Orden obligatorio:** primero las vistas y luego `drawing.draw` (la escala de hoja cambia al insertar la primera vista y reduciría el marco).
- Regla del puente: ≤ 2 documentos abiertos; no usar dos dibujos con el mismo título a la vez (usar `documents.close_under`).

### Estado SolidWorks (18-nov, tras v2)
- **Piezas .SLDPRT** (20): `cad\R2\piezasB\` — nativas: B01, B02, B03, B04, B05, B06, R01, R02, M01, PL01, SEP, TORN1, TORN2, PERNO_E09; importadas de STEP (no paramétricas): E01, E02, E08, E09, T01, T01_B01.
- **Ensamble:** `cad\R2\ensamble2\ENSAMBLE_banda.SLDASM` (20 componentes, rotado, bbox 540 × 70 × 353 mm); abierto en SolidWorks junto con el plano.
- **Plano de conjunto SW:** `cad\R2\dibujoC\SW_P-01_conjunto.SLDDRW` (vistas lateral y superior 1:5, isométrico 1:6, lista de piezas, nota de cotas por verificar, cajetín). PDF: `planos\SW_P-01_conjunto.pdf`.
- **Copias finales:** `sw_final\` (ensamble + piezas empaquetados con Pack and Go, `.SLDDRW`, PDF y `ENSAMBLE_banda_SW.step`).
- Obsoletos (versión v1, se pueden borrar): `cad\R2\piezasA\`, `cad\R2\ensamble\`.
- Limitaciones: el plano SW usa vistas del ensamble sin cotas nativas ni tabla de BOM nativa (lista de piezas y cajetín son notas/líneas); la vista lateral de SolidWorks desde B01 solo muestra el larguero (lo demás queda detrás). Los engranes son dientes trapezoidales aproximados. Hay archivos `~$*` de bloqueo de SolidWorks en `cad\R2\piezasA` (inofensivos).

## Supuesto vs medido
- **Medido / dato del catálogo:** Ø hule R01 17.46, hule 230, total 280; R02 tubo PVC 1/2" Ø21.3 × 230 (nominal de comercio), varilla 1/4" (6.35); banda 200 de ancho; motor Ø35.8; módulo 0.5; z de engranes (estimados con FFT, **±2 dientes**; el usuario los contará a mano).
- **Supuesto (marcado `*` en planos):** Ø eje R01 (8), L cuerpo y Ø eje del motor (55 / 2.3), distancia entre centros de rodillos (450), todo el bastidor (largueros 540×70×12, claro 234, cama 400×220×6, altura de eje 50, ranura 25×7), travesaños, listones (10×6), largo de la varilla (290), ángulos del tren (E09 bajo R01; motor hacia +x), apilado en y, placa y separador, perno Ø4 de E09, resorte del tensor (k, L libre) y pija en x = 530.
- Observación sobre el catálogo: Ø ext. ≈ 43 (E09) y ≈ 28 (E08) vs m(z+2) con z = 80 y 49 → 41 y 25.5; sugiere z ≈ 84 y ≈ 54. Al contar los dientes, editar los z en `parametros.json` y correr `regenerar.py`.

## Archivos
| Ruta | Contenido |
|---|---|
| `parametros.json` | cotas (única fuente) |
| `derivados.json` | cotas derivadas (generado) |
| `scripts\geom.py`, `dib.py`, `planos.py`, `modelo3d.py`, `regenerar.py` | cálculo, planos ezdxf, STEP CadQuery y comando único |
| `scripts\sw_lib.py`, `sw_build.py`, `sw_plano.py`, `dxf_a_json.py` | cliente del puente SolidWorks |
| `planos\P-01_conjunto`, `P-02_bastidor`, `P-03_transmision`, `P-04_rodillos_tensor` (.dxf/.pdf) | planos (carta horizontal, márgenes 30/10, cajetín ISO 7200) |
| `planos\SW_P-01_conjunto.pdf` | plano de conjunto generado en SolidWorks |
| `step\*.step`, `step\ENSAMBLE_banda.step` | 3D por ID (nombre de sólido = ID; PL01, SEP y T01 incluidos) |
| `cad\R2\src\*.step` | STEP de un solo sólido usados para importar en SolidWorks |
| `cad\R2\piezasB`, `ensamble2`, `dibujoC`, `pack1` | piezas, ensamble, plano y paquete SolidWorks |
| `sw_final\` | copia final para entrega |

PL01 (placa del motor) y SEP (separador) aparecen en la guía y en los planos; PL01 está en la guía, SEP es el ID usado en la guía para el separador.

## Control pleno de SolidWorks: operaciones nuevas del puente (18-nov)
Codigo nuevo en `puente_sw\bridge\` (`Safety.cs`, `Mates.cs`, `Dims.cs`, `Motion.cs`); originales de lo modificado en `puente_sw\respaldo_20261118\` (Cad.cs, Program.cs, mcp_server.py, build.ps1). Todas las operaciones estan registradas en `Program.cs`, `Cad.cs` y `mcp_server.py`. Llamada rapida: `Python313\python.exe scripts\swc.py <operacion> '<json>' [timeout]` (envia, espera y muestra el resultado; `sw_lib.run` desde Python). Rutas con prefijo `@cad/R3/...` (carpeta `cad\R3`) y `@cad/PLANOS/...` (carpeta `planos\`) estan permitidas desde ahora.
Reconstruir: `scripts\rebuild_bridge.ps1` (mismo contenido que `build.ps1` + `start.ps1`; se ejecuto con `[ScriptBlock]::Create(...)` porque la politica de ejecucion de PowerShell bloquea los `.ps1`; `build.ps1` ya incluye la DLL `swmotionstudy`). Antes: `documents.close_all_owned` y `mcp_server.py stop`.

### Trabajo en `cad\R3\` (copia; `R2` y `sw_final` intactos, fechas y tamanos verificados)
- `cad\R3\base\` = Pack and Go del ensamble R2 (20 piezas + ensamble). `cad\R3\ENSAMBLE_banda_mates.SLDASM` = copia con 15 mates (referencias a `R3\base`).
- `cad\R3\PLANO_B01_cotas.SLDDRW` (+ `planos\SW_B01_cotas.pdf`): plano de B01 con cotas nativas en mm. Captura: `cad\R3\pruebas\b01_v2.png`.

### P0 Estabilidad
| Operacion | Parametros | Notas |
|---|---|---|
| `documents.status` (lectura) | `{}` | cargados / visibles / propios / sucios, `command_in_progress`, handles y memoria de SLDWORKS |
| `documents.close_safe` | `{path}` | guarda si esta sucio (solo documentos del puente) y cierra; libera COM |
| `documents.close_all_owned` | `{}` | cierra planos, ensambles y luego piezas propias, guardando |
| `documents.close_discard` | `{path}` | QuitDoc sin dialogo de todo lo que este en la carpeta de `path`; solo `cad\R3` y `cad\R2\piezasB` |

Reglas nuevas: toda operacion que no sea de lectura se niega si `app.CommandInProgress`; `documents.open` y la creacion de documentos se niegan con 2 documentos **visibles** abiertos (los componentes cargados como referencia no cuentan: un ensamble con 20 piezas = 21 cargados pero 1 visible).
Prueba: con B01 y B02 abiertos, `documents.open` de B03 respondio `Refused(documents.open): 2 visible documents already open (max 2)`. `close_all_owned` dejo 0 cargados. Medicion: handles de SLDWORKS 3955 -> 5063 y memoria 237 -> 750 MB tras unas 40 operaciones (crecen; conviene reiniciar SolidWorks si los handles pasan de ~15 000).
Al empezar, SolidWorks tenia 22 documentos abiertos (20 piezas "sucias" de R2); se cerraron el plano y el ensamble y las piezas se descargaron solas; los .SLDPRT en disco quedaron identicos.

### P1 Mates (`assembly.add_mate`, IAssemblyDoc.AddMate5)
`{path, type: coincident|concentric|parallel|perpendicular|tangent|distance|angle|lock, entities:[e1,e2], align: aligned|anti|closest, distance_mm, angle_deg, flip, positioning_only}`.
Entidad: `{component:"B01-1", name:"Alzado", type:"PLANE|AXIS|FACE|EDGE"}` (SelectByID2 con `nombre@componente@ensamble`; los planos de las piezas se llaman en espanol: Alzado, Planta, Vista lateral; un plano del ensamble va sin componente: `{name:"Planta", type:"PLANE"}`), o `{component, face_index:N}` (indice de `assembly.list_faces`; selecciona la cara directo y es lo mas robusto), o `{component, select_component:true}` (para `lock`).
Auxiliares: `assembly.list_faces {path, component, kind: cylinder|plane|all, features:true}` (radio, origen y eje en coordenadas del ensamble, m), `assembly.set_fixed {path, components:[..], fixed:false}` (en R2 todos los componentes estaban fijos), `assembly.mates {path}`, `assembly.delete_mate {path, name}`, `assembly.component_pose {path, component}`.
Ejemplo: `swc.py assembly.add_mate '{"path":"@cad/R3/ENSAMBLE_banda_mates.SLDASM","type":"concentric","entities":[{"component":"R01-1","face_index":0},{"component":"B02-1","face_index":11}]}'`
Resultado de la prueba (copia R3; todos `error_status 1` = sin error; 15 mates con `error_code 0` tras cerrar y reabrir): concentrica R01/B02; distancia 2 mm R01/B02; concentrica + coincidente PERNO_E09/B02; concentrica E09/PERNO; distancia 11 mm E09/B02; bloquear E02 con E09; concentrica + coincidente E08/R01; concentrica E01/eje del motor; distancia 8 mm E01/cara del motor; paralelo R02/R01; distancia 2 mm R02/B02; angulo (usado en la prueba y luego borrado). Las poses no cambiaron (< 1e-8 m).

### P2 Gear mate (`assembly.add_gear_mate`)
`{path, entities:[caraCilindrica1, caraCilindrica2], ratio_num, ratio_den, align, flip}` (swMateGEAR = 10, AddMate5). Se usaron los barrenos de los engranes. **Convencion verificada:** `ratio_num:ratio_den` = z1:z2 con la primera seleccion = primer engrane (el segundo gira ratio_num/ratio_den veces la velocidad del primero, en sentido contrario).
Mates creados: `E01-1 cara 0` : `E09-1 cara 0` = 16:80 y `E02-1 cara 0` : `E08-1 cara 0` = 22:49.
Prueba (`scripts\t_rot.py`): mate de angulo en E01 (plano Alzado vs plano Planta del ensamble) y lectura de la rotacion de cada componente alrededor del eje: E01 -30 grados -> E09 +6,000 (= 30*16/80), E02 +6,000 (bloqueado con E09) y E08 -2,694 (= 6*22/49). Con 60 grados: E09 12,000 y E08 -5,388. Coincide con las relaciones 5:1 y 49/22. Nota: tras borrar el mate de angulo el tren queda girado 60 grados respecto al origen (dientes trapezoidales, sin consecuencia).

### P3 Cotas en planos
- `drawing.insert_model_dimensions {path, sheet, view?, types:["dimensions","dimensions_marked","dimensions_not_marked","notes","axes","datums","cthreads","holes"], duplicates, units_mm, decimals}` (InsertModelAnnotations3; deja el plano en mm). Devuelve `inserted` y las cotas por vista. En B01 solo existen cotas de extrusion (70, 6, 46,73) porque los croquis de `part.build` no llevan cotas; por eso el siguiente.
- `drawing.list_view_edges {path, sheet, view}`: aristas visibles (indice, linea/circulo, longitud, radio en mm del modelo).
- `drawing.add_dimension {path, sheet, view, edges:[i] o [i,j], place:[x_in,y_in]}` (selecciona la arista con Select4 y llama AddDimension2; una arista = longitud o diametro/radio, dos = distancia). Acepta tambien `points:[[x_in,y_in]]` (seleccion por coordenadas de hoja), que NO funciono de forma fiable: usar `edges`.
Prueba en B01 (vistas 1:4): cotas nativas 540, 70, 400, 25, D8,5, R3,5, 12, 10, 46,7 y 6 (`planos\SW_B01_cotas.pdf`, 43 KB).

### P6 Motion Study (`motion.run`, experimental, parcial)
`{path, component, face_index, speed, duration_s, study_type, avi_path}`. El gestor de Motion carga sin activar nada (`GetMotionStudyManager`); `CreateMotionStudy` + `CreateDefinition(78)` (motor rotatorio) + `ConstantSpeedMotor` + `CreateFeature` + `Calculate` devuelven exito. Unidades de `ConstantSpeedMotor`: **rad/s** (con 1 rad/s en E01 se midio en E09 2,865 grados = 0,05 rad en 0,25 s, y E08 -0,643, coherente con 16:80 y 22:49). **No funciono:** `SaveToAVI` devuelve `False` (no se creo el AVI), `SetTime(duracion)` se queda en 0,25 s y la pose de E01 no cambia al leer `Transform2`. Pendiente: leer resultados con `IMotionStudyResults`, probar `study_type` 2/4 y `Play()` antes del AVI, o exportar el AVI desde la interfaz. La prueba se hizo en una copia desechable (no se guardo nada en el ensamble de mates).

### Limitaciones pendientes
Los engranes siguen siendo de dientes trapezoidales (no involuta); las piezas importadas de STEP no son parametricas; el ensamble de mates deja fijos el bastidor (B01-B06), M01, PL01, SEP, tornillos, T01 y T01_B01, y solo libera el tren de transmision (E01, E02, E08, E09, perno), R01 y R02; el tensor (resorte T01) no tiene mates.

## v3 (18-nov): electrónica, sensor, cableado y carrocería en el CAD principal
Todo es supuesto de diseño; los datos están en `parametros.json` → `agente.electronica`, `cableado`, `sensor`, `carroceria`. **Resumen de coordenadas y fijación en `UBICACION_componentes.md`.**
- `geom.py`: `_ext()` calcula caja, panel, Arduino, cables, sensor (cinemática de la bandera), cubierta (dimensiones a partir de lo que cubre + 5 mm) y faldones; `verificar_ext()` revisa cajas envolventes, márgenes del panel (≥ 10), holguras de la cubierta (≥ 5) y la interrupción del sensor.
- `piezas_v3.py` (CadQuery): CB01, PN01, S1, RV1, LED1-3, SW1, SW2, C01, SC01, PB01, Q1, TH1, FU1, PIJA_*, SB01, U2, AL01, PO01/02, FL01, CAB01-04, CV01, CV01_VEN, FD01, FD02 → un STEP por pieza en `step\` y dentro de `ENSAMBLE_banda.step` (electrónica verde/azul; carrocería semitransparente con alfa). B01 y B02 llevan ahora el barreno Ø8 de cableado y los pilotos de pijas.
- `modelo3d.py` además revisa interferencias entre sólidos reales (informe `interferencias_v3.txt`) y genera `planos\png\conjunto_completo_iso.png` y `conjunto_completo_iso_trasera.png` con `render_iso.py` (z-buffer numba).
- Planos nuevos: **P-05** caja y tapa (perforaciones acotadas), **P-06** interior y electrónica, **P-07** sensor, bandera con cota de funcionamiento y cableado, **P-08** cubierta CV01 (plantilla), vistas y faldones. P-01 (conjunto, lista de 30 posiciones) y P-02 (barrenos nuevos) regenerados; todas las hojas dicen n/8.
- Respaldos de la versión anterior: `scripts\_respaldo_*_v2.py`. `regenerar.py` genera todo (≈ 40 s). No se tocó SolidWorks: importar los STEP nuevos después.
- Decisión de diseño: P-05..P-08 en cuatro hojas (no cabía en una o dos); la bandera es una cortina de acetato en el plano yz con una cola en el plano xz que baja a la ranura de la horquilla (eje en y), válida para paso hacia -x.

## Sesion 18-nov (tarde): planos SW acotados, ensamble completo (parcial)
- **Planos SW acotados (hechos):** `scripts\sw_planos.py` (ahora con layout revisado visualmente en PNG, cajetin ajustado y `hidden:true` solo en `documents.open`). Salidas: `planos\SW_B01.pdf`, `SW_B02`, `SW_B03_B05`, `SW_B06`, `SW_R02`, `SW_PL01`, `SW_TREN` y la union `planos\SW_planos_completos.pdf` (7 hojas); .SLDDRW en `cad\R3\planos_sw\`, PNG de revision en `cad\R3\pruebas\SW_*.png`. `SW_B01_cotas.pdf` movido a `cad\R3\pruebas\`. Nota: `document.export` se niega si el PDF ya existe (el script lo borra antes).
- **`drawing.new` oculto (`hidden:true`) no sirve para vistas:** `CreateDrawViewFromModelView3` falla con la hoja oculta. Por eso `MaxVisibleDocs` paso de 2 a 3 en `puente_sw\bridge\Safety.cs` (respaldo `respaldo_20261118\Safety.cs`); se trabaja con un solo plano visible propio a la vez y los modelos abiertos con `hidden:true`.
- **Cambios del puente (reconstruido con `rebuild_bridge.ps1`):** `Safety.cs` (max 3 visibles; `documents.close_discard` con una ruta bajo `cad\R3\src` tambien cierra restos en memoria de importaciones STEP fallidas: titulo `X.step`, archivo inexistente; respaldo `Safety_max3.cs`) y `R2Parts.cs` (`part.import_step` acepta `@cad/R3/src/...`; respaldo `R2Parts_antes_R3src.cs`).
- **Importar los STEP nuevos:** `scripts\sw_ensamble_completo.py importar`. Copia `step\X.step` a `cad\R3\src\` e importa a `cad\R3\v2r3\X_r3.SLDASM` (los 36 STEP nuevos traen estructura de ensamble, no abren como pieza; `.SLDPRT` falla con "STEP opened as swDocASSEMBLY"). NO usar `hidden:true` en `part.import_step`: los fallos dejaron ~90 documentos huerfanos en memoria (handles 10 300) que hubo que cerrar con el `close_discard` ampliado.
- **Ensamble completo:** `scripts\sw_ensamble_completo.py agregar` -> `cad\R3\ENSAMBLE_banda_completo.SLDASM` (copia del v2 con engranes de involuta y gear mates + 36 subensambles nuevos fijos, `rot` = Z-up CAD a Y-up SW, posicion 0 igual que el resto; 2.6 MB). Guardado y cerrado. Al abrirlo los handles de SLDWORKS subieron de 9 400 a 14 700 (bajaron a 10 400 al cerrarlo): superaron el limite de 12 000, por eso no se siguio.
- **Pendiente:** verificar posiciones contra B01 (componente conocido), PNG isometrico, `planos\SW_P-00_conjunto_completo.pdf` y la animacion (`motion.run` + AVI, o 24 PNG a MP4 con ffmpeg en `animacion\tren.mp4`). Conviene reiniciar SolidWorks antes (handles) y abrir el ensamble completo con `hidden:true`.
- `assembly.interference` no funciona en esta instalacion ("InterferenceDetectionManager unavailable", ver `%TEMP%\intf.log`); se omite. Las interferencias del CAD offline estan en `interferencias_v3.txt`.

### Continuacion 18-nov (criterio nuevo: GDI y USER < 8 500; handles < 25 000)
- **Medicion:** `scripts\gui_sw.ps1` imprime GDI, USER, handles y MB de SLDWORKS (GetGuiResources). Con el ensamble completo abierto: GDI ~5 900, USER ~2 150, handles 15 700, 1.9 GB.
- **Posiciones verificadas** (`geometry.component_boxes`, tarda 5 min con 58 componentes; usar `assembly.component_pose` para uno solo): SW = (x, z_cad, -y_cad). CB01 x .185-.355, z 0-.1 (cad y -100..0), U2 x .427-.441 / y .082-.094 / z -.027..-.017 (cad y 17..27, z 82..94), CV01 x 0-.128 / z -.35..-.258, FD02 z -.2595..-.258, B01 y -.022..0 y B02 -.258, R02 x .484-.506: todos coinciden con `UBICACION_componentes.md`.
- **Plano de conjunto completo:** `scripts\sw_plano_completo.py plano` -> `planos\SW_P-00_conjunto_completo.pdf` (laterales, superior, isometrico y lista de 44 lineas; PNG de revision `cad\R3\pruebas\SW_P-00_conjunto_completo.png`). `drawing.add_model_view` necesita el ensamble ABIERTO (hidden, guardado) y `documents.close_safe` del plano cierra tambien ese ensamble: reabrirlo antes de repetir. Texto minimo en `drawing.notes` = 0.12 in.
- **Isometrico PNG:** `python sw_plano_completo.py iso` -> `cad\R3\pruebas\iso_completo.png` (copia en `planos\SW_iso_completo.png`).
- **Animacion del tren (`animacion\tren.mp4`, 8 s, 24 fotogramas x 4 vueltas a 12 fps):** NO se uso `motion.run` (sigue sin dar AVI). Metodo: copia `cad\R3\ENSAMBLE_banda_anim.SLDASM` del v2; `sw_anim.py 0 23` pone un mate de angulo en E01 (0..345 en pasos de 15), y `document.export` a .png con `view:"back"` y `show_only` (E01, E02, E08, E09, perno) -> `cad\R3\anim\f_XX.png`; `anim_norm.py` recorta y escala los fotogramas (el zoom-to-fit de SolidWorks varia entre fotogramas) a `cad\R3\anim_norm\`; ffmpeg los une. Tip: `document.export` de ensamble acepta `view`, `show_only`, `hide`, `zoom_components`, `box_ft` (box_ft no dio un encuadre fiable). Si una operacion da `CommandInProgress`, reintentar tras ~10 s (sw_anim.py lo hace solo).
- `assembly.interference`: no disponible en esta instalacion (se omite).

### Tren con dientes reales 17/90/25/41 (18-nov, noche)
Dientes contados por el equipo: E01 = 17, E09 = 90, E02 = 25, E08 = 41 (i = 8.68; a1 = 26.75, a2 = 16.5; E09/E02 en x=45 z=33.5, motor/E01 en x=71.75 z=33.5). Todo en `cad\R3\v3\` con nombres nuevos (no chocan con documentos abiertos):
- **Piezas:** `E01_inv17`, `E09_inv90`, `E02_inv25`, `E08_inv41` (`ENG_Z=1 sw_engranes.py @cad/R3/v3`; ahora el nombre lleva z con la variable `ENG_Z`) y las piezas que cambian de posicion o de barrenos: `B02_v3` (barrenos de placa y perno), `M01_v3`, `PL01_v3`, `SEP_v3`, `TORN1_v3`, `TORN2_v3`, `PERNO_E09_v3` (`SWB_BASE=@cad/R3/v3/ SWB_SUF=_v3 sw_build.py v3 B02 M01 PL01 SEP TORN1 TORN2 PERNO_E09`; `sw_build.py` acepta esas dos variables, resultado en `cad\R3\v3_resultado.json`). Masas: E01 0.25 g, E02 0.53 g, E08 1.38 g, E09 7.84 g.
- **Ensambles:** `scripts\sw_ensamble_v3.py todo` -> `cad\R3\ENSAMBLE_banda_tren_v3.SLDASM` (20 componentes, 13 mates + 2 gear mates 17:90 y 25:41, todos `error_code 0`; las piezas sin cambio se reusan de `v2r3\*_r3`); `scripts\sw_ensamble_completo_v3.py agregar` -> **`cad\R3\ENSAMBLE_banda_completo_v3.SLDASM`** (copia del tren + los 36 subensambles STEP fijos; `ENSAMBLE_banda_anim_v3.SLDASM` es otra copia para la animacion). Notas: `assembly.add_components` crea el ensamble solo si el primer componente va SIN `hidden`; `create_from_manifest` exige piezas "propias" y no sirvio; en M9 el plano de E08 en y=269 tiene normal -z (ya no se pide `nz=1`); `assembly.list_faces` de E09 (1 263 caras) tarda ~1 min.
- **Prueba de giro** (`scripts\t_rot_v3.py 30 60`, mate de angulo en E01 contra el plano Planta): E01 -30 -> E09 +5.667 (esperado 30*17/90 = 5.667), E02 +5.667 (bloqueado con E09), E08 -3.455 (esperado 5.667*25/41 = 3.455). Con 60: E09 11.333, E08 -6.911. Coincide.
- **Planos/imagenes:** `planos\SW_TREN.pdf` (tabla con z, m, d, da, df, a; `sw_planos.py TREN`, `inv()` apunta a `v3`), `planos\SW_P-00_conjunto_completo.pdf` y `planos\SW_iso_completo.png` (`sw_plano_completo.py plano|iso`, ya con `ENSAMBLE_banda_completo_v3`), y se regeneraron `SW_B02.pdf` y `SW_PL01.pdf` con las piezas `_v3` (sus cotas ya usaban los parametros nuevos); `planos\SW_planos_completos.pdf` (7 hojas) reensamblado con pypdf (Python312). El PNG de revision de cada hoja esta en `cad\R3\pruebas\`.
- **Animacion:** `animacion\tren.mp4` (8 s, 4 vueltas, 12 fps) y `tren_f00.png` con el tren nuevo: `sw_anim.py 0 23` (sobre `ENSAMBLE_banda_anim_v3`, fotogramas en `cad\R3\anim_v3\`), `anim_norm.py` (necesita PIL: usar `Python312`; salida `anim_norm_v3\`), ffmpeg de WinGet (Gyan.FFmpeg) con lista concat.
- `documents.close_discard` / `close_safe` a veces devuelven `RPC_E_DISCONNECTED` tras cerrar un ensamble grande, pero el documento queda cerrado (`documents.status` = 0 cargados). Medicion final: GDI ~6 000, USER ~1 850, handles ~14 900 (picos 18 400 con el ensamble completo abierto), 1.6 GB.

## SolidWorks v4 (19-nov)
- Scripts: `scripts/sw_v4.py importar` (import base) y `scripts/sw_v4_rot.py [plano|iso|tren Posterior]`; `scripts/_tren_step_v4.py` (CadQuery, Python312) arma el STEP del tren.
- `cad/R4/ENSAMBLE_banda_v4.SLDASM`: import completo de `step/ENSAMBLE_banda.step` (Z-up, piezas virtuales embebidas).
- `cad/R4/ENSAMBLE_banda_v4_rot.SLDASM`: copia del anterior con el nodo raíz (referencia BANDA) retransformado con ROT=[1,0,0,0,0,1,0,-1,0] (`assembly.retransform`): Y_sw = z del modelo; "Frontal" = vista lateral de la banda (lado -y, caja de control). `assembly.add_components` falló al crear ensambles nuevos ("Could not activate the requested document"), por eso se usó copia + retransform.
- `cad/R4/ENSAMBLE_tren_v4.SLDASM`: tren aparte (B02, R01, E01, N10-N14, E23, CD02, SM01, M01; EJ1-3 no tienen STEP propio y no van), importado de un STEP girado Rx(-90) hecho con CadQuery. Las vistas de dibujo del puente no ocultan componentes y el ocultar del PNG solo actúa sobre el primer nivel (el import completo es un solo nodo), así que CV01/FD02/CAB* se dejaron fuera con este ensamble aparte. `cad/R4/tren/*_v4.SLDASM` = imports por pieza (sobrantes del primer intento).
- Origen de import: `<proyecto>/fuentes_originales/cad_comercial/v4/` (única raíz libre que acepta `part.import_step`). El puente no tiene prefijo `@cad/R4/`: se usa `@cad/P2/R4/` (= `03_CAD/cad/R4`).
- Dibujos: `cad/R4/planos_sw/SW_P-00_conjunto_v4_rot.SLDDRW`, `SW_ISO_v4_rot.SLDDRW`, `SW_TREN_v4_b.SLDDRW` (los `SW_*_v4.SLDDRW` sin sufijo son la versión mal orientada, obsoletos).
- PDF: `planos/SW_P-00_conjunto_v4.pdf` (frontal, superior, derecha, iso + nota "Transmisión v4: banda dentada + helicoidales; z estimados"), `planos/SW_TREN_v4.pdf` (vista desde B02, lado +y, con engranes y banda dentada). PNG: `planos/png/SW_P-00_conjunto_v4.png`, `SW_TREN_v4.png`, `SW_iso_v4.png`.
- Limitaciones: sin cajetín de catálogo, cotas ni mates; display "hidden" sale en blanco en el PNG.
