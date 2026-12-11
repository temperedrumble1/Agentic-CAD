"""Auditoria topologica por pieza: caras astilla, aristas cortas, tolerancias, auto-interseccion, malla abierta.
Uso: python audit_brep.py ARCHIVO.step ..."""
import sys, math, json
from collections import Counter
from pathlib import Path
import cadquery as cq
from OCP.BRep import BRep_Tool
from OCP.BOPAlgo import BOPAlgo_ArgumentAnalyzer
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepCheck import BRepCheck_Analyzer

def self_int(s):
    a = BOPAlgo_ArgumentAnalyzer(); a.SetShape1(s.wrapped)
    a.ArgumentTypeMode = True; a.SelfInterMode = True; a.SmallEdgeMode = True
    a.Perform(); return Counter(str(r.GetCheckStatus()).split("_")[-1] for r in a.GetCheckResult())

def audit(s):
    d = []
    for i, f in enumerate(s.Faces()):
        A = f.Area(); es = f.Edges(); per = sum(e.Length() for e in es); n = len(es)
        q = 4 * math.pi * A / per**2 if per else 0
        w = 2 * A / per if per else 0            # ancho medio
        sh = min([e.Length() for e in es if not BRep_Tool.Degenerated_s(e.wrapped)] or [0])
        why = []
        if A < 0.05: why.append("area %.4f" % A)
        if w < 0.08: why.append("astilla w=%.3f" % w)
        if sh < 0.05: why.append("arista %.4f" % sh)
        if f.geomType() in ("BSPLINE", "OTHER", "BEZIER") and A > 0: 
            # comparar malla con el area exacta
            pass
        tol = max([BRep_Tool.Tolerance_s(e.wrapped) for e in es] + [0])
        if tol > 0.01: why.append("tol %.3f" % tol)
        vs, ts = f.tessellate(0.02, 0.1)
        At = sum(((vs[b] - vs[a]).cross(vs[c] - vs[a])).Length / 2 for a, b, c in ts)
        if A > 0.05 and abs(At - A) / A > 0.03: why.append("malla %.3f vs %.3f" % (At, A))
        if why:
            c = f.Center(); d.append((i, f.geomType(), tuple(round(v, 2) for v in c.toTuple()), round(A, 3), n, why))
    return d

if __name__ == "__main__":
    for p in sys.argv[1:]:
        w = cq.importers.importStep(p)
        for k, s in enumerate(w.solids().vals()):
            d = audit(s); ok = BRepCheck_Analyzer(s.wrapped).IsValid()
            try: si = dict(self_int(s))
            except Exception as ex: si = repr(ex)
            print("%s[%d] caras=%d V=%.1f valido=%s self=%s defectos=%d" % (Path(p).stem, k, len(s.Faces()), s.Volume(), ok, si, len(d)), flush=True)
            for r in d[:14]: print("    ", r)
