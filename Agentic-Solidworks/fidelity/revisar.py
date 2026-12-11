"""CLI del protocolo foto->CAD (offline).
  python revisar.py ficha FICHA.json                       -> valida el inventario
  python revisar.py traza FICHA.json META.json             -> ficha vs CAD (meta que devuelve parts_lib)
  python revisar.py dientes FOTO.jpg CX CY R [--ppm X] [--tira salida.png]   -> conteo de APOYO + tira marcada para contar a mano
  python revisar.py escala FOTO.jpg [--celda 5] [--roi x,y,w,h]
  python revisar.py comparar FOTO.png CAD_MASK.png --ppm X [--salida overlay.png]  (mascaras ya rectificadas, misma escala)
Codigo de salida 0 = pasa, 1 = no pasa."""
import argparse
import json
import sys
import cv2
import numpy as np
import foto, ficha, comparar


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("ficha"); a.add_argument("ficha")
    a = sub.add_parser("traza"); a.add_argument("ficha"); a.add_argument("meta"); a.add_argument("--tol", type=float, default=0.2)
    a = sub.add_parser("dientes"); a.add_argument("foto"); a.add_argument("cx", type=float); a.add_argument("cy", type=float)
    a.add_argument("r", type=float); a.add_argument("--ppm", type=float); a.add_argument("--tira"); a.add_argument("--sin-limpiar", action="store_true")
    a = sub.add_parser("escala"); a.add_argument("foto"); a.add_argument("--celda", type=float, default=5.0); a.add_argument("--roi")
    a = sub.add_parser("comparar"); a.add_argument("foto"); a.add_argument("cad"); a.add_argument("--ppm", type=float, required=True)
    a.add_argument("--salida"); a.add_argument("--iou", type=float, default=0.97); a.add_argument("--p95", type=float, default=0.3)
    o = ap.parse_args(argv)
    ok = True
    if o.cmd == "ficha":
        r = ficha.validar(ficha.cargar(o.ficha)); ok = r["ok"]
    elif o.cmd == "traza":
        f = ficha.cargar(o.ficha)
        r = {"ficha": ficha.validar(f), "cad": ficha.verificar_cad(f, json.load(open(o.meta, encoding="utf-8")), o.tol)}
        ok = r["ficha"]["ok"] and r["cad"]["ok"]
    elif o.cmd == "dientes":
        img = foto.load(o.foto)
        r = foto.count_teeth_auto(img, (o.cx, o.cy), o.r, px_per_mm=o.ppm, clean=not o.sin_limpiar, strip_path=o.tira)
        r["aviso"] = ("SOLO APOYO: un conteo automatico nunca es fuente final. Cuente a mano sobre la tira o la pieza y "
                      "registre fuente 'contado_a_mano' (o 'contado_auto_confirmado' si una persona verifico las marcas).")
        ok = False
    elif o.cmd == "escala":
        roi = tuple(int(v) for v in o.roi.split(",")) if o.roi else None
        r = foto.grid_scale(foto.remove_annotations(foto.load(o.foto)), o.celda, roi)
        ok = r["warning"] is None
    else:
        P = cv2.imread(o.foto, cv2.IMREAD_GRAYSCALE); C = cv2.imread(o.cad, cv2.IMREAD_GRAYSCALE)
        r = comparar.compare(P, C, o.ppm, overlay_path=o.salida)
        r["gate"] = comparar.gate(r, o.iou, o.p95); ok = r["gate"]["pass"]
    print(json.dumps(r, indent=1, ensure_ascii=False, default=lambda v: float(v) if isinstance(v, np.floating) else str(v)))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
