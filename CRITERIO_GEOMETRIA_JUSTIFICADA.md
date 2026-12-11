# Criterio de geometría justificada

Rev. A, 3-dic-2026. Es obligatorio para cualquier agente que modele en Agentic-CAD, sea en SolidWorks, CadQuery u otro programa.

## La regla

**Ninguna geometría se dibuja "porque sí".** Cada forma, sección, perfil, tamaño, altura y unión debe tener una razón concreta que se pueda decir en una frase. Esa razón sale de lo que la pieza tiene que hacer: su función, las cargas, la fabricación, el montaje, el acceso, la ergonomía, el sensor o la norma.

Si la razón existe, la geometría se hace lo más fiel posible a ella. Si no existe, la geometría no está terminada.

Es un error típico modelar todo con cajas y prismas rectangulares porque es lo más fácil de escribir en código. Las máquinas reales no son así: cada pieza tiene la forma que su función, su fabricación y su montaje le imponen. **Un prisma rectangular también necesita justificación.** Muchas veces la tiene, por ejemplo un panel cortado en láser, un PTR de un marco soldado o la envolvente de una pieza comprada. Pero se dice cuál es.

## 1. Preguntas que cada geometría debe contestar

Antes de modelar una pieza, y otra vez antes de entregarla:

1. **¿Qué función cumple?** Si no cumple ninguna, se quita.
2. **¿Qué cargas recibe y en qué dirección?** Pueden ser tensión, compresión, flexión en un plano, flexión en cualquier dirección, torsión, impacto o vibración.
3. **¿Cómo se fabrica con lo que hay?** Proceso, herramienta y tamaño máximo (cama de impresora, mesa del láser, dobladora, torno).
4. **¿Cómo se une a sus vecinas?** Tornillo, soldadura, remache, pegamento o encaje. El elemento de unión se modela o se lista; **nada flota ni "encaja solo"**.
5. **¿Por dónde baja la carga al piso?** Cada pieza tiene un camino de carga continuo hasta el suelo.
6. **¿Quién la toca, ve o mantiene?** Considera la mano del operador, el acceso para la herramienta, la holgura para desmontar y la visibilidad.
7. **¿Qué restricción de sistema le aplica?** Por ejemplo: sin metal dentro del campo de un detector, superficies negras mate frente a una cámara, sin aristas que atoren el flujo.
8. **¿Qué alternativa se descartó y por qué?** Si no hay alternativa considerada, la decisión no se tomó.

Las respuestas quedan escritas en una **ficha de justificación** (§6), una fila por pieza o rasgo.

## 2. Cómo elegir la sección según la carga

Esta es la mecánica de materiales que decide la forma de la sección.

| Solicitación dominante | Sección adecuada | Por qué |
|---|---|---|
| **Torsión** | Tubo **redondo** cerrado | Es la sección que más rigidez y resistencia a torsión da por kg. Las secciones abiertas (ángulo, canal, solera) son muy débiles a torsión. |
| **Flexión en cualquier dirección**: carga que gira, como un poste con un brazo giratorio | Tubo **redondo** | Tiene el mismo módulo de sección en todas las direcciones. |
| **Flexión en un solo plano** | Rectangular, canal o I, **con el peralte en el plano de la carga** | El momento de inercia crece con el cubo del peralte. |
| **Pandeo de columna** | Tubo redondo o cuadrado | Tiene el radio de giro igual o casi igual en ambos ejes. |
| **Marco soldado o atornillado con uniones a 90° y paneles encima** | Tubo **cuadrado o rectangular (PTR)** | Las caras planas permiten cortes rectos, soldadura a tope y paneles atornillados sin boca de pescado. El tubo redondo exige destajar cada unión. |
| **Solo tensión**: tirante o colgante | Solera, varilla roscada o cable | Toda el área trabaja y no hay pandeo. |
| **Soporte ligero, ménsula o escuadra** | Ángulo, lámina doblada en L o U, o pieza impresa con nervios | Un bloque macizo desperdicia material, pesa y no tiene cómo fijarse. |
| **Eje que gira** | Barra redonda con escalones, chaflanes y su fijación | Rodamiento, buje, prisionero o chaveta: la geometría la dicta el elemento que monta. |
| **Agarradera o manija** | Redonda u ovalada, sin aristas, con espacio libre para los dedos | La mano agarra un cilindro y una arista vive lastima. El diámetro y la holgura se toman de una referencia de ergonomía o del catálogo de jaladeras, nunca se suponen. |
| **Superficie de deslizamiento o guía de producto** | Entradas con chaflán o radio y uniones sin escalón en el sentido del flujo | Así no se atora la pieza ni se acumula suciedad. |

Si dos criterios chocan, por ejemplo torsión (redondo) contra facilidad de unión (cuadrado), se dice cuál gana y por qué. Si la carga es pequeña frente a la capacidad del perfil, la fabricación suele ganar. Hay que mostrar el número que lo respalda.

## 3. Primero lo que existe: perfiles comerciales, piezas compradas y reúso

Cuando el proyecto no puede mandar a maquinar, las piezas estructurales **son perfiles comerciales cortados, doblados, barrenados y soldados**. No son piezas de maquinaria inventadas.

- **Usa el catálogo del proveedor**, no medidas inventadas. Perfiles habituales en México, en acero al carbón y a veces en aluminio:
  - PTR cuadrado y rectangular: 1", 1¼", 1½", 2", 2×1", 3×1½", calibres 14 a 18 y 3/16";
  - tubo redondo estructural o de cédula 30/40 (½" a 2");
  - ángulo de lados iguales: ¾" a 2", espesores ⅛" a ¼";
  - solera: ½" a 4" × ⅛" a ½";
  - canal U y CPS (monten);
  - redondo y cuadrado macizo;
  - lámina negra, galvanizada e inoxidable: calibres 10 a 26;
  - varilla roscada, perfil de aluminio ranurado 2020/3030/4040 y su tornillería.

  Las medidas exactas, los espesores y los pesos se toman de la hoja del proveedor (IMSA, Ternium, Aceros Monterrey, Gerdau u otro) y la fuente se anota. Si no se ha consultado, la medida se marca **SUP / POR VERIFICAR**.
- **Las piezas compradas** (motores, celdas de carga, rodamientos, sensores, jaladeras, niveladoras, bisagras, interruptores) se modelan con su envolvente real de la hoja de datos **y con sus barrenos de montaje**. Un bloque sin barrenos no muestra cómo se fija.
- **Reúso** (impresoras 3D, equipos viejos): primero se inventaría lo disponible y el diseño se ajusta a esas piezas, no al revés.
- **Las piezas impresas en 3D** tienen forma de pieza impresa:
  - nervios, acuerdos y paredes de espesor uniforme, no bloques macizos;
  - orientación de impresión elegida según la dirección de la carga (las capas resisten poco en Z);
  - tamaño menor que la cama, o partida con unión atornillada;
  - insertos roscados o tuercas cautivas donde lleva tornillo.
- **Las piezas de lámina cortada en láser 2D** se diseñan planas:
  - pestaña y ranura, alivios de doblez y radio de doblez del material;
  - nada que exija maquinado posterior.

## 4. Material de chatarrería

Si se planea usar perfiles o piezas de desecho, el diseño debe admitirlo.

1. **Diseña con familias de medidas, no con una sola.** Por ejemplo, poste de tubo redondo de 2" a 2½" con espesor ≥ 2.8 mm. La pieza de chatarra que entre en la familia sirve. Las uniones se diseñan para absorber esa variación con bridas, abrazaderas o barrenos ovalados.
2. **Identifica el material antes de usarlo:**
   - imán, para distinguir acero al carbón de inoxidable austenítico y aluminio;
   - densidad (peso y volumen);
   - chispa en esmeril, para distinguir bajo de alto carbono;
   - lima, para la dureza: si la lima no muerde, la pieza está templada y no se suelda sin precalentar;
   - aspecto de la fractura.

   Lo que no se identifica se usa solo donde la carga es baja y hay margen grande.
3. **Revisa el estado:**
   - espesor real con vernier en varios puntos (la corrosión adelgaza);
   - rectitud con regla o hilo;
   - grietas en soldaduras viejas y barrenos;
   - abolladuras en tubos a compresión.
4. **Trátalo:**
   - desoxidar con cepillo o fibra y convertidor de óxido;
   - desengrasar;
   - enderezar en frío si la flecha es pequeña;
   - cortar las zonas dañadas;
   - aplicar primario antes de ensamblar;
   - no soldar piezas galvanizadas sin quitar el zinc y ventilar.
5. **Calcula con el espesor medido**, no con el nominal, y con el material más débil de los posibles si no se identificó.

## 5. Errores de lógica que este criterio prohíbe

- **Bloques macizos de relleno** como soportes, separadores, bases o pilares. Se sustituyen por el perfil, la pieza impresa con nervios o el elemento comercial que de verdad se usaría.
- **Piezas flotando**: cualquier componente sin soporte ni unión modelada.
- **Mecanismos sin transmisión**: un motor sin banda, engrane, acople o eje que lo conecte con lo que mueve.
- **Montajes que anulan la función**:
  - una celda de carga apoyada en toda su longitud, que no puede flexionar ni medir;
  - un rodamiento sin asiento ni fijación axial;
  - una guía sin precarga.
- **Todo cuadrado por costumbre**: secciones rectangulares en piezas a torsión o con carga que cambia de dirección, sin el número que lo justifique.
- **Aristas vivas donde hay manos o flujo de producto.**
- **Medidas "redondas" sin origen**, como 20, 50 o 100: cada una sale de un cálculo, un catálogo, una holgura o una norma.

## 6. Ficha de justificación (entregable obligatorio)

Para cada pieza o rasgo del modelo, una fila:

| Pieza | Función | Carga o restricción dominante | Forma y perfil elegidos | Alternativa descartada y por qué | Fabricación o compra | Fuente (cálculo, catálogo, norma) | Estado |
|---|---|---|---|---|---|---|---|

El **Estado** es uno de tres:
- **JUSTIFICADA**;
- **SUP**: la razón existe pero falta un dato o un ensayo;
- **SIN RAZÓN**: se rediseña antes de entregar.

**Compuerta de entrega:** no se entrega un modelo ni un plano con filas SIN RAZÓN. Las filas SUP se listan en el informe.

## 7. Cómo se aplica en el flujo de Agentic-CAD

1. Antes de modelar, se hace la ficha con la función, la carga y la fabricación de cada pieza.
2. Se modela a partir de la ficha: perfiles de `parts_lib` o del catálogo, piezas compradas con sus barrenos y uniones visibles.
3. Se hace la verificación de choques y barridos, y **la verificación de apoyos**: una lista de pares (pieza, lo que la sostiene) donde cada pieza debe tocar de verdad a su apoyo (distancia ≤ 0.2 mm). La verificación de choques no ve una pieza que flota, porque flotar no es chocar. En el S1 del CPR-1, esta revisión encontró:
   - varillas apoyadas fuera del piso;
   - una espira "embebida" a 18 mm de la pared;
   - niveladoras metidas en una pata hueca sin tapa ni tuerca.
4. Antes de entregar, se revisa la ficha pieza por pieza contra el modelo. Se busca cualquier prisma o cilindro y se pregunta: ¿por qué tiene esta forma?
5. En el informe al usuario se dicen las filas SUP y lo que falta para cerrarlas.
