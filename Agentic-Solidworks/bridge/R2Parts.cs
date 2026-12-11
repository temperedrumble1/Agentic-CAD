using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

// CAD R2 (etapa 1): motor generico "part.build" dirigido por datos. El cliente (Python) describe la pieza como lista de operaciones
// (revolve / boss / cut con formas circle, rect, poly, hex), roscas cosmeticas, material de SolidWorks, propiedades y color.
// Entradas en pulgadas; la conversion a metros sigue pasando por Units/M(). Marcos de plano: ver Fittings2.cs.
internal sealed partial class Cad
{
    // Base de materiales: variable SW_MATERIAL_DB; por defecto la de la instalación en español.
    private static readonly string MaterialDb = Environment.GetEnvironmentVariable("SW_MATERIAL_DB") ?? @"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\lang\spanish\sldmaterials\solidworks materials.sldmat";

    private static double D(object o) { return Convert.ToDouble(o); }
    private static double DN(Dictionary<string, object> d, string k) { Require(d.ContainsKey(k), "missing " + k); return D(d[k]); }
    private static double DO(Dictionary<string, object> d, string k, double fb) { return d.ContainsKey(k) ? D(d[k]) : fb; }

    private static int PlaneOf(string name)
    {
        switch ((name ?? "front").ToLowerInvariant())
        {
            case "front": return FrontPlane;
            case "top": return TopPlane;
            case "right": return RightPlane;
            default: throw new ArgumentException("plane must be front, top or right.");
        }
    }

    private static void DrawShapes(SketchManager sk, IList shapes)
    {
        foreach (object item in shapes)
        {
            var d = (Dictionary<string, object>)item;
            string t = (string)d["t"];
            switch (t)
            {
                case "circle": Circle(sk, DN(d, "u"), DN(d, "v"), DN(d, "r")); break;
                case "rect": RectUV(sk, DN(d, "u1"), DN(d, "v1"), DN(d, "u2"), DN(d, "v2")); break;
                case "rect3":
                    // rectangulo girado: (u1,v1)-(u2,v2) es un lado, (u3,v3) fija el ancho en el lado opuesto
                    Require(sk.Create3PointCornerRectangle(M(DN(d, "u1")), M(DN(d, "v1")), 0, M(DN(d, "u2")), M(DN(d, "v2")), 0, M(DN(d, "u3")), M(DN(d, "v3")), 0) != null, "3-point rectangle failed.");
                    break;
                case "poly":
                {
                    var pts = ((IList)d["pts"]).Cast<object>().Select(p => ((IList)p).Cast<object>().Select(D).ToArray()).ToArray();
                    Poly(sk, pts);
                    var segsP = ((ISketch)sk.ActiveSketch).GetSketchSegments() as object[];
                    Require(segsP != null && segsP.Length == pts.Length, "poly: sketch has " + (segsP == null ? 0 : segsP.Length) + " segments, expected " + pts.Length);
                    var skp = (ISketch)sk.ActiveSketch;
                    try { skp.MergePoints(1e-7); } catch { }
                    Require(skp.GetSketchContourCount() >= 1, "poly: no closed contour (segments=" + segsP.Length + ", contours=" + skp.GetSketchContourCount() + ", regions=" + skp.GetSketchRegionCount() + ")");
                    break;
                }
                case "hex":
                {
                    // Poligono regular nativo (CreatePolygon): af = distancia entre caras; rot = 0 deja una cara perpendicular al eje u.
                    double afN = DN(d, "af"), uN = DO(d, "u", 0), vN = DO(d, "v", 0), rotN = DO(d, "rot", 0) * Math.PI / 180;
                    var seg = sk.CreatePolygon(M(uN), M(vN), 0, M(uN + afN / 2 / Math.Cos(Math.PI / 6) * Math.Cos(rotN)), M(vN + afN / 2 / Math.Cos(Math.PI / 6) * Math.Sin(rotN)), 0, 6, false);   // medido: el punto dado es un VERTICE; af = distancia entre caras
                    Require(seg != null, "CreatePolygon failed.");
                    break;
                }
                case "hexlines":
                {
                    double af = DN(d, "af"), u = DO(d, "u", 0), v = DO(d, "v", 0), rot = DO(d, "rot", 0);
                    double rc = af / 2 / Math.Cos(Math.PI / 6);
                    var pts = new double[6][];
                    for (int i = 0; i < 6; i++)
                    {
                        double a = (rot + 60 * i + 30) * Math.PI / 180;     // rot = 0: caras planas paralelas al eje u
                        pts[i] = new[] { u + rc * Math.Cos(a), v + rc * Math.Sin(a) };
                    }
                    Poly(sk, pts);
                    break;
                }
                case "line":
                    Require(sk.CreateLine(M(DN(d, "u1")), M(DN(d, "v1")), 0, M(DN(d, "u2")), M(DN(d, "v2")), 0) != null, "Line failed.");
                    break;
                default: throw new ArgumentException("Unknown shape " + t);
            }
        }
    }

    // Boss/corte por extrusion con sentido explicito. start_in = plano de inicio desplazado a lo largo de la normal del plano.
    private void ExtrudeOp(ModelDoc2 doc, List<string> log, Dictionary<string, object> op, bool cut)
    {
        int plane = PlaneOf(op.ContainsKey("plane") ? (string)op["plane"] : "front");
        double depth = DN(op, "depth"), start = DO(op, "start", 0);
        bool reverse = op.ContainsKey("reverse") && (bool)op["reverse"];
        bool mid = op.ContainsKey("mid") && (bool)op["mid"];
        bool through = op.ContainsKey("through") && (bool)op["through"];
        double before = SolidVolume(doc);
        SketchManager sk = StartSketch(doc, plane);
        DrawShapes(sk, (IList)op["shapes"]);
        ExitSketch(doc, sk);
        int t0 = Math.Abs(start) > 1e-9 ? (int)swStartConditions_e.swStartOffset : (int)swStartConditions_e.swStartSketchPlane;
        int end = (int)(through ? swEndConditions_e.swEndCondThroughAll : mid ? swEndConditions_e.swEndCondMidPlane : swEndConditions_e.swEndCondBlind);
        Feature f = null;
        string tried = "";
        // medido: en FeatureCut4 Dir=false corta hacia -normal (opuesto al boss); reverse=true significa "hacia -normal" en ambos casos
        foreach (bool dir in cut ? new[] { !reverse, reverse } : new[] { reverse })
        {
            ExitSelectLastSketch(doc);
            if (!cut)
                f = doc.FeatureManager.FeatureExtrusion3(true, false, dir, end, 0, M(depth), 0.01,
                    false, false, false, false, 0, 0, false, false, false, false, true, true, true, t0, M(Math.Abs(start)), start < 0);
            else
                f = doc.FeatureManager.FeatureCut4(true, false, dir, end, 0, M(depth), 0,
                    false, false, false, false, 0, 0, false, false, false, false, false, true, true, true, true, false,
                    t0, M(Math.Abs(start)), start < 0, false);
            tried += "dir=" + dir + "=>" + (f != null) + ";";
            if (f == null) continue;
            double after = SolidVolume(doc);
            bool good = cut ? after < before - 1e-13 : after > before + 1e-13;
            if (good) { log.Add((cut ? "cut/" : "boss/") + (op.ContainsKey("name") ? op["name"] : "") + "/dv=" + (after - before)); return; }
            // una operacion que no cambia el volumen: se deshace y se intenta el otro sentido (solo corte)
            doc.EditUndo2(1);
            ExitSelectLastSketch(doc);
        }
        throw new InvalidOperationException("Extrude op failed (" + (cut ? "cut" : "boss") + " " + (op.ContainsKey("name") ? op["name"] : "") + "): " + tried);
    }

    private void RevolveOp(ModelDoc2 doc, List<string> log, Dictionary<string, object> op)
    {
        int plane = PlaneOf(op.ContainsKey("plane") ? (string)op["plane"] : "front");
        bool cut = op.ContainsKey("cut") && (bool)op["cut"];
        double angle = DO(op, "angle_deg", 360) * Math.PI / 180;
        var axis = ((IList)op["axis"]).Cast<object>().Select(p => ((IList)p).Cast<object>().Select(D).ToArray()).ToArray();
        double before = SolidVolume(doc);
        SketchManager sk = StartSketch(doc, plane);
        DrawShapes(sk, (IList)op["shapes"]);
        Require(sk.CreateCenterLine(M(axis[0][0]), M(axis[0][1]), 0, M(axis[1][0]), M(axis[1][1]), 0) != null, "Centerline failed.");
        ExitSketch(doc, sk);
        Require(Revolve(doc, angle, cut, false, 0, 0) != null, "FeatureRevolve2 returned null (" + (op.ContainsKey("name") ? op["name"] : "") + ").");
        double after = SolidVolume(doc);
        Require(cut ? after < before - 1e-13 : after > before + 1e-13, "Revolve did not change volume as expected (" + (op.ContainsKey("name") ? op["name"] : "") + ").");
        log.Add("revolve/" + (op.ContainsKey("name") ? op["name"] : "") + "/dv=" + (after - before));
    }

    private static IEdge FindCircleEdge(ModelDoc2 doc, double[] c, double r, double tol)
    {
        var part = (IPartDoc)doc;
        var bodies = part.GetBodies2((int)swBodyType_e.swSolidBody, false) as object[];
        if (bodies == null) return null;
        foreach (IBody2 body in bodies.Cast<IBody2>())
        {
            var edges = body.GetEdges() as object[];
            if (edges == null) continue;
            foreach (IEdge e in edges.Cast<IEdge>())
            {
                var curve = e.GetCurve() as ICurve;
                if (curve == null || !curve.IsCircle()) continue;
                var p = curve.CircleParams as double[];
                if (p == null || p.Length < 7) continue;
                if (Math.Abs(p[0] - M(c[0])) < tol && Math.Abs(p[1] - M(c[1])) < tol && Math.Abs(p[2] - M(c[2])) < tol && Math.Abs(p[6] - M(r)) < tol)
                    return e;
            }
        }
        return null;
    }

    // Rosca cosmetica sobre la arista circular (centro, radio) indicada. attempts = combinaciones (std, tipo, tamano, diametro, fin, profundidad, nota).
    private object ThreadOp(ModelDoc2 doc, Dictionary<string, object> th)
    {
        var c = ((IList)th["center"]).Cast<object>().Select(D).ToArray();
        double r = DN(th, "r");
        var tries = new List<object>();
        foreach (var at in ((IList)th["attempts"]).Cast<Dictionary<string, object>>())
        {
            string status;
            try
            {
                IEdge edge = FindCircleEdge(doc, c, r, 2e-5);
                if (edge == null) { tries.Add(new { at, ok = false, error = "edge not found" }); continue; }
                doc.ClearSelection2(true);
                bool sel = ((IEntity)edge).Select4(false, null);
                if (!sel) { tries.Add(new { at, ok = false, error = "edge not selectable" }); continue; }
                Feature f = doc.FeatureManager.InsertCosmeticThread3((int)DN(at, "std"), (string)at["type"], (string)at["size"],
                    M(DO(at, "dia", 0)), (int)DO(at, "end", 0), M(DO(at, "depth", 0)), (string)at["note"]);
                status = f == null ? "null" : f.Name + ":" + f.GetTypeName2();
                tries.Add(new { at, ok = f != null, result = status });
                if (f != null) return new { ok = true, used = at, tries };
            }
            catch (Exception e) { tries.Add(new { at, ok = false, error = e.Message }); }
        }
        return new { ok = false, tries };
    }

    // Cierra documentos guardados y limpios dentro de la carpeta de "path" (solo para limpiar piezas propias de pruebas), y los documentos
    // sin guardar cuyos titulos se listan en "titles" (documentos propios huerfanos de un puente anterior).
    private object CloseUnder(string path, Dictionary<string, object> args)
    {
        string folder = System.IO.Path.GetDirectoryName(path) + System.IO.Path.DirectorySeparatorChar;
        var titles = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        object raw;
        if (args.TryGetValue("titles", out raw) && raw is IList) foreach (object t in (IList)raw) titles.Add(Convert.ToString(t));
        var closed = new List<string>();
        var skipped = new List<string>();
        foreach (ModelDoc2 d in Documents())
        {
            string p = d.GetPathName() ?? "";
            string title = d.GetTitle();
            bool inFolder = p.Length > 0 && p.StartsWith(folder, StringComparison.OrdinalIgnoreCase);
            bool byTitle = titles.Contains(title);
            if (!inFolder && !byTitle) continue;
            if (inFolder && !byTitle && d.GetSaveFlag()) { skipped.Add(title); continue; }
            app.CloseDoc(p.Length > 0 ? p : title);
            owned.Remove(p);
            closed.Add(title + (Documents().Any(x => ReferenceEquals(x, d)) ? " (SIGUE ABIERTO)" : ""));
        }
        return new { folder, closed, skipped_dirty = skipped };
    }

    // Importa un STEP oficial de fuentes_originales\cad_comercial\<source> y lo guarda como SLDPRT (path). Solo lectura del origen.
    private object ImportStep(string path, Dictionary<string, object> args)
    {
        string repo = System.IO.Path.GetFullPath(System.IO.Path.Combine(root, "..", "..", ".."));
        string rel = Text(args, "source");
        string src;
        if (rel.StartsWith("@cad/R2/", StringComparison.Ordinal) || rel.StartsWith("@cad/R3/src/", StringComparison.Ordinal)) src = Local(rel);    // STEP ya extraido del zip oficial dentro de cad\R2
        else
        {
            Require(!System.IO.Path.IsPathRooted(rel) && !rel.Contains(".."), "source must be relative to fuentes_originales\\cad_comercial.");
            src = System.IO.Path.GetFullPath(System.IO.Path.Combine(repo, "fuentes_originales", "cad_comercial", rel));
        }
        Require(System.IO.File.Exists(src) && (src.EndsWith(".stp", StringComparison.OrdinalIgnoreCase) || src.EndsWith(".step", StringComparison.OrdinalIgnoreCase)), "STEP not found: " + src);
        NewPath(path);
        UniqueTitle(System.IO.Path.GetFileName(path), null);
        int errors = 0;
        var data = app.GetImportFileData(src);
        int tog = (int)swUserPreferenceToggle_e.swImportMultBodyAsPartData;
        bool wantMulti = args.ContainsKey("multibody") && (bool)args["multibody"];
        bool prevMulti = app.GetUserPreferenceToggle(tog);
        if (wantMulti) app.SetUserPreferenceToggle(tog, true);
        ModelDoc2 doc;
        try { doc = app.LoadFile4(src, "", data, ref errors) as ModelDoc2; }
        finally { if (wantMulti) app.SetUserPreferenceToggle(tog, prevMulti); }
        Require(doc != null, "LoadFile4 returned null, errors=" + errors);
        try
        {
            string kind = ((swDocumentTypes_e)doc.GetType()).ToString();
            if (doc.GetType() == (int)swDocumentTypes_e.swDocASSEMBLY && path.EndsWith(".SLDASM", StringComparison.OrdinalIgnoreCase))
            {
                var boxes = ComponentBoxes(doc);
                var cylA = new List<object>();
                foreach (IComponent2 comp in ((object[])((IAssemblyDoc)doc).GetComponents(true)).Cast<IComponent2>())
                {
                    var md = comp.GetModelDoc2() as IPartDoc;
                    if (md == null) continue;
                    var bds = md.GetBodies2((int)swBodyType_e.swAllBodies, false) as object[] ?? new object[0];
                    cylA.Add(new { bodies = bds.Length, comp = comp.Name2, o = new double[0], a = new double[0], r = -1.0 });
                    foreach (IBody2 bd in bds.Cast<IBody2>())
                        foreach (IFace2 fc in ((object[])bd.GetFaces()).Cast<IFace2>())
                        {
                            var sf = fc.GetSurface() as ISurface;
                            if (sf == null || !sf.IsCylinder()) continue;
                            var cp = sf.CylinderParams as double[];
                            if (cp == null || cp.Length < 7) continue;
                            cylA.Add(new { o = cp.Take(3).Select(Units.MToIn).ToArray(), a = cp.Skip(3).Take(3).ToArray(), r = Units.MToIn(cp[6]) });
                        }
                }
                var saveA = SaveNew(doc, path);
                string pathA = doc.GetPathName();
                app.CloseDoc(pathA);
                return new { save = saveA, source = src, kind, boxes, cyl = cylA };
            }
            if (doc.GetType() != (int)swDocumentTypes_e.swDocPART)
            {
                string t = doc.GetTitle(); app.CloseDoc(t);
                throw new InvalidOperationException("STEP opened as " + kind + " (not a part).");
            }
            var part = (IPartDoc)doc;
            var bodies = part.GetBodies2((int)swBodyType_e.swSolidBody, false) as object[] ?? new object[0];
            var notes = new List<string>();
            string mat = OptText(args, "material");
            if (mat != null)
            {
                string cfg = doc.ConfigurationManager.ActiveConfiguration.Name;
                part.SetMaterialPropertyName2(cfg, MaterialDb, mat);
                string dbr; notes.Add("material=" + part.GetMaterialPropertyName2(cfg, out dbr));
            }
            ApplyCommon(doc, args, notes);
            var g = Mass(doc);
            var cyl = new List<object>();
            foreach (IBody2 b in bodies.Cast<IBody2>())
            {
                var faces = b.GetFaces() as object[] ?? new object[0];
                foreach (IFace2 f in faces.Cast<IFace2>())
                {
                    var s = f.GetSurface() as ISurface;
                    if (s == null) continue;
                    var bx = f.GetBox() as double[];
                    if (s.IsCylinder())
                    {
                        var p = s.CylinderParams as double[];
                        if (p != null && p.Length >= 7) cyl.Add(new { t = "cyl", o = p.Take(3).Select(Units.MToIn).ToArray(), a = p.Skip(3).Take(3).ToArray(), r = Units.MToIn(p[6]), box = bx.Select(Units.MToIn).ToArray() });
                    }
                    else if (s.IsPlane())
                    {
                        var pp = s.PlaneParams as double[];
                        double area = f.GetArea();
                        if (area > 1e-6 && pp != null) cyl.Add(new { t = "pln", n = pp.Take(3).ToArray(), box = bx.Select(Units.MToIn).ToArray(), area_in2 = area / (Units.MetersPerInch * Units.MetersPerInch) });
                    }
                }
            }
            var save = SaveNew(doc, path);
            string title = doc.GetTitle();
            Close(doc); owned.Remove(path);
            return new
            {
                save, source = src, bodies = bodies.Length, geometry = g, mass_lb = Units.KgToLb(g.mass_kg),
                min_in = g.minimum_m.Select(Units.MToIn).ToArray(), max_in = g.maximum_m.Select(Units.MToIn).ToArray(), faces = cyl, notes
            };
        }
        catch { throw; }
    }

    // Re-coloca componentes ya presentes en un ensamble propio (por ComponentReference): filas name, x_ft, y_ft, z_ft, rot (9). Guarda el ensamble.
    private object Retransform(ModelDoc2 doc, Dictionary<string, object> args)
    {
        var assembly = doc as IAssemblyDoc;
        Require(assembly != null, "Retransform requires an assembly.");
        var math = (IMathUtility)app.GetMathUtility();
        var rows = Rows(args, "components").ToList();
        var done = new List<object>();
        foreach (IComponent2 c in ((object[])assembly.GetComponents(true)).Cast<IComponent2>())
        {
            var row = rows.FirstOrDefault(r => Text(r, "name") == c.ComponentReference);
            if (row == null) continue;
            var p = new Placement { x = Units.FtToM(Number(row, "x_ft")), y = Units.FtToM(Number(row, "y_ft")), z = Units.FtToM(Number(row, "z_ft")), rot = Numbers(row, "rot", 9) };
            if (p.rot != null) RequireRotation(p.rot);
            PlaceComponent(doc, assembly, math, c, p);
            done.Add(c.ComponentReference);
        }
        Require(done.Count == rows.Count, "Retransform matched " + done.Count + " of " + rows.Count);
        return new { done, save = SaveExisting(doc, doc.GetPathName()) };
    }

    private object BuildR2(string path, Dictionary<string, object> args)
    {
        ModelDoc2 doc = null;
        var log = new List<string>();
        var threadResults = new List<object>();
        var notes = new List<string>();
        try
        {
            doc = NewDocument(path, swDocumentTypes_e.swDocPART);
            foreach (var op in Rows(args, "ops"))
            {
                string kind = (string)op["op"];
                if (kind == "boss") ExtrudeOp(doc, log, op, false);
                else if (kind == "cut") ExtrudeOp(doc, log, op, true);
                else if (kind == "revolve") RevolveOp(doc, log, op);
                else throw new ArgumentException("Unknown op " + kind);
            }
            Rebuild(doc);
            foreach (var th in Rows(args, "threads")) threadResults.Add(ThreadOp(doc, th));
            string mat = OptText(args, "material");
            if (mat != null)
            {
                var part = (IPartDoc)doc;
                string cfgName = doc.ConfigurationManager.ActiveConfiguration.Name;
                part.SetMaterialPropertyName2(cfgName, MaterialDb, mat);
                string dbRead;
                string matRead = part.GetMaterialPropertyName2(cfgName, out dbRead);
                notes.Add("material=" + matRead + " cfg=" + cfgName);
            }
            ApplyCommon(doc, args, notes);
            string name = OptText(args, "name");
            if (name != null) SetNameProperty(doc, name);
            Rebuild(doc);
            var g = Mass(doc);
            doc.ViewZoomtofit2();
            var save = SaveNew(doc, path);
            bool keep = args.ContainsKey("keep_open") && (bool)args["keep_open"];
            if (!keep)
            {
                // la pieza ya esta guardada y limpia: se cierra para no acumular documentos (SW falla con decenas abiertos)
                Close(doc);
                owned.Remove(path);
            }
            return new
            {
                save, geometry = g, mass_lb = Units.KgToLb(g.mass_kg),
                volume_in3 = g.volume_m3 / Math.Pow(Units.MetersPerInch, 3),
                min_in = g.minimum_m.Select(Units.MToIn).ToArray(), max_in = g.maximum_m.Select(Units.MToIn).ToArray(),
                bbox_in = g.extents_m.Select(Units.MToIn).ToArray(), features = log, threads = threadResults, notes
            };
        }
        catch
        {
            AbortCreation(doc, path);
            throw;
        }
    }
}
