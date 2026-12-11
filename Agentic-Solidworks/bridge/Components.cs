using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

// OT-SW-01: tubo hueco, codo por revolucion, lectura de cajas/transformaciones/puertos.
// Entradas en unidades inglesas; toda conversion pasa por la clase Units.
internal sealed partial class Cad
{
    private const int FrontPlane = 0, TopPlane = 1, RightPlane = 2;
    private static readonly string[] PipeStrategies = { "disc_cut", "thin_dir0", "thin_dir1", "revolve_rect" };
    private static readonly string[] ElbowStrategies = { "ring_revolve", "disc_cut", "thin_dir0", "thin_dir1" };

    private static string OptText(Dictionary<string, object> args, string key)
    {
        object value;
        return args.TryGetValue(key, out value) ? value as string : null;
    }

    private static double[] Numbers(Dictionary<string, object> args, string key, int count)
    {
        object raw;
        if (!args.TryGetValue(key, out raw)) return null;
        var items = raw as System.Collections.IList;
        Require(items != null && items.Count == count, key + " must be an array of " + count + " numbers.");
        var values = new double[count];
        for (int i = 0; i < count; i++)
        {
            object item = items[i];
            Require(item is int || item is long || item is decimal || item is double || item is float, key + " must be numeric.");
            values[i] = Convert.ToDouble(item);
            Require(!double.IsNaN(values[i]) && !double.IsInfinity(values[i]), key + " must be finite.");
        }
        return values;
    }

    private static IFeature PlaneByIndex(ModelDoc2 doc, int index)
    {
        int seen = -1;
        for (IFeature f = doc.FirstFeature() as IFeature; f != null; f = f.GetNextFeature() as IFeature)
            if (f.GetTypeName2() == "RefPlane" && ++seen == index) return f;
        return null;
    }

    private SketchManager StartSketch(ModelDoc2 doc, int planeIndex)
    {
        doc.ClearSelection2(true);
        IFeature plane = PlaneByIndex(doc, planeIndex);
        Require(plane != null, "Reference plane " + planeIndex + " not found.");
        // Select2 on the feature object always ended up sketching on the Front plane (probe red_r1, 2026-11-11); select by name.
        Require(doc.Extension.SelectByID2(plane.Name, "PLANE", 0, 0, 0, false, 0, null, 0), "Reference plane " + plane.Name + " could not be selected.");
        SketchManager sketch = doc.SketchManager;
        var selMgr = (SelectionMgr)doc.SelectionManager;
        TraceCad("sketch", "plane=" + plane.Name + " selected=" + selMgr.GetSelectedObjectCount2(-1) + " type=" + selMgr.GetSelectedObjectType3(1, -1) + " active=" + ReferenceEquals(doc, app.ActiveDoc), doc.GetTitle());
        sketch.InsertSketch(true);
        for (int wait = 0; wait < 0; wait++) { }
        TraceCad("sketch", "plane" + planeIndex + " features=" + doc.GetFeatureCount(), doc.GetTitle());
        // ActiveSketch can read null right after InsertSketch(true) in this SW build; entity creation is checked by callers.
        return sketch;
    }

    private static void ExitSketch(ModelDoc2 doc, SketchManager sk)
    {
        sk.InsertSketch(true);
        IFeature last = null;
        for (IFeature f = doc.FirstFeature() as IFeature; f != null; f = f.GetNextFeature() as IFeature)
            if (f.GetTypeName2() == "ProfileFeature") last = f;
        Require(last != null, "No sketch feature found after leaving the sketch.");
        doc.ClearSelection2(true);
        Require(last.Select2(false, 0), "Could not select the new sketch.");
    }

    private static void ExitSelectLastSketch(ModelDoc2 doc)
    {
        IFeature last = null;
        for (IFeature f = doc.FirstFeature() as IFeature; f != null; f = f.GetNextFeature() as IFeature)
            if (f.GetTypeName2() == "ProfileFeature") last = f;
        doc.ClearSelection2(true);
        Require(last != null && last.Select2(false, 0), "Could not select the last sketch.");
    }

    private static double SetDensity(ModelDoc2 doc, double rho)
    {
        int id = (int)swUserPreferenceDoubleValue_e.swMaterialPropertyDensity;
        int opt = (int)swUserPreferenceOption_e.swDetailingNoOptionSpecified;
        Require(doc.Extension.SetUserPreferenceDouble(id, opt, rho), "SetUserPreferenceDouble(density) returned false.");
        double back = doc.Extension.GetUserPreferenceDouble(id, opt);
        Require(Math.Abs(back - rho) < 1e-6, "Density read-back differs: " + back);
        return back;
    }

    private static Feature Extrude(ModelDoc2 doc, double depth)
    {
        var sm = (SelectionMgr)doc.SelectionManager;
        TraceCad("extrude", "features=" + doc.GetFeatureCount() + " activeSketch=" + (doc.GetActiveSketch2() != null) + " sel=" + sm.GetSelectedObjectCount2(-1) + " type=" + (sm.GetSelectedObjectCount2(-1) > 0 ? sm.GetSelectedObjectType3(1, -1) : -1), doc.GetTitle());
        return doc.FeatureManager.FeatureExtrusion3(
            true, false, false, (int)swEndConditions_e.swEndCondBlind, 0, depth, 0.01,
            false, false, false, false, 0, 0, false, false, false, false, true, true, true, 0, 0, false);
    }

    private static Feature Revolve(ModelDoc2 doc, double angle, bool cut, bool thin, double thickness, int thinType)
    {
        return doc.FeatureManager.FeatureRevolve2(true, true, thin, cut, false, false,
            (int)swEndConditions_e.swEndCondBlind, 0, angle, 0, false, false, 0, 0,
            thinType, thickness, 0, true, true, true);
    }

    private void BuildPipe(ModelDoc2 doc, string strategy, double od, double id, double len)
    {
        SketchManager sk;
        switch (strategy)
        {
            case "disc_cut":
                sk = StartSketch(doc, FrontPlane);
                Require(sk.CreateCircleByRadius(0, 0, 0, od / 2) != null, "Outer circle failed.");
                ExitSketch(doc, sk);
                Require(Extrude(doc, len) != null, "FeatureExtrusion3 (solid disc) returned null.");
                sk = StartSketch(doc, FrontPlane);
                Require(sk.CreateCircleByRadius(0, 0, 0, id / 2) != null, "Inner circle failed.");
                ExitSketch(doc, sk);
                {
                    var tried = new List<string>();
                    bool cutOk = false;
                    foreach (bool through in new[] { false, true })
                        foreach (bool flip in new[] { false, true })
                            foreach (bool dir in new[] { true, false })
                            {
                                if (cutOk) break;
                                ExitSelectLastSketch(doc);
                                int end = (int)(through ? swEndConditions_e.swEndCondThroughAll : swEndConditions_e.swEndCondBlind);
                                var cut = doc.FeatureManager.FeatureCut4(true, flip, dir, end, 0, len, 0,
                                    false, false, false, false, 0, 0, false, false, false, false, false, true, true, true, true, false,
                                    0, 0, false, false);
                                tried.Add((through ? "through" : "blind") + "/flip=" + flip + "/dir=" + dir + "=>" + (cut != null));
                                cutOk = cut != null;
                            }
                    TraceCad("pipe", "cut tries " + string.Join(";", tried), doc.GetTitle());
                    Require(cutOk, "FeatureCut4 (inner bore) returned null. Tried: " + string.Join(";", tried));
                }
                break;
            case "thin_dir0":
            case "thin_dir1":
                sk = StartSketch(doc, FrontPlane);
                Require(sk.CreateCircleByRadius(0, 0, 0, od / 2) != null, "Outer circle failed.");
                ExitSketch(doc, sk);
                Require(doc.FeatureManager.FeatureExtrusionThin2(true, false, false, (int)swEndConditions_e.swEndCondBlind, 0,
                    len, 0, false, false, false, false, 0, 0, false, false, false, false, true,
                    (od - id) / 2, 0, 0, strategy == "thin_dir1" ? 1 : 0, 0, false, 0, true, true, 0, 0, false) != null,
                    "FeatureExtrusionThin2 returned null.");
                break;
            case "revolve_rect":
                // Planta: u -> X, v -> -Z. Perfil rectangular de un solo contorno; eje = linea central en u = 0.
                sk = StartSketch(doc, TopPlane);
                Require(sk.CreateCenterLine(0, 0, 0, 0, -len, 0) != null, "Centerline failed.");
                Require(sk.CreateCornerRectangle(id / 2, -len, 0, od / 2, 0, 0) != null, "Wall rectangle failed.");
                ExitSketch(doc, sk);
                Require(Revolve(doc, 2 * Math.PI, false, false, 0, 0) != null, "FeatureRevolve2 (rectangle) returned null.");
                break;
            default:
                throw new ArgumentException("Unknown pipe strategy: " + strategy);
        }
    }

    private object CreatePipe(string path, Dictionary<string, object> args)
    {
        double od = Units.InToM(Positive(args, "od_in"));
        double id = Units.InToM(Positive(args, "id_in"));
        double len = Units.FtToM(Positive(args, "length_ft"));
        double rho = args.ContainsKey("material_density_kg_m3") ? Positive(args, "material_density_kg_m3") : 7850;
        Require(id < od, "id_in must be smaller than od_in.");
        string name = OptText(args, "name");
        string requested = OptText(args, "strategy") ?? "auto";
        Require(requested == "auto" || PipeStrategies.Contains(requested), "Unknown strategy.");
        double expectedVolume = Math.PI / 4 * (od * od - id * id) * len;
        var attempts = new List<object>();
        foreach (string strategy in PipeStrategies)
        {
            if (requested != "auto" && requested != strategy) continue;
            ModelDoc2 doc = null;
            var timer = Stopwatch.StartNew();
            try
            {
                TraceCad("pipe", "new_document/" + strategy, path);
                doc = NewDocument(path, swDocumentTypes_e.swDocPART);
                TraceCad("pipe", "build/" + strategy, path);
                BuildPipe(doc, strategy, od, id, len);
                double density = SetDensity(doc, rho);
                Rebuild(doc);
                var geometry = Mass(doc);
                Require(Math.Abs(geometry.volume_m3 - expectedVolume) <= expectedVolume * 0.01,
                    "Volume " + geometry.volume_m3 + " differs from analytic " + expectedVolume + ".");
                Require(Math.Abs(geometry.extents_m[0] - od) < 1e-4 && Math.Abs(geometry.extents_m[1] - od) < 1e-4 &&
                    Math.Abs(geometry.extents_m[2] - len) < 1e-4,
                    "Extents differ: " + string.Join(",", geometry.extents_m));
                if (name != null) SetNameProperty(doc, name);
                ApplyCommon(doc, args, new List<string>());
                doc.ViewZoomtofit2();
                var save = SaveNew(doc, path);
                attempts.Add(new { strategy, ok = true, seconds = timer.Elapsed.TotalSeconds });
                return new
                {
                    strategy, attempts, save, geometry,
                    density_set_kg_m3 = density,
                    expected = new { volume_m3 = expectedVolume, mass_kg = expectedVolume * rho },
                    mass_lb = Units.KgToLb(geometry.mass_kg),
                    bbox_in = geometry.extents_m.Select(Units.MToIn).ToArray(),
                    ports = Ports(doc, geometry.center_of_mass_m)
                };
            }
            catch (Exception e)
            {
                attempts.Add(new { strategy, ok = false, error = e.Message, seconds = timer.Elapsed.TotalSeconds });
                AbortCreation(doc, path);
            }
        }
        throw new InvalidOperationException("All pipe strategies failed: " +
            string.Join(" | ", attempts.Select(a => a.ToString())) + " :: " +
            new System.Web.Script.Serialization.JavaScriptSerializer().Serialize(attempts));
    }

    private static void SetNameProperty(ModelDoc2 doc, string name)
    {
        var manager = doc.Extension.get_CustomPropertyManager("");
        manager.Add3("NOMBRE", (int)swCustomInfoType_e.swCustomInfoText, name,
            (int)swCustomPropertyAddOption_e.swCustomPropertyReplaceValue);
    }

    private void BuildElbow(ModelDoc2 doc, string strategy, double od, double id, double radius, double theta)
    {
        SketchManager sk;
        switch (strategy)
        {
            case "ring_revolve":
                sk = StartSketch(doc, FrontPlane);
                Require(sk.CreateCircleByRadius(radius, 0, 0, od / 2) != null, "Outer circle failed.");
                Require(sk.CreateCircleByRadius(radius, 0, 0, id / 2) != null, "Inner circle failed.");
                Require(sk.CreateCenterLine(0, 0, 0, 0, radius, 0) != null, "Centerline failed.");
                ExitSketch(doc, sk);
                Require(Revolve(doc, theta, false, false, 0, 0) != null, "FeatureRevolve2 (ring) returned null.");
                break;
            case "disc_cut":
                sk = StartSketch(doc, FrontPlane);
                Require(sk.CreateCircleByRadius(radius, 0, 0, od / 2) != null, "Outer circle failed.");
                Require(sk.CreateCenterLine(0, 0, 0, 0, radius, 0) != null, "Centerline failed.");
                ExitSketch(doc, sk);
                Require(Revolve(doc, theta, false, false, 0, 0) != null, "FeatureRevolve2 (disc) returned null.");
                sk = StartSketch(doc, FrontPlane);
                Require(sk.CreateCircleByRadius(radius, 0, 0, id / 2) != null, "Inner circle failed.");
                Require(sk.CreateCenterLine(0, 0, 0, 0, radius, 0) != null, "Centerline failed.");
                ExitSketch(doc, sk);
                Require(Revolve(doc, theta, true, false, 0, 0) != null, "FeatureRevolve2 (cut) returned null.");
                break;
            case "thin_dir0":
            case "thin_dir1":
                sk = StartSketch(doc, FrontPlane);
                Require(sk.CreateCircleByRadius(radius, 0, 0, od / 2) != null, "Outer circle failed.");
                Require(sk.CreateCenterLine(0, 0, 0, 0, radius, 0) != null, "Centerline failed.");
                ExitSketch(doc, sk);
                Require(Revolve(doc, theta, false, true, (od - id) / 2, strategy == "thin_dir1" ? 1 : 0) != null,
                    "FeatureRevolve2 (thin) returned null.");
                break;
            default:
                throw new ArgumentException("Unknown elbow strategy: " + strategy);
        }
    }

    private object CreateElbow(string path, Dictionary<string, object> args)
    {
        double od = Units.InToM(Positive(args, "od_in"));
        double id = Units.InToM(Positive(args, "id_in"));
        double radius = Units.InToM(Positive(args, "radio_al_eje_in"));
        double angle = Positive(args, "angulo_deg");
        Require(angle <= 180, "angulo_deg must be <= 180.");
        double theta = Units.DegToRad(angle);
        double rho = args.ContainsKey("material_density_kg_m3") ? Positive(args, "material_density_kg_m3") : 7850;
        Require(id < od && radius > od / 2, "Require id < od and radius > od/2.");
        string name = OptText(args, "name");
        string requested = OptText(args, "strategy") ?? "auto";
        Require(requested == "auto" || ElbowStrategies.Contains(requested), "Unknown strategy.");
        double expectedVolume = Math.PI / 4 * (od * od - id * id) * radius * theta;
        var attempts = new List<object>();
        foreach (string strategy in ElbowStrategies)
        {
            if (requested != "auto" && requested != strategy) continue;
            ModelDoc2 doc = null;
            var timer = Stopwatch.StartNew();
            try
            {
                TraceCad("elbow", "new_document/" + strategy, path);
                doc = NewDocument(path, swDocumentTypes_e.swDocPART);
                TraceCad("elbow", "build/" + strategy, path);
                BuildElbow(doc, strategy, od, id, radius, theta);
                double density = SetDensity(doc, rho);
                Rebuild(doc);
                var geometry = Mass(doc);
                Require(Math.Abs(geometry.volume_m3 - expectedVolume) <= expectedVolume * 0.02,
                    "Volume " + geometry.volume_m3 + " differs from analytic " + expectedVolume + ".");
                if (name != null) SetNameProperty(doc, name);
                ApplyCommon(doc, args, new List<string>());
                var ports = Ports(doc, geometry.center_of_mass_m);
                Require(ports.Count == 2, "Expected 2 planar end faces, found " + ports.Count);
                double[] n1 = ports[0].normal, n2 = ports[1].normal;
                double dot = n1[0] * n2[0] + n1[1] * n2[1] + n1[2] * n2[2];
                double bend = 180.0 - Units.RadToDeg(Math.Acos(Math.Max(-1, Math.Min(1, dot))));
                doc.ViewZoomtofit2();
                var save = SaveNew(doc, path);
                attempts.Add(new { strategy, ok = true, seconds = timer.Elapsed.TotalSeconds });
                return new
                {
                    strategy, attempts, save, geometry,
                    density_set_kg_m3 = density,
                    expected = new { volume_m3 = expectedVolume, mass_kg = expectedVolume * rho, angle_deg = angle },
                    volume_error_pct = (geometry.volume_m3 / expectedVolume - 1) * 100,
                    bend_angle_from_end_normals_deg = bend,
                    mass_lb = Units.KgToLb(geometry.mass_kg),
                    bbox_in = geometry.extents_m.Select(Units.MToIn).ToArray(),
                    ports
                };
            }
            catch (Exception e)
            {
                attempts.Add(new { strategy, ok = false, error = e.Message, seconds = timer.Elapsed.TotalSeconds });
                AbortCreation(doc, path);
            }
        }
        throw new InvalidOperationException("All elbow strategies failed: " +
            new System.Web.Script.Serialization.JavaScriptSerializer().Serialize(attempts));
    }

    public sealed class Port
    {
        public double[] center { get; set; }
        public double[] normal { get; set; }
        public double[] center_in { get; set; }
    }

    // Caras planas extremas (centro y normal saliente respecto al centro de masa) en coordenadas de la pieza.
    private static List<Port> Ports(ModelDoc2 doc, double[] com)
    {
        var part = doc as IPartDoc;
        Require(part != null, "Ports require a part.");
        var bodies = part.GetBodies2((int)swBodyType_e.swSolidBody, false) as object[];
        Require(bodies != null && bodies.Length > 0, "No solid body.");
        var list = new List<Port>();
        var faces = ((IBody2)bodies[0]).GetFaces() as object[];
        Require(faces != null, "Body has no faces.");
        foreach (IFace2 face in faces.Cast<IFace2>())
        {
            var surface = face.GetSurface() as ISurface;
            if (surface == null || !surface.IsPlane()) continue;
            var plane = surface.PlaneParams as double[];
            var box = face.GetBox() as double[];
            Require(plane != null && plane.Length >= 3 && box != null && box.Length >= 6, "Planar face data unavailable.");
            var center = new[] { (box[0] + box[3]) / 2, (box[1] + box[4]) / 2, (box[2] + box[5]) / 2 };
            double[] n = plane.Take(3).ToArray();
            double len = Math.Sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
            n = n.Select(v => v / len).ToArray();
            double side = n[0] * (center[0] - com[0]) + n[1] * (center[1] - com[1]) + n[2] * (center[2] - com[2]);
            if (side < 0) n = n.Select(v => -v).ToArray();
            list.Add(new Port { center = center, normal = n, center_in = center.Select(Units.MToIn).ToArray() });
        }
        return list;
    }

    // Cylindrical faces (origin point on the axis, axis, radius) of a part, in assembly coordinates (used for nozzle holes of equipment).
    private static List<object> CylFaces(ModelDoc2 model, IMathUtility math, MathTransform t)
    {
        var rows = new List<object>();
        var part = model as IPartDoc;
        var bodies = part == null ? null : part.GetBodies2((int)swBodyType_e.swSolidBody, false) as object[];
        if (bodies == null || bodies.Length == 0) return rows;
        var faces = ((IBody2)bodies[0]).GetFaces() as object[];
        if (faces == null) return rows;
        foreach (IFace2 face in faces.Cast<IFace2>())
        {
            var surface = face.GetSurface() as ISurface;
            if (surface == null || !surface.IsCylinder()) continue;
            var p = surface.CylinderParams as double[];
            if (p == null || p.Length < 7) continue;
            var origin = (IMathPoint)math.CreatePoint(new[] { p[0], p[1], p[2] });
            var axis = (IMathVector)math.CreateVector(new[] { p[3], p[4], p[5] });
            rows.Add(new
            {
                origin_m = (double[])((IMathPoint)origin.MultiplyTransform(t)).ArrayData,
                axis = (double[])((IMathVector)axis.MultiplyTransform(t)).ArrayData,
                radius_m = p[6]
            });
        }
        return rows;
    }

    private object ComponentBoxes(ModelDoc2 doc)
    {
        var assembly = doc as IAssemblyDoc;
        Require(assembly != null, "Component boxes require an assembly.");
        var math = (IMathUtility)app.GetMathUtility();
        var components = assembly.GetComponents(true) as object[] ?? new object[0];
        var rows = new List<object>();
        double[] total = null;
        foreach (IComponent2 component in components.Cast<IComponent2>())
        {
            string error = null;
            double[] box = null, exact = null, transform = null, zAxis = null, localMin = null, localMax = null;
            var cylFaces = new List<object>();
            double mass = 0, volume = 0;
            List<object> ports = new List<object>();
            try
            {
                MathTransform t = component.Transform2;
                transform = t.ArrayData as double[];
                box = component.GetBox(false, false) as double[];
                var vz = (IMathVector)math.CreateVector(new double[] { 0, 0, 1 });
                zAxis = (double[])((IMathVector)vz.MultiplyTransform(t)).ArrayData;
                var model = component.GetModelDoc2() as ModelDoc2;
                if (model != null && model.GetType() == (int)swDocumentTypes_e.swDocPART)
                {
                    var m = Mass(model);
                    mass = m.mass_kg; volume = m.volume_m3;
                    localMin = m.minimum_m; localMax = m.maximum_m;
                    if (component.GetPathName().IndexOf("EQ_", StringComparison.OrdinalIgnoreCase) >= 0) cylFaces = CylFaces(model, math, t);
                    var corners = new List<double[]>();
                    foreach (double x in new[] { m.minimum_m[0], m.maximum_m[0] })
                        foreach (double y in new[] { m.minimum_m[1], m.maximum_m[1] })
                            foreach (double z in new[] { m.minimum_m[2], m.maximum_m[2] })
                            {
                                var p = (IMathPoint)math.CreatePoint(new[] { x, y, z });
                                corners.Add((double[])((IMathPoint)p.MultiplyTransform(t)).ArrayData);
                            }
                    exact = new[]
                    {
                        corners.Min(c => c[0]), corners.Min(c => c[1]), corners.Min(c => c[2]),
                        corners.Max(c => c[0]), corners.Max(c => c[1]), corners.Max(c => c[2])
                    };
                    foreach (Port port in Ports(model, m.center_of_mass_m))
                    {
                        var pc = (IMathPoint)math.CreatePoint(port.center);
                        var pn = (IMathVector)math.CreateVector(port.normal);
                        ports.Add(new
                        {
                            center_m = (double[])((IMathPoint)pc.MultiplyTransform(t)).ArrayData,
                            normal = (double[])((IMathVector)pn.MultiplyTransform(t)).ArrayData
                        });
                    }
                }
            }
            catch (Exception e) { error = e.Message; }
            if (exact != null)
                total = total == null ? exact : new[]
                {
                    Math.Min(total[0], exact[0]), Math.Min(total[1], exact[1]), Math.Min(total[2], exact[2]),
                    Math.Max(total[3], exact[3]), Math.Max(total[4], exact[4]), Math.Max(total[5], exact[5])
                };
            rows.Add(new
            {
                name = component.Name2, reference = component.ComponentReference, path = component.GetPathName(), transform,
                local_min_m = localMin, local_max_m = localMax, cyl_faces_in_assembly = cylFaces,
                local_z_axis_in_assembly = zAxis,
                swGetBox_m = box,
                bbox_from_local_extents_m = exact,
                mass_kg = mass, volume_m3 = volume, ports_in_assembly = ports, error
            });
        }
        return new { components = rows, assembly_bbox_m = total };
    }
}
