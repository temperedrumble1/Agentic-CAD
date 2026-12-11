using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

// Diagrama R1 (OT-SW-06..09): hojas de dibujo, primitivas de croquis de hoja en lote, notas, vistas de modelo, lectura de conteos, PNG por hoja.
// Entradas en pulgadas (hoja a escala 1:1); toda conversion pasa por Units.
internal sealed partial class Cad
{
    private static double[] Row(object item, int count, string what)
    {
        var list = item as IList;
        Require(list != null && list.Count >= count, what + " entries must be arrays of at least " + count + " numbers.");
        var v = new double[list.Count];
        for (int i = 0; i < list.Count; i++)
        {
            object x = list[i];
            Require(x is int || x is long || x is decimal || x is double || x is float, what + " must be numeric.");
            v[i] = Convert.ToDouble(x);
            Require(!double.IsNaN(v[i]) && !double.IsInfinity(v[i]), what + " must be finite.");
        }
        return v;
    }

    private IDrawingDoc DrawingOf(ModelDoc2 doc)
    {
        var drawing = doc as IDrawingDoc;
        Require(drawing != null, "Document is not a drawing.");
        return drawing;
    }

    private Sheet ActivateByName(ModelDoc2 doc, string name)
    {
        var drawing = DrawingOf(doc);
        Require(drawing.ActivateSheet(name), "Could not activate sheet: " + name);
        var sheet = drawing.IGetCurrentSheet();
        Require(sheet != null && sheet.GetName() == name, "Active sheet differs from the requested one: " + name);
        return sheet;
    }

    // ---- drawing.new {path, width_in, height_in, sheet_name}
    private object NewDrawingSheeted(string path, Dictionary<string, object> args)
    {
        double w = Units.InToM(Positive(args, "width_in")), h = Units.InToM(Positive(args, "height_in"));
        string name = OptText(args, "sheet_name") ?? "Hoja1";
        ModelDoc2 doc = null;
        try
        {
            doc = NewDocument(path, swDocumentTypes_e.swDocDRAWING);
            var drawing = (IDrawingDoc)doc;
            Sheet sheet = drawing.IGetCurrentSheet();
            Require(drawing.SetupSheet6(sheet.GetName(), (int)swDwgPaperSizes_e.swDwgPapersUserDefined,
                (int)swDwgTemplates_e.swDwgTemplateNone, 1, 1, true, "", w, h, "", true, 0.01, 0.01, 0.01, 0.01, 2, 3), "SetupSheet6 failed.");
            doc.Extension.SetUserPreferenceInteger((int)swUserPreferenceIntegerValue_e.swUnitSystem, 0, (int)swUnitSystem_e.swUnitSystem_IPS);
            sheet = drawing.IGetCurrentSheet();
            sheet.SetName(name);
            double rw = 0, rh = 0;
            sheet.GetSize(ref rw, ref rh);
            Require(Math.Abs(rw - w) < 1e-6 && Math.Abs(rh - h) < 1e-6, "Sheet size read back differs: " + rw + " x " + rh);
            return new { save = SaveNew(doc, path), sheet = sheet.GetName(), width_in = Units.MToIn(rw), height_in = Units.MToIn(rh), scale = SheetScale(sheet) };
        }
        catch { AbortCreation(doc, path); throw; }
    }

    // ---- drawing.add_sheet {path, sheet_name, width_in, height_in}
    private object AddSheet(ModelDoc2 doc, Dictionary<string, object> args)
    {
        var drawing = DrawingOf(doc);
        string name = Text(args, "sheet_name");
        double w = Units.InToM(Positive(args, "width_in")), h = Units.InToM(Positive(args, "height_in"));
        Require(drawing.NewSheet4(name, (int)swDwgPaperSizes_e.swDwgPapersUserDefined, (int)swDwgTemplates_e.swDwgTemplateNone, 1, 1, true, "", w, h, "",
            0.01, 0.01, 0.01, 0.01, 2, 3), "NewSheet4 failed.");
        var sheet = ActivateByName(doc, name);
        double rw = 0, rh = 0;
        sheet.GetSize(ref rw, ref rh);
        Require(Math.Abs(rw - w) < 1e-6 && Math.Abs(rh - h) < 1e-6, "New sheet size read back differs: " + rw + " x " + rh);
        return new { sheets = ((Array)drawing.GetSheetNames()).Cast<string>().ToArray(), sheet = name, width_in = Units.MToIn(rw), height_in = Units.MToIn(rh) };
    }

    // ---- drawing.delete_sheet {path, sheet}: borra una hoja (con sus croquis y notas) para rehacerla desde cero (2026-11-17, hoja 7 de P2)
    private object DeleteSheetOp(ModelDoc2 doc, Dictionary<string, object> args)
    {
        var drawing = DrawingOf(doc);
        string name = Text(args, "sheet");
        var names = ((Array)drawing.GetSheetNames()).Cast<string>().ToArray();
        Require(names.Contains(name), "No such sheet: " + name);
        Require(names.Length > 1, "Cannot delete the only sheet.");
        string other = names.First(n => n != name);
        Require(drawing.ActivateSheet(other), "Could not activate another sheet.");
        doc.ClearSelection2(true);
        Require(doc.Extension.SelectByID2(name, "SHEET", 0, 0, 0, false, 0, null, 0), "Could not select sheet: " + name);
        bool done = doc.Extension.DeleteSelection2((int)swDeleteSelectionOptions_e.swDelete_Absorbed | (int)swDeleteSelectionOptions_e.swDelete_Children);
        doc.ClearSelection2(true);
        var after = ((Array)drawing.GetSheetNames()).Cast<string>().ToArray();
        Require(!after.Contains(name), "Sheet still present after delete (DeleteSelection2=" + done + ")");
        return new { deleted = name, sheets = after };
    }

    // ---- drawing.draw {path, sheet, groups:[{w: 0|1|2|null, style: int|null, lines:[[x1,y1,x2,y2]], circles:[[cx,cy,r]], arcs:[[cx,cy,x1,y1,x2,y2,dir]]}]}
    private object DrawBatch(ModelDoc2 doc, Dictionary<string, object> args)
    {
        var sheet = ActivateByName(doc, Text(args, "sheet"));
        double sw = 0, sh = 0;
        sheet.GetSize(ref sw, ref sh);
        double scale = SheetScale(sheet);
        // Las coordenadas de croquis de hoja se dan en pulgadas de papel y se dividen por la escala de hoja (SOLIDWORKS las escala al papel).
        double inv = 1.0 / scale;
        var sketchMgr = doc.SketchManager;
        int nLine = 0, nCircle = 0, nArc = 0, nStyled = 0;
        doc.ClearSelection2(true);
        sketchMgr.InsertSketch(true);
        sketchMgr.AddToDB = true;
        try
        {
            foreach (var g in Rows(args, "groups"))
            {
                object wRaw, sRaw, cRaw;
                int? color = g.TryGetValue("color", out cRaw) && cRaw != null ? (int?)Convert.ToInt32(cRaw) : null;
                int? weight = g.TryGetValue("w", out wRaw) && wRaw != null ? (int?)Convert.ToInt32(wRaw) : null;
                int? style = g.TryGetValue("style", out sRaw) && sRaw != null ? (int?)Convert.ToInt32(sRaw) : null;
                Action<ISketchSegment, string> finish = (seg, what) =>
                {
                    Require(seg != null, what + " creation returned null.");
                    if (weight.HasValue) { seg.Width = weight.Value; nStyled++; }
                    if (style.HasValue) seg.Style = style.Value;
                    if (color.HasValue) seg.Color = color.Value;
                };
                object raw;
                if (g.TryGetValue("lines", out raw))
                    foreach (object item in (IList)raw)
                    {
                        var v = Row(item, 4, "lines");
                        Require(InSheet(Units.InToM(v[0]), Units.InToM(v[1]), sw, sh) && InSheet(Units.InToM(v[2]), Units.InToM(v[3]), sw, sh), "Line outside the sheet: " + string.Join(",", v));
                        finish(sketchMgr.CreateLine(Units.InToM(v[0]) * inv, Units.InToM(v[1]) * inv, 0, Units.InToM(v[2]) * inv, Units.InToM(v[3]) * inv, 0), "Line");
                        nLine++;
                    }
                if (g.TryGetValue("circles", out raw))
                    foreach (object item in (IList)raw)
                    {
                        var v = Row(item, 3, "circles");
                        Require(v[2] > 0 && InSheet(Units.InToM(v[0] - v[2]), Units.InToM(v[1] - v[2]), sw, sh) && InSheet(Units.InToM(v[0] + v[2]), Units.InToM(v[1] + v[2]), sw, sh), "Circle outside the sheet: " + string.Join(",", v));
                        finish(sketchMgr.CreateCircleByRadius(Units.InToM(v[0]) * inv, Units.InToM(v[1]) * inv, 0, Units.InToM(v[2]) * inv), "Circle");
                        nCircle++;
                    }
                if (g.TryGetValue("arcs", out raw))
                    foreach (object item in (IList)raw)
                    {
                        var v = Row(item, 7, "arcs");
                        finish(sketchMgr.CreateArc(Units.InToM(v[0]) * inv, Units.InToM(v[1]) * inv, 0, Units.InToM(v[2]) * inv, Units.InToM(v[3]) * inv, 0,
                            Units.InToM(v[4]) * inv, Units.InToM(v[5]) * inv, 0, (short)v[6]), "Arc");
                        nArc++;
                    }
            }
        }
        finally
        {
            sketchMgr.AddToDB = false;
            sketchMgr.InsertSketch(true);
        }
        return new { sheet = sheet.GetName(), sheet_scale = scale, lines = nLine, circles = nCircle, arcs = nArc, styled = nStyled };
    }

    // ---- drawing.notes {path, sheet, notes:[{text,x,y,h,ang,just,bold}]}  (x,y,h en pulgadas, ang en grados; just: l|c|r)
    private object NotesBatch(ModelDoc2 doc, Dictionary<string, object> args)
    {
        var sheet = ActivateByName(doc, Text(args, "sheet"));
        double sw = 0, sh = 0;
        sheet.GetSize(ref sw, ref sh);
        doc.ClearSelection2(true);
        int n = 0;
        double minHeight = double.MaxValue;
        string font = OptText(args, "font") ?? "Arial";
        foreach (var spec in Rows(args, "notes"))
        {
            string text = Text(spec, "text");
            double x = Units.InToM(Number(spec, "x")), y = Units.InToM(Number(spec, "y"));
            double h = spec.ContainsKey("h") ? Number(spec, "h") : 0.12;
            Require(h >= 0.12 - 1e-9, "Text height below 0.12 in: " + text);
            Require(InSheet(x, y, sw, sh), "Note outside the sheet: " + text);
            var note = doc.InsertNote(text) as INote;
            Require(note != null, "InsertNote returned null for: " + text);
            var ann = (IAnnotation)note.GetAnnotation();
            var tf = (ITextFormat)ann.GetTextFormat(0);
            tf.TypeFaceName = font;
            tf.CharHeight = Units.InToM(h);
            if (spec.ContainsKey("bold")) tf.Bold = Convert.ToBoolean(spec["bold"]);
            Require(ann.SetTextFormat(0, false, tf), "SetTextFormat failed for: " + text);
            string just = OptText(spec, "just") ?? "l";
            note.SetTextJustification(just == "c" ? (int)swTextJustification_e.swTextJustificationCenter : just == "r" ? (int)swTextJustification_e.swTextJustificationRight : (int)swTextJustification_e.swTextJustificationLeft);
            if (spec.ContainsKey("ang")) note.Angle = Units.DegToRad(Number(spec, "ang"));
            Require(ann.SetPosition2(x, y, 0), "SetPosition2 failed for: " + text);
            doc.ClearSelection2(true);
            minHeight = Math.Min(minHeight, h);
            n++;
        }
        return new { sheet = sheet.GetName(), notes = n, min_height_in = n == 0 ? 0 : minHeight };
    }

    // ---- drawing.add_model_view {path, sheet, model_path, view: iso|front|top|right, x_in, y_in, scale_num, scale_den, display}
    private object AddModelView(ModelDoc2 doc, Dictionary<string, object> args)
    {
        var drawing = DrawingOf(doc);
        var sheet = ActivateByName(doc, Text(args, "sheet"));
        string model = Local(Text(args, "model_path"));
        ModelDoc2 modelDoc = RequireSavedModel(model, Kind(model));
        string key = (OptText(args, "view") ?? "iso").ToLowerInvariant();
        string[] fragments = key == "iso" ? new[] { "Isom", "Isometric" } : key == "front" ? new[] { "Frontal", "Front" }
            : key == "top" ? new[] { "Superior", "Top" } : key == "right" ? new[] { "Derecha", "Right" } : new[] { key };
        var names = ((Array)modelDoc.GetModelViewNames()).Cast<string>().ToArray();
        string chosen = null;
        foreach (string f in fragments)
        {
            chosen = names.FirstOrDefault(nm => nm.StartsWith("*", StringComparison.Ordinal) && nm.IndexOf(f, StringComparison.OrdinalIgnoreCase) >= 0);
            if (chosen != null) break;
        }
        Require(chosen != null, "No model view for '" + key + "'. Available: " + string.Join(", ", names));
        var view = drawing.CreateDrawViewFromModelView3(modelDoc.GetPathName(), chosen, Units.InToM(Number(args, "x_in")), Units.InToM(Number(args, "y_in")), 0);
        Require(view != null, "CreateDrawViewFromModelView3 failed for " + chosen);
        double a = args.ContainsKey("scale_num") ? Number(args, "scale_num") : 1, b = args.ContainsKey("scale_den") ? Number(args, "scale_den") : 1;
        view.UseSheetScale = 0;
        view.ScaleRatio = new double[] { a, b };
        string display = OptText(args, "display");
        bool displaySet = true;
        string attempts = "";
        if (display == "shaded") displaySet = SetShaded(view, out attempts);
        else if (display == "hidden") displaySet = view.SetDisplayMode3(false, (int)swDisplayMode_e.swHIDDEN, false, true);
        var pos = (double[])view.Position;
        var ol = (double[])view.GetOutline();
        double[] ratio = (double[])view.ScaleRatio;
        return new { sheet = sheet.GetName(), view = view.GetName2(), model_view = chosen, display_set = displaySet, display_attempts = attempts, display_mode_read = view.GetDisplayMode2(), position_in = new[] { Units.MToIn(pos[0]), Units.MToIn(pos[1]) },
            outline_in = ol == null ? null : ol.Select(Units.MToIn).ToArray(), scale = ratio };
    }

    // ---- drawing.insert_picture {path, sheet, image, x_in, y_in, w_in, h_in}: imagen (PNG/JPG) en el croquis de hoja (evita vistas 3D pesadas del ensamble)
    private object InsertPicture(ModelDoc2 doc, Dictionary<string, object> args)
    {
        var sheet = ActivateByName(doc, Text(args, "sheet"));
        double inv = 1.0 / SheetScale(sheet);
        string img = Local(Text(args, "image"));
        Require(File.Exists(img), "Image not found: " + img);
        var sk = doc.SketchManager;
        doc.ClearSelection2(true);
        sk.InsertSketch(true);
        double w = Number(args, "w_in"), h = Number(args, "h_in"), x = Number(args, "x_in"), y = Number(args, "y_in");
        try
        {
            ISketchPicture pic = sk.InsertSketchPicture(img);
            Require(pic != null, "InsertSketchPicture returned null.");
            pic.SetSize(Units.InToM(w) * inv, Units.InToM(h) * inv, false);
            pic.SetOrigin(Units.InToM(x) * inv, Units.InToM(y) * inv);
        }
        finally { sk.InsertSketch(true); }
        return new { sheet = sheet.GetName(), image = img, x_in = x, y_in = y, w_in = w, h_in = h };
    }

    // ---- drawing.counts {path}: por hoja, segmentos (lineas/arcos), notas (texto, posicion, altura) y vistas
    private object DrawingCounts(ModelDoc2 doc)
    {
        var drawing = DrawingOf(doc);
        var sheets = new List<object>();
        string original = drawing.IGetCurrentSheet().GetName();
        foreach (string name in ((Array)drawing.GetSheetNames()).Cast<string>())
        {
            var sheet = ActivateByName(doc, name);
            double w = 0, h = 0;
            sheet.GetSize(ref w, ref h);
            IView sheetView = drawing.IGetFirstView();
            Require(sheetView != null, "Sheet has no view object.");
            ISketch sketch = sheetView.IGetSketch();
            Array segs = sketch == null ? null : sketch.GetSketchSegments() as Array;
            int lines = 0, arcs = 0, other = 0;
            if (segs != null)
                foreach (ISketchSegment s in segs.Cast<ISketchSegment>())
                {
                    int t = s.GetType();
                    if (t == (int)swSketchSegments_e.swSketchLINE) lines++;
                    else if (t == (int)swSketchSegments_e.swSketchARC) arcs++;
                    else other++;
                }
            var notes = new List<object>();
            double minH = double.MaxValue;
            int nNotes = 0;
            for (INote note = sheetView.IGetFirstNote(); note != null; note = note.IGetNext())
            {
                nNotes++;
                var ann = note.IGetAnnotation();
                var pos = (double[])ann.GetPosition();
                var tf = (ITextFormat)ann.GetTextFormat(0);
                double ch = tf.CharHeight;
                minH = Math.Min(minH, ch);
                notes.Add(new { text = note.GetText(), x_in = Units.MToIn(pos[0]), y_in = Units.MToIn(pos[1]), h_in = Units.MToIn(ch) });
            }
            var views = new List<object>();
            for (IView v = sheetView.IGetNextView(); v != null; v = v.IGetNextView())
                views.Add(new { name = v.GetName2(), model = v.GetReferencedModelName() });
            sheets.Add(new { name, width_in = Units.MToIn(w), height_in = Units.MToIn(h), line_segments = lines, arc_segments = arcs, other_segments = other,
                segments = lines + arcs + other, notes = nNotes, min_note_height_in = nNotes == 0 ? 0 : Units.MToIn(minH), views, note_list = notes });
        }
        drawing.ActivateSheet(original);
        return new { sheets };
    }

    // ---- drawing.export_png {path, output_path, sheet}
    private object ExportSheetPng(ModelDoc2 doc, string path, Dictionary<string, object> args)
    {
        string output = Local(Text(args, "output_path"));
        NewPath(output);
        string ext = Path.GetExtension(output).ToLowerInvariant();
        Require(ext == ".png" || ext == ".tif" || ext == ".jpg", "output_path must be .png, .tif or .jpg");
        Activate(doc);
        ActivateByName(doc, Text(args, "sheet"));
        doc.ClearSelection2(true);
        double[] box = Numbers(args, "box_in", 4);
        if (box == null) doc.ViewZoomtofit2();
        else doc.ViewZoomTo2(Units.InToM(box[0]), Units.InToM(box[1]), 0, Units.InToM(box[2]), Units.InToM(box[3]), 0);
        doc.GraphicsRedraw2();
        System.Threading.Thread.Sleep(1500);
        if (args.ContainsKey("dpi") && (ext == ".tif" || ext == ".jpg"))
        {
            // Opciones de imagen del documento: captura de impresion a N dpi, RGB sin compresion (valores de swTiffScreenOrPrintCapture: 2 = impresion, de la ayuda de la API).
            int dpi = (int)Number(args, "dpi");
            int p0 = app.GetUserPreferenceIntegerValue((int)swUserPreferenceIntegerValue_e.swTiffPrintDPI);
            int p1 = app.GetUserPreferenceIntegerValue((int)swUserPreferenceIntegerValue_e.swTiffScreenOrPrintCapture);
            int p2 = app.GetUserPreferenceIntegerValue((int)swUserPreferenceIntegerValue_e.swTiffImageType);
            int p3 = app.GetUserPreferenceIntegerValue((int)swUserPreferenceIntegerValue_e.swTiffCompressionScheme);
            var set = new List<string>();
            set.Add("dpi=" + app.SetUserPreferenceIntegerValue((int)swUserPreferenceIntegerValue_e.swTiffPrintDPI, dpi));
            set.Add("capture=" + app.SetUserPreferenceIntegerValue((int)swUserPreferenceIntegerValue_e.swTiffScreenOrPrintCapture, (int)Number(args, "capture")));
            bool t0 = app.GetUserPreferenceToggle((int)swUserPreferenceToggle_e.swTiffPrintUseSheetSize);
            bool t1 = app.GetUserPreferenceToggle((int)swUserPreferenceToggle_e.swTiffPrintScaleToFit);
            app.SetUserPreferenceToggle((int)swUserPreferenceToggle_e.swTiffPrintUseSheetSize, true); set.Add("usesheetsize=" + app.GetUserPreferenceToggle((int)swUserPreferenceToggle_e.swTiffPrintUseSheetSize));
            set.Add("type=" + app.SetUserPreferenceIntegerValue((int)swUserPreferenceIntegerValue_e.swTiffImageType, (int)swTiffImageType_e.swTiffImageRGB));
            set.Add("comp=" + app.SetUserPreferenceIntegerValue((int)swUserPreferenceIntegerValue_e.swTiffCompressionScheme, (int)swTiffCompressionScheme_e.swTiffUncompressed));
            try
            {
                var res = SaveAs(doc, output, null, Silent | (int)swSaveAsOptions_e.swSaveAsOptions_Copy);
                return new { file = res, dpi_prefs_set = set, previous = new[] { p0, p1, p2, p3 } };
            }
            finally
            {
                app.SetUserPreferenceIntegerValue((int)swUserPreferenceIntegerValue_e.swTiffPrintDPI, p0);
                app.SetUserPreferenceToggle((int)swUserPreferenceToggle_e.swTiffPrintUseSheetSize, t0);
                app.SetUserPreferenceToggle((int)swUserPreferenceToggle_e.swTiffPrintScaleToFit, t1);
                app.SetUserPreferenceIntegerValue((int)swUserPreferenceIntegerValue_e.swTiffScreenOrPrintCapture, p1);
                app.SetUserPreferenceIntegerValue((int)swUserPreferenceIntegerValue_e.swTiffImageType, p2);
                app.SetUserPreferenceIntegerValue((int)swUserPreferenceIntegerValue_e.swTiffCompressionScheme, p3);
            }
        }
        return SaveAs(doc, output, null, Silent | (int)swSaveAsOptions_e.swSaveAsOptions_Copy);
    }

    // Prueba combinaciones de SetDisplayMode4/3 hasta que GetDisplayMode2 lea sombreado (3) o sombreado con aristas (7).
    private static bool SetShaded(IView v, out string log)
    {
        var sb = new System.Text.StringBuilder();
        bool ok = false;
        int[] styles = { (int)swDisplayMode_e.swSHADED_EDGES, (int)swDisplayMode_e.swSHADED };
        foreach (int st in styles)
            foreach (bool a in new[] { true, false })
            {
                bool r = v.SetDisplayMode4(false, st, a, true, false);
                int m = v.GetDisplayMode2();
                sb.Append("M4(" + st + "," + a + ")=" + r + "/read " + m + "; ");
                if (m == (int)swDisplayMode_e.swSHADED || m == (int)swDisplayMode_e.swSHADED_EDGES) { ok = true; break; }
            }
        if (!ok)
        {
            bool r = v.SetDisplayMode3(false, (int)swDisplayMode_e.swSHADED, true, true);
            int m = v.GetDisplayMode2();
            sb.Append("M3(3)=" + r + "/read " + m + "; ");
            ok = m == (int)swDisplayMode_e.swSHADED || m == (int)swDisplayMode_e.swSHADED_EDGES;
        }
        log = sb.ToString();
        return ok;
    }

    // ---- drawing.add_detail_view {path,sheet,parent_view,cx_in,cy_in,r_in,x_in,y_in,scale_num,scale_den,label,display}
    // El circulo se da en pulgadas de papel (coordenadas de hoja) y se dibuja en el croquis de la vista padre activada.
    private object AddDetailView(ModelDoc2 doc, Dictionary<string, object> args)
    {
        var drawing = DrawingOf(doc);
        var sheet = ActivateByName(doc, Text(args, "sheet"));
        string parent = Text(args, "parent_view");
        Require(drawing.ActivateView(parent), "ActivateView failed: " + parent);
        doc.ClearSelection2(true);
        var sk = doc.SketchManager;
        sk.InsertSketch(true);
        var seg = sk.CreateCircleByRadius(Units.FtToM(Number(args, "cx_ft")), Units.FtToM(Number(args, "cy_ft")), 0, Units.FtToM(Number(args, "r_ft")));
        Require(seg != null, "Detail circle creation returned null.");
        bool selected = ((ISketchSegment)seg).Select4(false, null);
        object view = drawing.CreateDetailViewAt4(Units.InToM(Number(args, "x_in")), Units.InToM(Number(args, "y_in")), 0, (int)swDetViewStyle_e.swDetViewSTANDARD,
            Number(args, "scale_num"), Number(args, "scale_den"), OptText(args, "label") ?? "A", 0, true, false, false, 0);
        sk.InsertSketch(true);
        var dv = view as IView;
        Require(dv != null, "CreateDetailViewAt4 returned null (circle selected=" + selected + ").");
        string display = OptText(args, "display");
        bool displaySet = true;
        string attempts = "";
        if (display == "shaded") displaySet = SetShaded(dv, out attempts);
        int modeRead = dv.GetDisplayMode2();
        var pos = (double[])dv.Position;
        var ol = (double[])dv.GetOutline();
        return new { sheet = sheet.GetName(), view = dv.GetName2(), circle_selected = selected, display_set = displaySet, display_attempts = attempts, display_mode_read = modeRead, position_in = new[] { Units.MToIn(pos[0]), Units.MToIn(pos[1]) },
            outline_in = ol == null ? null : ol.Select(Units.MToIn).ToArray() };
    }

    // ---- assembly.pack_and_go {path, output_dir}  (aplana a una carpeta; el destino debe estar en una raiz permitida)
    private object PackAndGoFlat(ModelDoc2 doc, string path, Dictionary<string, object> args)
    {
        string dir = Local(Text(args, "output_dir"));
        Directory.CreateDirectory(dir);
        PackAndGo pag = doc.Extension.GetPackAndGo();
        Require(pag != null, "GetPackAndGo returned null.");
        pag.IncludeDrawings = false;
        pag.FlattenToSingleFolder = true;
        pag.SetSaveToName(true, dir);
        object names = null, saveTo = null;
        Require(pag.GetDocumentNames(out names), "GetDocumentNames failed.");
        Require(pag.GetDocumentSaveToNames(out names, out saveTo), "GetDocumentSaveToNames failed.");
        var statuses = doc.Extension.SavePackAndGo(pag) as int[];
        var list = (saveTo as string[]) ?? new string[0];
        return new { output_dir = dir, documents = list.Length, save_to = list, statuses };
    }
}
