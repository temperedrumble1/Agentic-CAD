"""Ficha de rasgos foto->CAD: inventario OBLIGATORIO de todo lo que se ve en las fotos, con evidencia y fuente de cada
valor, y verificacion de trazabilidad contra el CAD generado. Si un rasgo visible no esta modelado, o un conteo se
"supuso", o un engrane helicoidal se modelo recto, el CAD NO pasa.

Formato (JSON):
{
  "pieza": "E09",
  "fotos": [{"id": "f1", "archivo": "...jpg", "vista": "frente|atras|lado|iso|detalle",
             "anotada": false, "escala": {"tipo": "cuadricula|referencia|ninguna", "celda_mm": 5, "objeto": "...", "medida_mm": 0}}],
  "rasgos": [
    {"id": "dientes", "tipo": "dientes", "evidencia": [{"foto": "f1", "bbox": [x, y, w, h]}],
     "valores": {"z": 90, "tooth_type": "spur", "helix_deg": 0, "hand": null, "d_tip_mm": 47.0},
     "fuente": {"z": "contado_a_mano", "tooth_type": "observado", "d_tip_mm": "medido_calibrador"},
     "incertidumbre": {"d_tip_mm": 0.3}}
  ]
}
"""
import json

TIPOS = {"dientes", "llanta", "alma", "nervios", "anillo", "cubo", "barreno", "chavetero", "ventanas", "agujeros",
         "chaflan", "redondeo", "rosca", "hexagono", "brida", "nervio", "ranura", "marcado", "volante", "vastago",
         "bonete", "cuerpo", "otro"}
FUENTES_CONTEO = {"contado_a_mano", "contado_auto_confirmado", "ficha_fabricante"}
FUENTES_DIM = {"medido_calibrador", "medido_regla", "ficha_fabricante", "norma", "escala_foto", "derivado", "supuesto"}
TIPOS_DIENTE = {"spur", "helical", "herringbone", "bevel", "worm", "internal", "timing_GT2", "timing_MXL", "timing_otro", "rack"}
CONTEOS = {"z", "n"}

# rasgo de la ficha -> (clave en meta del CAD, tipo de comparacion)
MAPA_CAD = {
    "dientes": {"z": ("z", "exacto"), "tooth_type": ("tooth_type", "exacto"), "helix_deg": ("helix_deg", 1.0),
                "hand": ("hand", "exacto"), "d_tip_mm": ("d_tip", "dim")},
    "nervios": {"n": ("ribs", "exacto"), "ancho_mm": ("rib_w", "dim")},
    "ventanas": {"n": ("windows", "exacto")},
    "agujeros": {"n": ("holes", "exacto"), "d_mm": ("hole_d", "dim")},
    "cubo": {"d_mm": ("hub_d", "dim"), "largo_mm": ("hub_len", "dim")},
    "barreno": {"d_mm": ("bore", "dim")},
    "anillo": {"d_mm": ("inner_ring_d", "dim")},
    "llanta": {"espesor_mm": ("rim_thk", "dim")},
    "alma": {"espesor_mm": ("web_thk", "dim")},
}
# rasgos que el CAD declara y que la ficha debe justificar (si el CAD los trae y la ficha no -> rasgo inventado)
INVENTADOS = {"ribs": "nervios", "windows": "ventanas", "holes": "agujeros", "hub_d": "cubo", "inner_ring_d": "anillo", "rim_thk": "llanta"}


def cargar(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def validar(ficha):
    """Errores (bloquean) y avisos. No mira el CAD: revisa que el inventario sea honesto y suficiente."""
    E, W = [], []
    fotos = {f["id"]: f for f in ficha.get("fotos", [])}
    if not fotos:
        E.append("sin fotos")
    if not ficha.get("rasgos"):
        E.append("sin rasgos: inventarie TODO lo visible (dientes, nervios, cubo, barreno, ventanas, chaflanes...)")
    hay_escala = any(f.get("escala", {}).get("tipo") not in (None, "ninguna") for f in fotos.values())
    for f in fotos.values():
        if f.get("anotada"):
            W.append("foto %s anotada: no medir sobre trazos; pida la original" % f["id"])
    n_dims = n_sup = 0
    vistas_por_rasgo = {}
    for r in ficha.get("rasgos", []):
        rid, tipo = r.get("id"), r.get("tipo")
        if tipo not in TIPOS:
            E.append("%s: tipo desconocido %r" % (rid, tipo))
        ev = r.get("evidencia") or []
        if not ev:
            E.append("%s: sin evidencia (foto y region)" % rid)
        for e in ev:
            if e.get("foto") not in fotos:
                E.append("%s: evidencia en foto inexistente %r" % (rid, e.get("foto")))
        vistas_por_rasgo[rid] = {fotos[e["foto"]].get("vista") for e in ev if e.get("foto") in fotos}
        vals, src = r.get("valores", {}), r.get("fuente", {})
        for k, v in vals.items():
            s = src.get(k)
            if k in CONTEOS:
                if not isinstance(v, int):
                    E.append("%s.%s: un conteo debe ser entero" % (rid, k))
                if s not in FUENTES_CONTEO:
                    E.append("%s.%s: los conteos no se suponen ni se estiman (fuente %r; use %s)" % (rid, k, s, sorted(FUENTES_CONTEO)))
            elif k.endswith("_mm"):
                n_dims += 1
                if s not in FUENTES_DIM:
                    E.append("%s.%s: fuente %r invalida" % (rid, k, s))
                if s == "supuesto":
                    n_sup += 1
                if s == "escala_foto" and not hay_escala:
                    E.append("%s.%s: medido en foto sin referencia de escala" % (rid, k))
                if s == "escala_foto" and k not in r.get("incertidumbre", {}):
                    E.append("%s.%s: medida de foto sin incertidumbre" % (rid, k))
        if tipo == "dientes":
            tt = vals.get("tooth_type")
            if tt not in TIPOS_DIENTE:
                E.append("%s: tooth_type obligatorio, uno de %s" % (rid, sorted(TIPOS_DIENTE)))
            if tt in ("helical", "herringbone"):
                if not vals.get("helix_deg") or vals.get("hand") not in ("right", "left"):
                    E.append("%s: helicoidal exige helix_deg y hand (right|left)" % rid)
                if not (vistas_por_rasgo[rid] & {"lado", "iso", "detalle"}):
                    E.append("%s: la helice no se ve de frente: hace falta evidencia en vista lado/iso/detalle" % rid)
            if tt == "spur" and not (vistas_por_rasgo[rid] & {"lado", "iso", "detalle"}):
                W.append("%s: 'recto' sin foto de lado: confirme que no es helicoidal" % rid)
            if "z" not in vals:
                E.append("%s: falta z" % rid)
    if n_dims and n_sup / n_dims > 0.3:
        W.append("%.0f%% de las cotas son supuestas: el CAD sera aproximado, no 'identico'" % (100 * n_sup / n_dims))
    return {"ok": not E, "errores": E, "avisos": W, "cotas": n_dims, "supuestas": n_sup}


def verificar_cad(ficha, meta, tol_mm=0.2):
    """Trazabilidad ficha <-> meta del CAD (la que devuelven parts_lib.gears.gear / lib.*)."""
    E, W = [], []
    tipos_ficha = {r["tipo"] for r in ficha.get("rasgos", [])}
    for r in ficha.get("rasgos", []):
        mapa = MAPA_CAD.get(r["tipo"])
        if mapa is None:
            W.append("%s (%s): sin verificacion automatica; revise en la superposicion" % (r["id"], r["tipo"]))
            continue
        for k, v in r.get("valores", {}).items():
            if k not in mapa or v is None:
                continue
            key, modo = mapa[k]
            got = meta.get(key)
            if got in (None, 0, 0.0, "") and v not in (0, None, "spur"):
                E.append("%s.%s = %r visible en foto pero NO modelado (meta.%s=%r)" % (r["id"], k, v, key, got))
                continue
            if modo == "exacto":
                if got != v:
                    E.append("%s.%s: foto %r vs CAD %r" % (r["id"], k, v, got))
            else:
                t = float(modo) if not isinstance(modo, str) else max(tol_mm, float(r.get("incertidumbre", {}).get(k, 0)))
                if abs(float(got) - float(v)) > t:
                    E.append("%s.%s: foto %.3f vs CAD %.3f (tol %.3f)" % (r["id"], k, float(v), float(got), t))
    for key, tipo in INVENTADOS.items():
        if meta.get(key) and tipo not in tipos_ficha:
            E.append("CAD tiene %s=%r pero la ficha no muestra '%s': rasgo inventado" % (key, meta[key], tipo))
    return {"ok": not E, "errores": E, "avisos": W}
