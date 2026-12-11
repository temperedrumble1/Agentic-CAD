"""Captura visual FIABLE del viewport de Altair Inspire (corrige defecto D1).

DEFECTO (causa raíz reproducida 2026-10-10):
    `hwx.inspire.gui.saveSnapShot(path)` captura el BUFFER CACHEADO del viewport.
    Sin un repintado previo devuelve el frame ANTERIOR (obsoleto). Reproducción:
        - estado VACIO                 -> 7123 B  sha=df5768cc...
        - se crea un bloque SIN redraw -> 7123 B  sha=df5768cc...  (IDENTICO = obsoleto)
        - mismo bloque CON redrawView  -> 22857 B sha=b071eba7...  (imagen correcta)
    Por eso `saveSnapShot` no servía como evidencia visual.

FIX:
    Redibujar (`inspire.redrawView`) y opcionalmente encuadrar (`inspire.fitView`)
    ANTES de `saveSnapShot`, y VALIDAR la imagen (PNG valido, dimensiones, tamano
    minimo y, opcionalmente, que DIFIERA de hashes de estados previos).

Uso:
    import pmtva_capture
    info = pmtva_capture.capture(r"...\\shot.png", fit=True,
                                 differ_from=[sha_del_estado_anterior])
    if info["ok"]:  ...  # imagen valida (y, si se pidió, distinta del estado previo)

Contrato: NO usar la captura como única evidencia de geometría/resultados; combinar
con consultas de estado (mass/parts) y datos del modelo.
"""
import hashlib
import os
import struct

MIN_BYTES = 2048
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _sha256(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _png_dims(path):
    with open(path, "rb") as fh:
        head = fh.read(24)
    if head[:8] != PNG_MAGIC:
        return None
    w, h = struct.unpack(">II", head[16:24])
    return (w, h)


def capture(path, fit=True, redraw=True, process_events=True,
            width=None, height=None, background=None, exclude_overlays=True,
            min_bytes=MIN_BYTES, differ_from=None):
    """Captura el viewport a `path` de forma FIABLE y lo valida.

    Devuelve un dict con: path, sha256, size, dims, ok y (si aplica) stale.
    `ok=False` si la imagen es inválida o si `differ_from` incluye su sha (obsoleta).
    """
    import hwx.inspire as I
    from hwx.inspire import gui

    ap = os.path.abspath(path)
    info = {"path": ap, "fit": bool(fit), "redraw": bool(redraw)}
    d = os.path.dirname(ap)
    if d:
        os.makedirs(d, exist_ok=True)

    if redraw:
        I.redrawView(process_events)
    if fit:
        try:
            I.fitView()
        except Exception as e:
            info["fit_err"] = repr(e)
    if redraw:
        I.redrawView(process_events)

    kw = {"fitToImage": bool(fit)}
    if exclude_overlays:
        kw["excludeOverlays"] = True
    if width:
        kw["width"] = int(width)
    if height:
        kw["height"] = int(height)
    if background is not None:
        kw["background"] = background
    try:
        gui.saveSnapShot(ap, **kw)
    except TypeError:
        gui.saveSnapShot(ap)

    if not os.path.exists(ap):
        info["ok"] = False
        info["err"] = "no_file"
        return info

    info["size"] = os.path.getsize(ap)
    dims = _png_dims(ap)
    info["dims"] = list(dims) if dims else None
    info["sha256"] = _sha256(ap)

    info["valid_png"] = dims is not None
    info["ok"] = bool(info["valid_png"]) and info["size"] >= min_bytes

    if differ_from:
        if info["sha256"] in set(differ_from):
            info["stale"] = True
            info["ok"] = False
    return info
