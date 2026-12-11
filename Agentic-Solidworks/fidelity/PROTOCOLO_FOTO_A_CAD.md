# Protocolo obligatorio: de foto a CAD fiel

**Por qué existe.** En el proyecto de Máquinas Mecánicas (banda transportadora) las fotos mostraban ruedas con alma rebajada, 8 nervios, anillo interior, cubo, ventanas rectangulares, dientes helicoidales y poleas dentadas. El CAD salió con discos macizos y dientes trapezoidales rectos, incluso en las piezas marcadas "helicoidal". Además, los dientes se "estimaron por FFT" (80/49/22/16 contra 90/41/25/17 contados a mano). La causa no fue falta de herramientas: **no hubo inventario de lo visible ni comparación contra la foto**, y se aceptaron valores supuestos como si fueran datos.

## Regla de oro
> Lo que se ve en la foto **se modela**. Lo que no se ve, **no se inventa**. Lo que no se puede medir, **se marca como supuesto y se dice**. Un conteo **nunca** se supone.

## Lo que se puede prometer (y lo que no)
| Con… | Se consigue | Error típico |
|---|---|---|
| Fotos sin referencia de escala | Forma y proporciones, conteos | Sin medidas absolutas |
| Foto frontal + cuadrícula o regla en el mismo plano, rectificada | Diámetros y posiciones en ese plano | ≈ 1 px ÷ (px/mm) + 0.5 % de la escala (p. ej. ±0.2 mm a 6 px/mm) |
| Lo anterior + **una cota medida con calibrador** (p. ej. Ø exterior) | Escala anclada, el resto proporcional | ±0.1–0.2 mm |
| Calibrador en todas las cotas funcionales | CAD "idéntico" para fabricar | Precisión del calibrador (±0.02–0.05 mm) |
| Fotogrametría offline (COLMAP/Meshroom, 30–80 fotos + barra de escala) | Malla 3D de referencia | 0.4–0.9 mm reportado en la literatura |

Las profundidades (espesores, alturas de nervio, ángulo de hélice) **no se miden en una foto frontal**: hace falta una foto de lado o el calibrador.

## Pasos (en orden; cada uno deja evidencia)
1. **Fotos según la guía** (pídelas al usuario si faltan):
   - Original, **sin anotar** (los círculos y textos de color confunden la medición; pasó con E09).
   - Una pieza por foto, que llene ≥ 50 % del cuadro; frente perpendicular al eje, más una de lado y una isométrica.
   - Fondo que contraste (pieza blanca sobre fondo oscuro y viceversa) y cuadrícula o regla **en el plano de la pieza**.
   - Resolución: **≥ 8 px por diente** en el borde (paso = π·m). Ejemplo: para m = 0.5 hacen falta ≥ 5 px/mm.
2. **Ficha de rasgos** (`ficha.py`, JSON): inventario de TODO lo visible, cada rasgo con la foto y la región donde se ve. Cada valor declara su fuente:
   - `contado_a_mano`, `ficha_fabricante`, `medido_calibrador`, `escala_foto` (con incertidumbre), `norma`, `derivado` o `supuesto`.
   - Validar: `python revisar.py ficha ficha.json`. Bloquea si hay un conteo supuesto, un helicoidal sin ángulo, mano o foto de lado, una medida de foto sin escala o sin incertidumbre, o un rasgo sin evidencia.
3. **Escala** (`revisar.py escala`): se usa solo sin aviso de perspectiva; si lo hay, primero `foto.rectify` con 4 esquinas de una referencia.
4. **Dientes:** el conteo lo hace una **persona**, sobre la pieza o sobre la tira desenrollada con marcas (`revisar.py dientes … --tira`). La herramienta automática es **solo apoyo**: si no coincide con el conteo a mano, se vuelve a contar. Tipo de diente y mano de la hélice: observar en la foto de lado.
5. **Modelar** con `parts_lib` (`gears.GearSpec`, `lib.*`), pasando cada rasgo de la ficha como parámetro. Nada se "simplifica" sin dejarlo escrito en la ficha.
6. **Trazabilidad:** `python revisar.py traza ficha.json meta.json`. Bloquea si un rasgo visible no está modelado, si un conteo o cota difiere, o si el CAD trae un rasgo que no está en la foto.
7. **Superposición:** silueta del CAD (`comparar.cad_mask`) contra la de la foto rectificada (`comparar.photo_mask`) → `revisar.py comparar`. Debe pasar IoU ≥ 0.97 y p95 ≤ 0.3 mm (ajustable según la escala). Se entrega la imagen de superposición (verde = coincide, rojo = falta en el CAD, azul = sobra).
8. **Entrega:** CAD + ficha + reporte de trazabilidad + superposición + lista de cotas supuestas. Si algo no pasa, **se dice** y no se presenta como "idéntico".

## Validación de las herramientas (sin SolidWorks, 2026-11-23)
- **Contador automático (fotos sintéticas** con ruido, desenfoque, gradiente de luz, cuadrícula y 3 % de error de centro, z = 17 a 120):
  - < 4 px/diente: falla siempre.
  - 6 px/diente: 10/10 con buen contraste y 7/10 blanco sobre blanco.
  - **≥ 8 px/diente: 10/10** en ambos casos.
- **Foto real anotada del tren (E01/E02/E08/E09):** acertó E08 (41) solo en la primera versión. Con la versión robusta falló en E09, E02 y E01 **con alto acuerdo interno**, por las anotaciones sobre los dientes, piezas vecinas y blanco sobre blanco. ⇒ el conteo automático nunca es fuente final.
- **Superposición:** un modelo correcto pasa; con 28 dientes en vez de 30, sin ventanas, o como disco macizo "como antes", **no pasa** (`fidelity/tests`).
- **Trazabilidad:** atrapa nervios omitidos, dientes distintos, helicoidal modelado recto y rasgos inventados. En la primera corrida atrapó un cubo que faltaba en la propia ficha de prueba.


## Regla: CAD realista = piezas redondeadas (obligatorio)
Una pieza manufacturada (fundida, forjada, estampada o maquinada) casi nunca tiene aristas vivas ni secciones cuadradas. Si el objetivo es un CAD realista o fiel a fotos:
- Toda pieza lleva redondeos: acuerdos interiores (R2–R6 en fundición/forja), aristas exteriores suavizadas (R0.5–R3) y chaflanes en bordes maquinados y agujeros. Una caja o un prisma sin redondeos se considera **incompleto**, no "simplificado".
- Bielas, manivelas, brazos y soportes: secciones con transiciones suaves (cuerpo en I con acuerdos, ojos tangentes al cuerpo), nunca uniones a escuadra.
- Ejes: escalones con acuerdo, chaflán de entrada, y la geometría real de los extremos (cilindro + cono, roscas, chavetas, tuerca o tornillo de fijación). Nada "encaja solo": modela el elemento de sujeción.
- Un ensamble que debe moverse lleva relaciones de posición que dejan los grados de libertad reales (concéntricas/coincidentes), no componentes fijos; comprueba el giro completo sin interferencias.
- Antes de entregar, revisa cada pieza buscando aristas vivas y cuenta cuántas tienen redondeo; menciona las que queden sin él y por qué.

## Regla: auditoría geométrica nativa antes de entregar (obligatoria)
Caso compresor Bernabe v9: el generador decía "sólido válido", y en SolidWorks el pistón entraba como 3 superficies sueltas y los tornillos como cascarones rotos. El usuario lo vio al hacer zoom.
- `isValid()` de OCC NO basta. Pasa `Agentic-Solidworks/fidelity/audit_brep.py` (astillas, aristas cortas, tolerancias abiertas, malla distinta del área, auto-intersección) y acepta un redondeo solo si la pieza sigue con cero defectos.
- Después de importar cada pieza en SolidWorks ejecuta `geometry.check_bodies` (IBody2.Check3). Se exige: fallos = 0, superficies = 0 y número de cuerpos igual al esperado.
- Anillos, aros y ejes cortos: perfil de revolución con los arcos ya dibujados. Un toro completo hecho por `fillet` o corte sobre un círculo puede llegar a SolidWorks como cuerpo aparte.
- Nunca dejes caras casi coplanares (solapes de 0.01), ni cortes que muerdan a medias una oreja o un reborde: generan astillas al redondear.
- Mira cada pieza por arriba y por debajo, con aristas visibles, y cada unión de cerca. Busca filos en el aire, cuerpos flotando, agujeros a medias y huecos que atraviesan paredes.
- Calibra la cámara con distancia focal creíble (foto de celular 1200x1600: f de 1000 a 1300 px) y con TODAS las fotos a la vez. Un f irreal esconde errores de profundidad de 10 a 20 mm. Comprueba proyectando círculos conocidos (taladros, rodamientos). El plano de corte también es una incógnita: no supongas que pasa por el eje.
