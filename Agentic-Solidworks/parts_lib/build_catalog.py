"""Genera STEP + meta JSON + PNG de cada pieza del catalogo en parts_lib/out/. Sin SolidWorks.
Uso: python build_catalog.py [familia ...]   (por defecto: un juego representativo)"""
import json
import sys
from pathlib import Path
import lib, verify

OUT = Path(__file__).resolve().parent / "out"
SET = [("hex_bolt", {"size": "M10", "length": 40}), ("hex_bolt", {"size": "M16", "length": 60}), ("hex_nut", {"size": "M10"}),
       ("washer", {"size": "M10"}), ("flange_wn", {"nps": "2"}), ("flange_wn", {"nps": "4"}), ("gate_valve", {"nps": "2"}),
       ("gate_valve", {"nps": "4"}), ("handwheel", {}), ("rib_plate", {}), ("hex_nipple", {})]


def main(only=None):
    OUT.mkdir(exist_ok=True)
    report = []
    for fam, kw in SET:
        if only and fam not in only:
            continue
        p = lib.CATALOG[fam](**kw)
        r = verify.check(p)
        r.update(verify.step_roundtrip(p, OUT / (p.name + ".step")))
        r["png"] = verify.render_png(p, OUT / (p.name + ".png"))
        (OUT / (p.name + ".json")).write_text(json.dumps(dict(p.meta, name=p.name, check=r), indent=1), encoding="utf-8")
        report.append(r)
        print(("OK  " if r["ok"] and r["solids_back"] == 1 else "FALLA"), p.name, r["volume_mm3"], r["bbox_mm"])
    (OUT / "informe.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    return all(r["ok"] and r["solids_back"] == 1 for r in report)


if __name__ == "__main__":
    sys.exit(0 if main(sys.argv[1:] or None) else 1)
