using System;
using System.Collections.Generic;
using System.Linq;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

// v3.5 (2026-12-02): apariencia y luces. SolidWorks muestra los colores importados de STEP a ~0.4 de su valor (difuso/ambiente por defecto).
//  appearance.inspect {path}                         -> luces del documento y apariencias de cuerpos (pieza) o componentes (ensamble).
//  appearance.set {path, ambient, diffuse, specular, shininess, transparency, emission, target:"bodies"|"components", rgb_scale?, only?:[nombre...]}
//        pieza: cada cuerpo conserva su RGB y recibe esos coeficientes. Ensamble (target components): cada cuerpo de cada componente recibe el override en contexto de ensamble.
//  appearance.light {path, index, values:[...]}      -> LightSourcePropertyValues del indice dado.
internal sealed partial class Cad
{
    private static double Coef(Dictionary<string, object> args, string k, double d)
    {
        return args.ContainsKey(k) ? Convert.ToDouble(args[k]) : d;
    }

    private static double[] Nine(double[] rgb, Dictionary<string, object> args, double[] prev)
    {
        return new double[] { rgb[0], rgb[1], rgb[2], Coef(args, "ambient", 1), Coef(args, "diffuse", 1), Coef(args, "specular", 0), Coef(args, "shininess", 0.3), Coef(args, "transparency", 0), Coef(args, "emission", 0) };
    }

    private static string Arr(object o)
    {
        var d = o as double[];
        return d == null ? "null" : "[" + string.Join(",", d.Select(x => x.ToString("0.###", System.Globalization.CultureInfo.InvariantCulture))) + "]";
    }

    private object Appearance(ModelDoc2 doc, string operation, Dictionary<string, object> args)
    {
        var info = new List<string>();
        if (operation == "appearance.faces") return AppearanceFaces(doc, args);
        if (operation == "appearance.toggle") return AppearanceToggle(doc, args);
        if (operation == "appearance.light")
        {
            int idx = Convert.ToInt32(args["index"]);
            var vals = ((System.Collections.IList)args["values"]).Cast<object>().Select(Convert.ToDouble).ToArray();
            doc.set_LightSourcePropertyValues(idx, vals);
            doc.GraphicsRedraw2();
            return new { index = idx, now = Arr(doc.get_LightSourcePropertyValues(idx)) };
        }
        var lights = new List<object>();
        int nl = doc.GetLightSourceCount();
        for (int i = 0; i < nl; i++)
        {
            string nm = null; try { nm = doc.get_LightSourceUserName(i); } catch { }
            lights.Add(new { index = i, name = nm, values = Arr(doc.get_LightSourcePropertyValues(i)) });
        }
        var rows = new List<object>();
        string target = args.ContainsKey("target") ? Convert.ToString(args["target"]) : "bodies";
        var only = args.ContainsKey("only") ? new HashSet<string>(((System.Collections.IList)args["only"]).Cast<object>().Select(Convert.ToString)) : null;
        bool set = operation == "appearance.set";
        int changed = 0;
        if (doc is IPartDoc && target == "bodies")
        {
            var bodies = ((IPartDoc)doc).GetBodies2((int)swBodyType_e.swAllBodies, false) as object[];
            if (bodies != null)
                foreach (IBody2 b in bodies.Cast<IBody2>())
                {
                    double[] mp = null; try { mp = b.MaterialPropertyValues as double[]; } catch { }
                    bool has = false; try { has = b.HasMaterialPropertyValues(); } catch { }
                    rows.Add(new { body = b.Name, has, mp = Arr(mp) });
                    if (set && mp != null && mp.Length >= 3)
                    {
                        b.MaterialPropertyValues = Nine(new[] { mp[0], mp[1], mp[2] }, args, null);
                        changed++;
                    }
                    else if (set) { /* cuerpo sin apariencia propia: hereda del documento */ }
                }
        }
        else if (doc is IAssemblyDoc && target == "components")
        {
            foreach (IComponent2 c in ((object[])((IAssemblyDoc)doc).GetComponents(true)).Cast<IComponent2>())
            {
                string nm = c.Name2;
                if (only != null && !only.Contains(nm)) continue;
                var bodyRows = new List<string>();
                object ids = null;
                object bodiesRaw = null;
                try { bodiesRaw = c.GetBodies3((int)swBodyType_e.swSolidBody, out ids); } catch { }
                var bodies = bodiesRaw as object[];
                if (bodies != null)
                    foreach (IBody2 b in bodies.Cast<IBody2>())
                    {
                        double[] mp = null; try { mp = b.MaterialPropertyValues as double[]; } catch { }
                        bodyRows.Add(b.Name + ":" + Arr(mp));
                        if (set && mp != null && mp.Length >= 3)
                        {
                            try { b.MaterialPropertyValues = Nine(new[] { mp[0], mp[1], mp[2] }, args, null); changed++; }
                            catch (Exception e) { bodyRows.Add("ERR " + e.Message); }
                        }
                    }
                rows.Add(new { component = nm, bodies = bodyRows });
            }
        }
        if (set) { doc.GraphicsRedraw2(); }
        return new { path = doc.GetPathName(), lights, rows, changed };
    }

    // appearance.faces {path, component, from:[r,g,b 0..1], tol, to:[r,g,b 0..1]?, ambient.. (coef. opcionales)}: sin "to" lista los colores distintos de las caras del componente;
    // con "to" aplica en contexto de ensamble (no toca el archivo de la pieza) el nuevo RGB a las caras cuyo color esta a menos de tol de "from".
    private object AppearanceFaces(ModelDoc2 doc, Dictionary<string, object> args)
    {
        string want = Convert.ToString(args["component"]);
        var hist = new Dictionary<string, int>();
        int changed = 0, faces = 0;
        double[] from = Numbers(args, "from", 3), to = Numbers(args, "to", 3), xr = Numbers(args, "xr", 2);
        string err = null;
        double tol = args.ContainsKey("tol") ? Convert.ToDouble(args["tol"]) : 0.04;
        foreach (IComponent2 c in ((object[])((IAssemblyDoc)doc).GetComponents(true)).Cast<IComponent2>())
        {
            if (!c.Name2.StartsWith(want)) continue;
            object ids = null;
            var bodies = c.GetBodies3((int)swBodyType_e.swSolidBody, out ids) as object[];
            if (bodies == null) continue;
            foreach (IBody2 b in bodies.Cast<IBody2>())
            {
                var fs = b.GetFaces() as object[];
                if (fs == null) continue;
                foreach (IFace2 f in fs.Cast<IFace2>())
                {
                    faces++;
                    if (xr != null && to != null)
                    {
                        double[] bx = f.GetBox() as double[];
                        if (bx != null && bx[0] >= xr[0] * 1e-3 - 5e-5 && bx[3] <= xr[1] * 1e-3 + 5e-5)
                        {
                            try { f.MaterialPropertyValues = Nine(to, args, null); changed++; } catch (Exception e) { err = e.Message; }
                        }
                        continue;
                    }
                    double[] mp = null; try { mp = f.MaterialPropertyValues as double[]; } catch { }
                    if (mp == null || mp.Length < 3) continue;
                    string key = mp[0].ToString("0.00") + "," + mp[1].ToString("0.00") + "," + mp[2].ToString("0.00");
                    int n; hist.TryGetValue(key, out n); hist[key] = n + 1;
                    if (to != null && from != null && Math.Abs(mp[0] - from[0]) < tol && Math.Abs(mp[1] - from[1]) < tol && Math.Abs(mp[2] - from[2]) < tol)
                    {
                        try { f.MaterialPropertyValues = Nine(to, args, mp); changed++; } catch { }
                    }
                }
            }
        }
        if (to != null) doc.GraphicsRedraw2();
        return new { component = want, faces, changed, err, colors = hist.OrderByDescending(k => k.Value).Take(40).Select(k => k.Key + " x" + k.Value).ToArray() };
    }

    // appearance.toggle {path, names:{"swDisplayShadowsInShadedMode":false, ...}}: preferencias booleanas de la aplicacion (por nombre de swUserPreferenceToggle_e); devuelve el valor previo.
    private object AppearanceToggle(ModelDoc2 doc, Dictionary<string, object> args)
    {
        var res = new Dictionary<string, object>();
        var names = args["names"] as Dictionary<string, object>;
        foreach (var kv in names)
        {
            swUserPreferenceToggle_e t = (swUserPreferenceToggle_e)Enum.Parse(typeof(swUserPreferenceToggle_e), kv.Key);
            bool prev = app.GetUserPreferenceToggle((int)t);
            app.SetUserPreferenceToggle((int)t, Convert.ToBoolean(kv.Value)); bool ok = true;
            res[kv.Key] = new { previo = prev, ok };
        }
        doc.GraphicsRedraw2();
        return res;
    }
}
