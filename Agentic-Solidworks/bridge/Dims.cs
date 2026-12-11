using System;
using System.Collections;
using System.Collections.Generic;
using System.Linq;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

// P3 (2026-11-18): cotas nativas en planos.
internal sealed partial class Cad
{
    // drawing.insert_model_dimensions {path, sheet, view?: nombre de vista | all_views: bool, types: [dimensions|notes|axes|datums|cthreads] , marked_for_drawing: bool, duplicates: bool}
    private object InsertModelDimensions(ModelDoc2 doc, Dictionary<string, object> args)
    {
        var drawing = DrawingOf(doc);
        var sheet = ActivateByName(doc, Text(args, "sheet"));
        DrawingMm(doc, args);
        int types = 0;
        object raw;
        if (args.TryGetValue("types", out raw) && raw is IList)
            foreach (object t in (IList)raw)
                switch (Convert.ToString(t).ToLowerInvariant())
                {
                    case "dimensions": types |= (int)swInsertAnnotation_e.swInsertDimensions; break;
                    case "dimensions_marked": types |= (int)swInsertAnnotation_e.swInsertDimensionsMarkedForDrawing; break;
                    case "dimensions_not_marked": types |= (int)swInsertAnnotation_e.swInsertDimensionsNotMarkedForDrawing; break;
                    case "notes": types |= (int)swInsertAnnotation_e.swInsertNotes; break;
                    case "axes": types |= (int)swInsertAnnotation_e.swInsertAxes; break;
                    case "datums": types |= (int)swInsertAnnotation_e.swInsertDatums; break;
                    case "cthreads": types |= (int)swInsertAnnotation_e.swInsertCThreads; break;
                    case "holes": types |= (int)swInsertAnnotation_e.swInsertHoleWizardProfileDimensions | (int)swInsertAnnotation_e.swInsertHoleWizardLocationDimensions; break;
                    default: throw new ArgumentException("Unknown annotation type " + t);
                }
        if (types == 0) types = (int)swInsertAnnotation_e.swInsertDimensions;
        bool all = !args.ContainsKey("view");
        doc.ClearSelection2(true);
        string viewName = OptText(args, "view");
        if (!all)
        {
            Require(doc.Extension.SelectByID2(viewName, "DRAWINGVIEW", 0, 0, 0, false, 0, null, 0), "Drawing view not found: " + viewName);
        }
        bool dups = args.ContainsKey("duplicates") && Convert.ToBoolean(args["duplicates"]);
        object res = drawing.InsertModelAnnotations3(0, types, all, dups, false, false);
        int inserted = res is Array ? ((Array)res).Length : 0;
        bool ok = res is Array ? inserted > 0 : (res is bool && (bool)res);
        doc.ClearSelection2(true);
        doc.EditRebuild3();
        return new { ok, inserted, sheet = sheet.GetName(), types, counts = ViewDimCounts(drawing) };
    }

    // Pone el plano en mm (MMGS) con `decimals` decimales. Por defecto en los dos ops de cotas (units_mm=false para dejarlo igual).
    private static void DrawingMm(ModelDoc2 doc, Dictionary<string, object> args)
    {
        if (args.ContainsKey("units_mm") && !Convert.ToBoolean(args["units_mm"])) return;
        doc.Extension.SetUserPreferenceInteger((int)swUserPreferenceIntegerValue_e.swUnitsLinear, 0, (int)swLengthUnit_e.swMM);
        doc.Extension.SetUserPreferenceInteger((int)swUserPreferenceIntegerValue_e.swUnitsLinearDecimalPlaces, 0, args.ContainsKey("decimals") ? Convert.ToInt32(args["decimals"]) : 1);
    }

    private static IView FindView(IDrawingDoc drawing, string name)
    {
        var views = drawing.GetViews() as object[];
        if (views != null)
            foreach (object sv in views)
            {
                var vs = sv as object[];
                if (vs == null) continue;
                foreach (IView v in vs.Cast<IView>()) if (string.Equals(v.GetName2(), name, StringComparison.OrdinalIgnoreCase)) return v;
            }
        throw new InvalidOperationException("Drawing view not found: " + name);
    }

    private static List<IEdge> VisibleEdges(IView view)
    {
        var raw = view.GetVisibleEntities2(null, (int)swViewEntityType_e.swViewEntityType_Edge) as object[];
        return raw == null ? new List<IEdge>() : raw.Cast<IEdge>().ToList();
    }

    // drawing.list_view_edges {path, sheet, view}: aristas visibles de una vista (indice, tipo, longitud/radio en mm del modelo, punto medio en mm del modelo).
    private object ListViewEdges(ModelDoc2 doc, Dictionary<string, object> args)
    {
        var drawing = DrawingOf(doc);
        ActivateByName(doc, Text(args, "sheet"));
        var view = FindView(drawing, Text(args, "view"));
        var edges = VisibleEdges(view);
        string only = OptText(args, "only");
        var rows = new List<object>();
        for (int i = 0; i < edges.Count; i++)
        {
            try
            {
                ICurve c = (ICurve)edges[i].GetCurve();
                if (only == "circle" && !c.IsCircle()) continue;
                var cp = (double[])edges[i].GetCurveParams2();
                double len = c.GetLength3(cp[6], cp[7]);
                double[] mid = (double[])c.Evaluate2((cp[6] + cp[7]) / 2, 0);
                string kind = c.IsCircle() ? "circle" : c.IsLine() ? "line" : "other";
                double radius = 0;
                if (c.IsCircle()) radius = ((double[])c.CircleParams)[6];
                double[] e0 = (double[])c.Evaluate2(cp[6], 0), e1 = (double[])c.Evaluate2(cp[7], 0);
                double[] cen = c.IsCircle() ? (double[])c.CircleParams : null;
                rows.Add(new { index = i, kind, p0_mm = new[] { Math.Round(e0[0] * 1000, 3), Math.Round(e0[1] * 1000, 3), Math.Round(e0[2] * 1000, 3) }, p1_mm = new[] { Math.Round(e1[0] * 1000, 3), Math.Round(e1[1] * 1000, 3), Math.Round(e1[2] * 1000, 3) }, center_mm = cen == null ? null : new[] { Math.Round(cen[0] * 1000, 3), Math.Round(cen[1] * 1000, 3), Math.Round(cen[2] * 1000, 3) }, length_mm = Math.Round(len * 1000, 3), radius_mm = Math.Round(radius * 1000, 3), mid_mm = new[] { Math.Round(mid[0] * 1000, 2), Math.Round(mid[1] * 1000, 2), Math.Round(mid[2] * 1000, 2) } });
            }
            catch (Exception e) { rows.Add(new { index = i, kind = "error", error = e.Message }); }
        }
        return new { view = view.GetName2(), count = edges.Count, edges = rows };
    }

    private static object ViewDimCounts(IDrawingDoc drawing)
    {
        var rows = new List<object>();
        var views = drawing.GetViews() as object[];
        if (views == null) return rows;
        foreach (object sv in views)
        {
            var vs = sv as object[];
            if (vs == null) continue;
            foreach (IView v in vs.Cast<IView>())
            {
                int n = 0;
                try { n = v.GetDisplayDimensionCount(); } catch { }
                var texts = new List<string>();
                var dd = v.GetFirstDisplayDimension5() as DisplayDimension;
                while (dd != null && texts.Count < 40)
                {
                    try { var d = (Dimension)dd.GetDimension2(0); texts.Add(d.FullName + "=" + Math.Round(d.Value, 3)); } catch { }
                    dd = dd.GetNext3() as DisplayDimension;
                }
                rows.Add(new { view = v.GetName2(), dimension_count = n, dimensions = texts });
            }
        }
        return rows;
    }

    // drawing.add_dimension {path, sheet, view?, points: [[x_in,y_in],...] (1 o 2 aristas en coordenadas de hoja), place: [x_in,y_in]}
    private object AddDimension(ModelDoc2 doc, Dictionary<string, object> args)
    {
        DrawingOf(doc);
        ActivateByName(doc, Text(args, "sheet"));
        DrawingMm(doc, args);
        if (args.ContainsKey("edges"))
        {
            var idxs = ((IList)args["edges"]).Cast<object>().Select(Convert.ToInt32).ToArray();
            Require(idxs.Length == 1 || idxs.Length == 2, "edges: 1 or 2 edge indices (drawing.list_view_edges).");
            var pl = ((IList)args["place"]).Cast<object>().Select(Convert.ToDouble).ToArray();
            string vn = Text(args, "view");
            IView vw = FindView((IDrawingDoc)doc, vn);
            var edgesAll = VisibleEdges(vw);
            doc.ClearSelection2(true);
            SelectData sd = ((ISelectionMgr)doc.SelectionManager).CreateSelectData();
            for (int i = 0; i < idxs.Length; i++)
            {
                Require(idxs[i] >= 0 && idxs[i] < edgesAll.Count, "edge index out of range 0.." + (edgesAll.Count - 1));
                Require(((IEntity)edgesAll[idxs[i]]).Select4(i > 0, sd), "Could not select edge " + idxs[i]);
            }
            object dd2 = doc.AddDimension2(Units.InToM(pl[0]), Units.InToM(pl[1]), 0);
            doc.ClearSelection2(true);
            Require(dd2 != null, "AddDimension2 returned null.");
            var disp2 = (DisplayDimension)dd2;
            var dim2 = (Dimension)disp2.GetDimension2(0);
            return new { name = dim2.FullName, value = Math.Round(dim2.Value, 4) };
        }
        var pts = ((IList)args["points"]).Cast<IList>().Select(p => new[] { Convert.ToDouble(p[0]), Convert.ToDouble(p[1]) }).ToArray();
        var place = ((IList)args["place"]).Cast<object>().Select(Convert.ToDouble).ToArray();
        Require(pts.Length == 1 || pts.Length == 2, "points: 1 or 2 edge picks.");
        string viewName = OptText(args, "view");
        doc.ClearSelection2(true);
        if (viewName != null) Require(doc.Extension.SelectByID2(viewName, "DRAWINGVIEW", 0, 0, 0, false, 0, null, 0), "View not found: " + viewName);
        if (viewName != null) { ((IDrawingDoc)doc).ActivateView(viewName); doc.ClearSelection2(true); }
        for (int i = 0; i < pts.Length; i++)
            Require(doc.Extension.SelectByID2("", "EDGE", Units.InToM(pts[i][0]), Units.InToM(pts[i][1]), 0, i > 0, 0, null, 0), "No edge at pick " + i + " (" + pts[i][0] + "," + pts[i][1] + " in).");
        object dd = doc.AddDimension2(Units.InToM(place[0]), Units.InToM(place[1]), 0);
        doc.ClearSelection2(true);
        Require(dd != null, "AddDimension2 returned null.");
        var disp = (DisplayDimension)dd;
        var dim = (Dimension)disp.GetDimension2(0);
        return new { name = dim.FullName, value = Math.Round(dim.Value, 4) };
    }
}
