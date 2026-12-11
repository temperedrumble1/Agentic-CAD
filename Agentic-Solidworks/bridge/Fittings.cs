using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

// OT-SW-02..05 (ensamble R1): motor generico de operaciones sobre piezas (extrusion, corte, revolucion con perfil poligonal)
// y piezas parametricas simplificadas. Entradas en pulgadas; toda conversion a metros pasa por Units (M()).
internal sealed partial class Cad
{
    private static double M(double inches) { return Units.InToM(inches); }

    private delegate void Draw(SketchManager sk);

    private static void Circle(SketchManager sk, double u, double v, double r)
    {
        Require(sk.CreateCircleByRadius(M(u), M(v), 0, M(r)) != null, "Circle failed.");
    }

    private static void RectUV(SketchManager sk, double u1, double v1, double u2, double v2)
    {
        Require(sk.CreateCornerRectangle(M(u1), M(v1), 0, M(u2), M(v2), 0) != null, "Rectangle failed.");
    }

    private static void Poly(SketchManager sk, double[][] pts)
    {
        for (int i = 0; i < pts.Length; i++)
        {
            double[] a = pts[i], b = pts[(i + 1) % pts.Length];
            Require(sk.CreateLine(M(a[0]), M(a[1]), 0, M(b[0]), M(b[1]), 0) != null, "Line " + i + " failed.");
        }
    }

    private static double SolidVolume(ModelDoc2 doc)
    {
        var part = doc as IPartDoc;
        var bodies = part == null ? null : part.GetBodies2((int)swBodyType_e.swSolidBody, false) as object[];
        if (bodies == null || bodies.Length == 0) return 0;
        int status;
        var v = doc.Extension.GetMassProperties2(2, out status, false) as double[];
        return status == (int)swMassPropertiesStatus_e.swMassPropertiesStatus_OK && v != null && v.Length > 3 ? v[3] : 0;
    }

    private static string PlaneName(int plane) { return plane == FrontPlane ? "front" : plane == TopPlane ? "top" : "right"; }

    // Boss por extrusion. reverse = Dir (sentido opuesto a la normal del plano). offsetIn = condicion inicial "desfase".
    private void BossExtrude(ModelDoc2 doc, List<string> log, int plane, Draw draw, double depthIn, bool mid, double offsetIn, bool reverse)
    {
        double before = SolidVolume(doc);
        SketchManager sk = StartSketch(doc, plane);
        draw(sk);
        ExitSketch(doc, sk);
        int end = (int)(mid ? swEndConditions_e.swEndCondMidPlane : swEndConditions_e.swEndCondBlind);
        int t0 = Math.Abs(offsetIn) > 0 ? (int)swStartConditions_e.swStartOffset : (int)swStartConditions_e.swStartSketchPlane;
        Feature f = doc.FeatureManager.FeatureExtrusion3(true, false, reverse, end, 0, M(depthIn), 0.01,
            false, false, false, false, 0, 0, false, false, false, false, true, true, true, t0, M(Math.Abs(offsetIn)), offsetIn < 0);
        Require(f != null, "FeatureExtrusion3 returned null (" + PlaneName(plane) + ").");
        double after = SolidVolume(doc);
        Require(after > before + 1e-12, "Boss did not add volume (" + PlaneName(plane) + ").");
        log.Add("boss/" + PlaneName(plane) + "/rev=" + reverse + "/dv=" + (after - before));
    }

    // Corte por extrusion: prueba sentidos y exige que el volumen disminuya.
    private void CutExtrude(ModelDoc2 doc, List<string> log, int plane, Draw draw, double depthIn, bool mid, double offsetIn, bool through)
    {
        double before = SolidVolume(doc);
        SketchManager sk = StartSketch(doc, plane);
        draw(sk);
        ExitSketch(doc, sk);
        int end = (int)(through ? swEndConditions_e.swEndCondThroughAll : mid ? swEndConditions_e.swEndCondMidPlane : swEndConditions_e.swEndCondBlind);
        int t0 = Math.Abs(offsetIn) > 0 ? (int)swStartConditions_e.swStartOffset : (int)swStartConditions_e.swStartSketchPlane;
        var tried = new List<string>();
        foreach (bool dir in new[] { true, false })
        {
            ExitSelectLastSketch(doc);
            Feature cut = doc.FeatureManager.FeatureCut4(true, false, dir, end, 0, M(depthIn), 0,
                false, false, false, false, 0, 0, false, false, false, false, false, true, true, true, true, false,
                t0, M(Math.Abs(offsetIn)), offsetIn < 0, false);
            tried.Add("dir=" + dir + "=>" + (cut != null));
            if (cut == null) continue;
            double after = SolidVolume(doc);
            if (after < before - 1e-12) { log.Add("cut/" + PlaneName(plane) + "/dir=" + dir + "/dv=" + (after - before)); return; }
            throw new InvalidOperationException("Cut created but volume did not decrease (" + PlaneName(plane) + ", " + string.Join(";", tried) + ").");
        }
        throw new InvalidOperationException("FeatureCut4 returned null (" + PlaneName(plane) + "). Tried: " + string.Join(";", tried));
    }

    // Revolucion de un perfil poligonal cerrado (u = radio, v = axial) alrededor del eje Y local, plano Alzado.
    private void RevolveProfile(ModelDoc2 doc, List<string> log, double[][] pts, bool cut)
    {
        double before = SolidVolume(doc);
        SketchManager sk = StartSketch(doc, FrontPlane);
        Poly(sk, pts);
        Require(sk.CreateCenterLine(0, 0, 0, 0, M(1), 0) != null, "Centerline failed.");
        ExitSketch(doc, sk);
        Require(Revolve(doc, 2 * Math.PI, cut, false, 0, 0) != null, "FeatureRevolve2 (profile) returned null.");
        double after = SolidVolume(doc);
        Require(cut ? after < before - 1e-12 : after > before + 1e-12, "Revolve did not change volume as expected.");
        log.Add("revolve/cut=" + cut + "/dv=" + (after - before));
    }

    // Revolucion de un anillo rectangular (u1<u2 radios, v1<v2 axial) alrededor del eje Y local. FeatureRevolve2 con un contorno poligonal
    // (CreateLine) devolvio null en SW 2025 SP2; el rectangulo (CreateCornerRectangle) funciona, asi que los perfiles se apilan en anillos.
    private void RevolveRing(ModelDoc2 doc, List<string> log, double u1, double v1, double u2, double v2)
    {
        double before = SolidVolume(doc);
        SketchManager sk = StartSketch(doc, FrontPlane);
        RectUV(sk, u1, v1, u2, v2);
        Require(sk.CreateCenterLine(0, 0, 0, 0, M(1), 0) != null, "Centerline failed.");
        ExitSketch(doc, sk);
        Require(Revolve(doc, 2 * Math.PI, false, false, 0, 0) != null, "FeatureRevolve2 (ring) returned null.");
        double after = SolidVolume(doc);
        Require(after > before + 1e-12, "Ring revolve did not add volume.");
        log.Add("ring/u=" + u1 + ".." + u2 + "/v=" + v1 + ".." + v2 + "/dv=" + (after - before));
    }

    private void RevolveRings(ModelDoc2 doc, List<string> log, params double[][] rings)
    {
        foreach (double[] r in rings) RevolveRing(doc, log, r[0], r[1], r[2], r[3]);
    }
    private static void ApplyCommon(ModelDoc2 doc, Dictionary<string, object> args, List<string> notes)
    {
        object raw;
        if (args.TryGetValue("props", out raw))
        {
            var props = raw as Dictionary<string, object>;
            Require(props != null, "props must be an object.");
            var manager = doc.Extension.get_CustomPropertyManager("");
            foreach (var kv in props)
            {
                int r = manager.Add3(kv.Key, (int)swCustomInfoType_e.swCustomInfoText, Convert.ToString(kv.Value),
                    (int)swCustomPropertyAddOption_e.swCustomPropertyReplaceValue);
                Require(r == (int)swCustomInfoAddResult_e.swCustomInfoAddResult_AddedOrChanged, "Property " + kv.Key + " failed: " + r);
            }
        }
        double[] rgb = Numbers(args, "color_rgb", 3);
        if (rgb != null)
        {
            double transparency = args.ContainsKey("transparency") ? Number(args, "transparency") : 0;
            try { doc.MaterialPropertyValues = new double[] { rgb[0], rgb[1], rgb[2], 1, 1, 0.5, 0.3, transparency, 0 }; }
            catch (Exception e) { notes.Add("color not applied: " + e.Message); }
        }
    }

    private object FinishPart(ModelDoc2 doc, string path, Dictionary<string, object> args, string kind, List<string> log, object extra)
    {
        double rho = args.ContainsKey("material_density_kg_m3") ? Positive(args, "material_density_kg_m3") : 7850;
        double density = SetDensity(doc, rho);
        var notes = new List<string>();
        string name = OptText(args, "name");
        if (name != null) SetNameProperty(doc, name);
        ApplyCommon(doc, args, notes);
        Rebuild(doc);
        var g = Mass(doc);
        doc.ViewZoomtofit2();
        var save = SaveNew(doc, path);
        return new
        {
            kind, save, geometry = g, density_set_kg_m3 = density, mass_lb = Units.KgToLb(g.mass_kg),
            volume_in3 = g.volume_m3 / Math.Pow(Units.MetersPerInch, 3),
            min_in = g.minimum_m.Select(Units.MToIn).ToArray(), max_in = g.maximum_m.Select(Units.MToIn).ToArray(),
            bbox_in = g.extents_m.Select(Units.MToIn).ToArray(), features = log, extra, notes
        };
    }

    private object BuildPart(string path, string kind, Dictionary<string, object> args, Action<ModelDoc2, List<string>> body, object extra)
    {
        ModelDoc2 doc = null;
        var log = new List<string>();
        try
        {
            TraceCad(kind, "new_document", path);
            doc = NewDocument(path, swDocumentTypes_e.swDocPART);
            body(doc, log);
            return FinishPart(doc, path, args, kind, log, extra);
        }
        catch
        {
            AbortCreation(doc, path);
            throw;
        }
    }

    // Sonda de convencion de planos: extrusion blind de un circulo (u=10, v=20 in, r=1, profundidad 5) en cada plano; informa la caja.
    private static string FeatNames(ModelDoc2 doc)
    {
        var l = new List<string>();
        for (IFeature f = doc.FirstFeature() as IFeature; f != null; f = f.GetNextFeature() as IFeature)
            if (f.GetTypeName2() == "ProfileFeature" || f.GetTypeName2() == "Extrusion" || f.GetTypeName2() == "RefPlane") l.Add(f.Name);
        return string.Join("|", l);
    }

    private object ProbeSketch(string path)
    {
        var rows = new List<string>();
        foreach (int variant in new[] { 0, 1, 2 })
        {
            ModelDoc2 doc = null;
            string probe = System.IO.Path.Combine(System.IO.Path.GetDirectoryName(path), "probesk_" + variant + ".SLDPRT");
            try
            {
                doc = NewDocument(probe, swDocumentTypes_e.swDocPART);
                rows.Add("v" + variant + " start " + FeatNames(doc) + " active=" + (doc.GetActiveSketch2() != null));
                doc.ClearSelection2(true);
                IFeature plane = PlaneByIndex(doc, 1);
                bool sel = variant == 2 ? plane.Select2(false, 0) : doc.Extension.SelectByID2(plane.Name, "PLANE", 0, 0, 0, false, 0, null, 0);
                rows.Add("v" + variant + " selected " + sel + " plane=" + plane.Name);
                if (variant == 0) doc.SketchManager.InsertSketch(true);
                else doc.InsertSketch2(true);
                rows.Add("v" + variant + " after insert " + FeatNames(doc) + " active=" + (doc.GetActiveSketch2() != null) + " smActive=" + (doc.SketchManager.ActiveSketch != null));
                var seg = doc.SketchManager.CreateCircleByRadius(M(10), M(20), 0, M(1));
                rows.Add("v" + variant + " circle " + (seg != null) + " " + FeatNames(doc) + " active=" + (doc.GetActiveSketch2() != null));
                doc.SketchManager.InsertSketch(true);
                rows.Add("v" + variant + " after exit " + FeatNames(doc) + " active=" + (doc.GetActiveSketch2() != null));
                foreach (IFeature f in new[] { PlaneByIndex(doc, 0) })
                    for (IFeature g = doc.FirstFeature() as IFeature; g != null; g = g.GetNextFeature() as IFeature)
                        if (g.GetTypeName2() == "ProfileFeature")
                        {
                            var sk = g.GetSpecificFeature2() as ISketch;
                            rows.Add("v" + variant + " sketch " + g.Name + " m2s=" + (sk == null ? "null" : string.Join(",", ((double[])sk.ModelToSketchTransform.ArrayData).Select(v => Math.Round(v, 3)))));
                        }
            }
            catch (Exception e) { rows.Add("v" + variant + " ERR " + e.Message); }
            finally { try { AbortCreation(doc, probe); } catch { } }
        }
        return rows;
    }

    private object ProbePlanes(string path)
    {
        if (path.EndsWith("probesk.SLDPRT", StringComparison.OrdinalIgnoreCase)) return ProbeSketch(path);
        var rows = new List<object>();
        foreach (int plane in new[] { FrontPlane, TopPlane, RightPlane })
            foreach (bool reverse in new[] { false, true })
            {
                ModelDoc2 doc = null;
                string probe = System.IO.Path.Combine(System.IO.Path.GetDirectoryName(path), "probe_" + PlaneName(plane) + "_" + reverse + ".SLDPRT");
                try
                {
                    doc = NewDocument(probe, swDocumentTypes_e.swDocPART);
                    var log = new List<string>();
                    BossExtrude(doc, log, plane, sk => Circle(sk, 10, 20, 1), 5, false, 0, reverse);
                    var g = Mass(doc);
                    var feats = new List<string>();
                    for (IFeature f = doc.FirstFeature() as IFeature; f != null; f = f.GetNextFeature() as IFeature)
                    {
                        string extra = "";
                        if (f.GetTypeName2() == "ProfileFeature")
                        {
                            var sk = f.GetSpecificFeature2() as ISketch;
                            if (sk != null) extra = " m2s=" + string.Join(",", ((double[])sk.ModelToSketchTransform.ArrayData).Take(9).Select(v => Math.Round(v, 3)));
                        }
                        feats.Add(f.Name + ":" + f.GetTypeName2() + extra);
                    }
                    rows.Add(new { feats, plane = PlaneName(plane), reverse, min_in = g.minimum_m.Select(Units.MToIn).ToArray(), max_in = g.maximum_m.Select(Units.MToIn).ToArray() });
                }
                finally { AbortCreation(doc, probe); }
            }
        return rows;
    }
}
