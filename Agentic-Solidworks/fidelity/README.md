# fidelity — de foto a CAD fiel (offline)
Lea primero `PROTOCOLO_FOTO_A_CAD.md`. Módulos:
- `ficha.py`: validación del inventario de rasgos y trazabilidad ficha↔CAD.
- `foto.py`: escala, rectificación, borrado de anotaciones y conteo de apoyo.
- `comparar.py`: superposición de siluetas y compuerta.
- `sintetico.py`: fotos de prueba.
- `revisar.py`: CLI.

Pruebas: `python -m unittest discover -s fidelity/tests` (sin SolidWorks). Requiere OpenCV, numpy y CadQuery (este último para las siluetas del CAD).
