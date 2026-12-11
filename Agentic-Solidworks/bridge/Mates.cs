using System;
using System.Collections;
using System.Collections.Generic;
using System.Linq;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

// P1/P2 (2026-11-18): mates de ensamble con AddMate5 (coincident, concentric, parallel, perpendicular, tangent, distance, angle, gear).
// Entidad: {component:"B01-1", name:"Plano1", type:"PLANE|AXIS|FACE|EDGE|POINT", x_mm,y_mm,z_mm (opcional, punto de pick)}
//       o  {component:"E01-1", face_index:N}  (indice de assembly.list_faces; selecciona la cara directamente)
internal sealed partial class Cad
{
    private static string AsmName(ModelDoc2 doc)
    {
        return System.IO.Path.GetFileNameWithoutExtension(doc.GetPathName());
    }

    private static IComponent2 FindComponent(ModelDoc2 doc, string name)
    {
        var asm = (IAssemblyDoc)doc;
        var all = asm.GetComponents(false) as object[];
        Require(all != null, "Assembly has no components.");
        foreach (IComponent2 c in all.Cast<IComponent2>())
            if (string.Equals(c.Name2, name, StringComparison.OrdinalIgnoreCase) || string.Equals(c.ComponentReference, name, StringComparison.OrdinalIgnoreCase)) return c;
        throw new InvalidOperationException("Component not found: " + name + ". Available: " + string.Join(", ", all.Cast<IComponent2>().Select(c => c.Name2)));
    }

    private static List<IFace2> FacesOf(IComponent2 comp)
    {
        object info;
        var bodies = comp.GetBodies3((int)swBodyType_e.swSolidBody, out info) as object[];
        var faces = new List<IFace2>();
        if (bodies == null) return faces;
        foreach (IBody2 b in bodies.Cast<IBody2>())
        {
            var fs = b.GetFaces() as object[];
            if (fs != null) faces.AddRange(fs.Cast<IFace2>());
        }
        return faces;
    }

    private void SelectEntity(ModelDoc2 doc, Dictionary<string, object> e, bool append, int mark)
    {
        object raw;
        if (e.TryGetValue("mark", out raw)) mark = Convert.ToInt32(raw);
        string comp = OptText(e, "component");
        if (e.ContainsKey("select_component"))
        {
            Require(comp != null, "select_component needs component.");
            SelectData cd = ((ISelectionMgr)doc.SelectionManager).CreateSelectData();
            cd.Mark = mark;
            Require(FindComponent(doc, comp).Select4(append, cd, false), "Could not select component " + comp);
            return;
        }
        if (e.ContainsKey("face_index"))
        {
            Require(comp != null, "face_index needs component.");
            var faces = FacesOf(FindComponent(doc, comp));
            int idx = Convert.ToInt32(e["face_index"]);
            Require(idx >= 0 && idx < faces.Count, "face_index out of range (0.." + (faces.Count - 1) + ").");
            SelectData data = ((ISelectionMgr)doc.SelectionManager).CreateSelectData();
            data.Mark = mark;
            Require(((IEntity)faces[idx]).Select4(append, data), "Could not select face " + idx + " of " + comp);
            return;
        }
        string name = Text(e, "name");
        string type = (OptText(e, "type") ?? "PLANE").ToUpperInvariant();
        if (!name.Contains("@") && comp != null) name = name + "@" + FindComponent(doc, comp).Name2 + "@" + AsmName(doc);
        double x = e.ContainsKey("x_mm") ? Number(e, "x_mm") / 1000.0 : 0, y = e.ContainsKey("y_mm") ? Number(e, "y_mm") / 1000.0 : 0, z = e.ContainsKey("z_mm") ? Number(e, "z_mm") / 1000.0 : 0;
        Require(doc.Extension.SelectByID2(name, type, x, y, z, append, mark, null, 0), "SelectByID2 failed: " + type + " '" + name + "'");
    }

    private static int MateType(string t)
    {
        switch ((t ?? "").ToLowerInvariant())
        {
            case "coincident": return (int)swMateType_e.swMateCOINCIDENT;
            case "concentric": return (int)swMateType_e.swMateCONCENTRIC;
            case "perpendicular": return (int)swMateType_e.swMatePERPENDICULAR;
            case "parallel": return (int)swMateType_e.swMatePARALLEL;
            case "tangent": return (int)swMateType_e.swMateTANGENT;
            case "distance": return (int)swMateType_e.swMateDISTANCE;
            case "angle": return (int)swMateType_e.swMateANGLE;
            case "gear": return (int)swMateType_e.swMateGEAR;
            case "lock": return (int)swMateType_e.swMateLOCK;
            default: throw new ArgumentException("Unknown mate type '" + t + "'. Use coincident|concentric|parallel|perpendicular|tangent|distance|angle|gear|lock.");
        }
    }

    private static int AlignOf(string a)
    {
        switch ((a ?? "closest").ToLowerInvariant())
        {
            case "aligned": return (int)swMateAlign_e.swMateAlignALIGNED;
            case "anti": case "anti_aligned": return (int)swMateAlign_e.swMateAlignANTI_ALIGNED;
            default: return (int)swMateAlign_e.swMateAlignCLOSEST;
        }
    }

    private object DoMate(ModelDoc2 doc, Dictionary<string, object> args, int type, double num, double den)
    {
        var entities = Rows(args, "entities").ToArray();
        Require(entities.Length >= 2, "entities needs at least 2 selections.");
        doc.ClearSelection2(true);
        try
        {
            for (int i = 0; i < entities.Length; i++) SelectEntity(doc, entities[i], i > 0, 1);
            double dist = args.ContainsKey("distance_mm") ? Number(args, "distance_mm") / 1000.0 : 0;
            double ang = args.ContainsKey("angle_deg") ? Number(args, "angle_deg") * Math.PI / 180.0 : 0;
            bool flip = args.ContainsKey("flip") && Convert.ToBoolean(args["flip"]);
            bool positioning = args.ContainsKey("positioning_only") && Convert.ToBoolean(args["positioning_only"]);
            int before = MateNames(doc).Count;
            int err = 0;
            var asm = (IAssemblyDoc)doc;
            Mate2 mate = asm.AddMate5(type, AlignOf(OptText(args, "align")), flip, dist, dist, dist, num, den, ang, ang, ang, positioning, false, 0, out err);
            doc.ClearSelection2(true);
            Require(mate != null && err == (int)swAddMateError_e.swAddMateError_NoError,
                "AddMate5 failed. ErrorStatus=" + err + " (" + (swAddMateError_e)err + ")");
            doc.EditRebuild3();
            var names = MateNames(doc);
            return new { type = OptText(args, "type"), error_status = err, mates_before = before, mates_after = names.Count, new_mate = names.Count > 0 ? names[names.Count - 1] : null };
        }
        finally { doc.ClearSelection2(true); }
    }

    private object AddMate(ModelDoc2 doc, Dictionary<string, object> args)
    {
        return DoMate(doc, args, MateType(Text(args, "type")), 1, 1);
    }

    private object AddGearMate(ModelDoc2 doc, Dictionary<string, object> args)
    {
        // numerador/denominador: relacion entre las velocidades angulares de la primera y la segunda seleccion (verificado en prueba, ver LEEME_CAD).
        double num = Positive(args, "ratio_num"), den = Positive(args, "ratio_den");
        return DoMate(doc, args, (int)swMateType_e.swMateGEAR, num, den);
    }

    private static List<string> MateNames(ModelDoc2 doc)
    {
        var names = new List<string>();
        for (Feature f = (Feature)doc.FirstFeature(); f != null; f = (Feature)f.GetNextFeature())
        {
            if (f.GetTypeName2() != "MateGroup") continue;
            for (Feature s = (Feature)f.GetFirstSubFeature(); s != null; s = (Feature)s.GetNextSubFeature()) names.Add(s.Name);
        }
        return names;
    }

    private object ListMates(ModelDoc2 doc)
    {
        var list = new List<object>();
        for (Feature f = (Feature)doc.FirstFeature(); f != null; f = (Feature)f.GetNextFeature())
        {
            if (f.GetTypeName2() != "MateGroup") continue;
            for (Feature s = (Feature)f.GetFirstSubFeature(); s != null; s = (Feature)s.GetNextSubFeature())
                list.Add(new { name = s.Name, type = s.GetTypeName2(), suppressed = s.IsSuppressed(), error_code = s.GetErrorCode() });
        }
        return new { count = list.Count, mates = list };
    }

    private object DeleteMate(ModelDoc2 doc, Dictionary<string, object> args)
    {
        string name = Text(args, "name");
        doc.ClearSelection2(true);
        Require(doc.Extension.SelectByID2(name, "MATE", 0, 0, 0, false, 0, null, 0), "Mate not found: " + name);
        bool ok = doc.Extension.DeleteSelection2((int)swDeleteSelectionOptions_e.swDelete_Absorbed);
        doc.ClearSelection2(true);
        Require(ok, "DeleteSelection2 failed for " + name);
        doc.EditRebuild3();
        return new { deleted = name, remaining = MateNames(doc).Count };
    }

    // assembly.set_fixed {components:[nombres], fixed:bool}: fija/libera (FixComponent/UnfixComponent) componentes.
    private object SetFixed(ModelDoc2 doc, Dictionary<string, object> args)
    {
        bool fix = Convert.ToBoolean(args["fixed"]);
        var names = ((IList)args["components"]).Cast<object>().Select(Convert.ToString).ToArray();
        var asm = (IAssemblyDoc)doc;
        doc.ClearSelection2(true);
        for (int i = 0; i < names.Length; i++)
            Require(FindComponent(doc, names[i]).Select4(i > 0, null, false), "Could not select component " + names[i]);
        if (fix) asm.FixComponent(); else asm.UnfixComponent();
        doc.ClearSelection2(true);
        var after = names.Select(n => new { name = n, fixed_ = FindComponent(doc, n).IsFixed() }).ToArray();
        return new { components = after };
    }

    private object ComponentPose(ModelDoc2 doc, Dictionary<string, object> args)
    {
        var comp = FindComponent(doc, Text(args, "component"));
        var t = comp.Transform2.ArrayData as double[];
        return new { component = comp.Name2, transform = t, fixed_ = comp.IsFixed(), suppressed = comp.IsSuppressed(), visible = comp.Visible };
    }

    // assembly.list_faces {component, kind: cylinder|plane|all, features: bool}: caras con origen/eje/radio en coordenadas del ensamble (m).
    private object ListFaces(ModelDoc2 doc, Dictionary<string, object> args)
    {
        var comp = FindComponent(doc, Text(args, "component"));
        string kind = (OptText(args, "kind") ?? "cylinder").ToLowerInvariant();
        var math = (IMathUtility)app.GetMathUtility();
        var xf = comp.Transform2;
        var faces = FacesOf(comp);
        var rows = new List<object>();
        for (int i = 0; i < faces.Count; i++)
        {
            Surface s = (Surface)faces[i].GetSurface();
            if (s.IsCylinder() && kind != "plane")
            {
                var p = (double[])s.CylinderParams;
                rows.Add(new { index = i, kind = "cylinder", radius_mm = Math.Round(p[6] * 1000, 3), origin = World(math, xf, new[] { p[0], p[1], p[2] }, true), axis = World(math, xf, new[] { p[3], p[4], p[5] }, false), area_mm2 = Math.Round(faces[i].GetArea() * 1e6, 2) });
            }
            else if (s.IsPlane() && kind != "cylinder")
            {
                var p = (double[])s.PlaneParams;
                rows.Add(new { index = i, kind = "plane", normal = World(math, xf, new[] { p[0], p[1], p[2] }, false), point = World(math, xf, new[] { p[3], p[4], p[5] }, true), area_mm2 = Math.Round(faces[i].GetArea() * 1e6, 2) });
            }
        }
        object features = null;
        if (args.ContainsKey("features") && Convert.ToBoolean(args["features"]))
        {
            var fl = new List<string>();
            var pd = (ModelDoc2)comp.GetModelDoc2();
            for (Feature f = (Feature)pd.FirstFeature(); f != null; f = (Feature)f.GetNextFeature())
            {
                string tn = f.GetTypeName2();
                if (tn == "RefPlane" || tn == "RefAxis" || tn == "OriginProfileFeature" || tn == "CoordSys") fl.Add(tn + ":" + f.Name);
            }
            features = fl;
        }
        return new { component = comp.Name2, face_count = faces.Count, faces = rows, features };
    }

    private static double[] World(IMathUtility math, IMathTransform xf, double[] v, bool point)
    {
        double[] a = point ? (double[])((IMathPoint)((IMathPoint)math.CreatePoint(v)).MultiplyTransform(xf)).ArrayData
                           : (double[])((IMathVector)((IMathVector)math.CreateVector(v)).MultiplyTransform(xf)).ArrayData;
        return a.Select(d => Math.Round(d, 6)).ToArray();
    }
}
