# Complementos de SOLIDWORKS 2025 y su posible integración con agentes

> **Estado: solo inventario y lista de mejoras futuras. No es una orden de implementación.**
> Informe elaborado con ayuda de ChatGPT el 2026-12-10, a partir del administrador de complementos de SOLIDWORKS 2025 de la computadora del autor.
>
> **Uso real hasta hoy:** el autor solo ha usado **SOLIDWORKS CAM** y **SOLIDWORKS Flow Simulation**. Los demás complementos nunca se han probado.
> **Interés prioritario del autor:** **CircuitWorks**, para incorporar al sistema sus propias placas (PCB).

## 1. Contexto

Agentic-CAD conecta agentes de IA con SOLIDWORKS. La meta es ampliar lo que pueden hacer en diseño, análisis, simulación, automatización y desarrollo de ingeniería.

Los módulos de este documento se identificaron revisando a ojo el administrador de complementos. Que aparezcan ahí solo confirma que están registrados. Falta verificar en cada uno:
- si funcionan;
- si la licencia lo cubre;
- si se pueden controlar por programación.

La idea a futuro es no limitar la herramienta al modelado geométrico.

## 2. Prioridad crítica

### SOLIDWORKS Simulation (FEA)
Capacidades, según la licencia:
- Esfuerzos, deformaciones, desplazamientos y factor de seguridad.
- Fatiga y pandeo.
- Frecuencias naturales y vibraciones.
- Análisis térmico.
- Contacto entre componentes.
- Análisis lineal y no lineal.

Con este módulo, el agente podría evaluar la resistencia de una pieza, ubicar las zonas críticas y proponer cambios respaldados por números.

*Pendiente:* aparecen dos entradas "SOLIDWORKS Simulation". Hay que averiguar si están duplicadas, si son versiones distintas o si son instalaciones independientes.

### SOLIDWORKS Flow Simulation 2025 (CFD) — *ya usado por el autor*
Capacidades:
- Flujo interno y externo.
- Presiones, temperaturas, velocidades y turbulencia.
- Transferencia de calor por conducción, convección y radiación.
- Pérdidas de presión y aerodinámica.
- Refrigeración de componentes e interacción térmica entre sólido y fluido.

Aplica a intercambiadores, condensadores, sistemas termosolares, refrigeración, turbomáquinas, conductos y motores térmicos.

El agente podría generar varias geometrías, simularlas y comparar los resultados. El puente ya tiene `flow.inspect`, `flow.qualify` y `flow.read_result`.

### SOLIDWORKS Motion
Capacidades:
- Desplazamientos, velocidades y aceleraciones.
- Reacciones, torque y potencia.
- Fricción y contacto, gravedad, resortes y amortiguadores.
- Mecanismos articulados.

Aplica a motores, transmisiones, engranes, pistones, cigüeñales, robots y maquinaria.

Es dinámica mecánica: no cubre la termodinámica ni el electromagnetismo. En el puente, `motion.run` sigue siendo experimental.

### SOLIDWORKS CAM 2025 — *ya usado por el autor*
Capacidades:
- Reconocimiento de rasgos mecanizables.
- Operaciones, herramientas y trayectorias.
- Simulación CNC.
- Código G mediante posprocesador.

Extendería el flujo de trabajo hasta la manufactura. **Antes de usar en una máquina real cualquier código G generado, hay que validarlo para esa máquina, sus herramientas y el material.**

## 3. Prioridad alta

- **Toolbox Library:** tornillos, tuercas, arandelas, rodamientos, engranes y pasadores normalizados. Así el agente ensambla con piezas estándar en lugar de modelarlas.
- **Toolbox Utilities:** cálculo de vigas y de rodamientos, levas y ranuras normalizadas.
- **Routing:** tuberías, conductos, hidráulica y neumática, mangueras, cableado y arneses. Sirve para conectar físicamente los componentes de un ensamble.
- **CircuitWorks** — *interés prioritario del autor:*
  - Intercambia datos entre el diseño electrónico (ECAD) y el mecánico (MCAD).
  - Importa la PCB en 3D con sus componentes.
  - Verifica que la placa quepa en la carcasa y prepara la geometría para análisis térmico.
  - Junto con Flow Simulation, permite estudiar la refrigeración de la electrónica.
  - **No simula circuitos ni campos electromagnéticos.**
- **TolAnalyst:** acumulación de tolerancias y cadenas dimensionales críticas. Dice si el diseño sigue funcionando con las desviaciones normales de fabricación.
- **SOLIDWORKS Utilities:** compara versiones de piezas, analiza espesores y detecta problemas del modelo. Útil para auditar los cambios hechos por agentes.
- **FeatureWorks:** reconoce operaciones (extrusiones, cortes, agujeros, redondeos, chaflanes, revoluciones) en geometría importada, por ejemplo en archivos STEP generados con CadQuery. No garantiza recuperar el historial paramétrico.
- **ScanTo3D:** ingeniería inversa. Convierte nubes de puntos y mallas en superficies y luego en CAD.

## 4. Especializados / secundarios

- **Plastics:** simula la inyección (llenado, presiones, enfriamiento, contracción, deformación y defectos).
- **Inspection:** genera la documentación de control dimensional.
- **MBD:** pone cotas, tolerancias geométricas, acabados y notas en el modelo 3D.
- **Design Checker:** revisa reglas y estándares de los documentos. Serviría como auditoría adicional.
- **Autotrace:** convierte contornos de imágenes en croquis. No da precisión dimensional por sí solo.
- **Composer:** manuales de montaje y mantenimiento, vistas explosionadas y animaciones.
- **Visualize:** renders fotorrealistas. Es solo presentación, no valida nada.

## 5. Orden de prioridad propuesto

| Complemento | Prioridad |
|---|---|
| Flow Simulation | Crítica |
| Simulation | Crítica |
| Motion | Crítica |
| CAM | Crítica |
| Toolbox Library | Alta |
| Toolbox Utilities | Alta |
| Routing | Alta |
| CircuitWorks | Alta (interés prioritario del autor) |
| TolAnalyst | Alta |
| Utilities | Alta |
| FeatureWorks | Alta |
| ScanTo3D | Alta |
| Plastics | Especializada |
| Inspection | Media |
| MBD | Media |
| Design Checker | Media |
| Autotrace | Media |
| Composer | Secundaria |
| Visualize | Secundaria |

Se excluyen 3DEXPERIENCE Exchange, 3DEXPERIENCE Marketplace, 3DCloudByMe y SOLIDWORKS XPS Driver.

## 6. Qué investigar antes de integrar cualquiera

No hay que suponer que todos se controlan desde la API principal ni que todos tienen automatización equivalente. Para cada complemento hay que revisar:

1. Su identificador y su registro.
2. Las interfaces COM disponibles.
3. Si tiene API o SDK oficial propio.
4. Las bibliotecas de tipos y los ensamblados Interop.
5. Cómo activarlo y desactivarlo por código.
6. Los requisitos de licencia.
7. La compatibilidad con SOLIDWORKS 2025.
8. Si se pueden crear, configurar y ejecutar estudios por código.
9. El acceso a los resultados numéricos y a los archivos generados.
10. Su dependencia de la interfaz gráfica.
11. Si puede ejecutarse sin intervención humana.
12. El uso de recursos y la recuperación ante errores.

Cuando no haya API suficiente, la automatización por interfaz gráfica es el último recurso; primero van siempre las API oficiales. Los complementos se deben cargar solo cuando se necesiten, no todos a la vez, porque el hardware es limitado.

## 7. Objetivo a largo plazo

La meta es un entorno de ingeniería asistido por agentes, que haga ciclos de diseño, análisis, validación y optimización, y no solo que un agente maneje SOLIDWORKS.

El flujo sería:

problema → formulación → geometría → simulación → resultados → evaluación → optimización → validación → manufactura

Estas piezas deben quedar separadas:
- el agente que razona;
- el motor geométrico;
- la automatización de SOLIDWORKS;
- los solucionadores;
- la extracción de resultados;
- la optimización;
- la validación y auditoría independientes.

Ningún resultado de simulación se da por correcto sin verificar las condiciones de frontera, los materiales, la convergencia de malla, la consistencia dimensional, la conservación física y la comparación con modelos analíticos o experimentales.
