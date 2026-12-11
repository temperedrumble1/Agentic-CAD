using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

internal sealed partial class Cad
{
    private static readonly StringComparer Paths = StringComparer.OrdinalIgnoreCase;
    private const int Silent = (int)swSaveAsOptions_e.swSaveAsOptions_Silent;
    private readonly string root;
    private readonly Dictionary<string, ModelDoc2> owned = new Dictionary<string, ModelDoc2>(Paths);
    private ISldWorks app;
    private int pid;
    private IntPtr frame;

    [DllImport("user32.dll")]
    private static extern bool IsWindowEnabled(IntPtr window);

    // 2026-11-22: >0 = esta instancia del puente solo se conecta al SLDWORKS.exe con ese PID (via ROT, ver Instance.cs).
    private readonly int targetPid;

    public Cad(string root) : this(root, 0) { }

    public Cad(string root, int targetPid)
    {
        this.root = Path.GetFullPath(root).TrimEnd(Path.DirectorySeparatorChar);
        CheckReparse(this.root);
        this.targetPid = targetPid;
    }

    // hidden:true en los argumentos: los documentos que abra/cree esta operacion no tienen ventana (no cuentan como visibles).
    private bool hiddenMode;

    public object Execute(string operation, Dictionary<string, object> args)
    {
        hiddenMode = args.ContainsKey("hidden") && Convert.ToBoolean(args["hidden"]) && operation != "diagnostics";
        if (!hiddenMode) return ExecuteCore(operation, args);
        Attach();
        var kinds = new[] { swDocumentTypes_e.swDocPART, swDocumentTypes_e.swDocASSEMBLY, swDocumentTypes_e.swDocDRAWING };
        foreach (var k in kinds) app.DocumentVisible(false, (int)k);
        try { return ExecuteCore(operation, args); }
        finally { foreach (var k in kinds) app.DocumentVisible(true, (int)k); hiddenMode = false; }
    }

    private object ExecuteCore(string operation, Dictionary<string, object> args)
    {
        if (operation == "diagnostics") return Diagnostics();
        Attach();
        CheckWindow();
        if (operation == "documents.list") return Documents().Select(Describe).ToArray();
        if (operation == "documents.status") return DocumentsStatus();
        if (operation != "geometry.mass_properties") RequireNoCommand();
        if (operation == "documents.close_all_owned") return CloseAllOwned();
        if (operation == "flow.inspect") return Flow.Inspect(app);
        if (operation == "flow.qualify") return Flow.Qualify(root, args, app);
        if (operation == "flow.read_result") return Flow.ReadResult(root, args, app);

        string path = Local(Text(args, "path"));
        var kind = Kind(path);
        switch (operation)
        {
            case "documents.open": return Open(path, kind, args.ContainsKey("hidden") && Convert.ToBoolean(args["hidden"]));
            case "documents.close_discard": return CloseDiscard(path);
            case "part.create_parametric": return CreatePart(path, args);
            case "assembly.create_from_manifest": return CreateAssembly(path, args);
            case "part.create_pipe": return CreatePipe(path, args);
            case "part.create_elbow": return CreateElbow(path, args);
            case "part.probe_planes": return ProbePlanes(path);
            case "part.create_tee": return CreateTee(path, args);
            case "part.create_reducer": return CreateReducer(path, args);
            case "part.create_union": return CreateUnion(path, args);
            case "part.create_valve": return CreateValve(path, args);
            case "part.create_pump": return CreatePump(path, args);
            case "part.create_tank_box": return CreateTankBox(path, args);
            case "part.create_tank_cyl": return CreateTankCyl(path, args);
            case "part.create_tower": return CreateTower(path, args);
            case "part.create_slab": return CreateSlab(path, args);
            case "part.build": return BuildR2(path, args);
            case "part.import_step": return ImportStep(path, args);
            case "documents.close_under": return CloseUnder(path, args);
            case "assembly.add_components": return AddComponents(path, args);
            case "drawing.create_from_spec": return CreateDrawing(path, args);
            case "drawing.new": return NewDrawingSheeted(path, args);
        }

        var doc = Find(path);
        Require(doc != null, "Document is not open: " + path);
        switch (operation)
        {
            case "geometry.mass_properties": return Mass(doc);
            case "geometry.check_bodies": return CheckBodies(doc);
            case "geometry.component_tree": return ComponentTree(doc);
            case "geometry.component_boxes": return ComponentBoxes(doc);
            case "assembly.interference": return Interference(doc, args.ContainsKey("coincidence") && Convert.ToBoolean(args["coincidence"]));
            case "drawing.inspect": return DrawingInfo(doc);
            case "drawing.counts": return DrawingCounts(doc);
            case "properties.read": return ReadProperties(doc);
            case "assembly.list_faces": return ListFaces(doc, args);
            case "assembly.component_pose": return ComponentPose(doc, args);
            case "assembly.mates": return ListMates(doc);
            case "drawing.list_view_edges": return ListViewEdges(doc, args);
        }

        Require(Owned(path, doc), "Document is not owned by this bridge lifetime.");
        switch (operation)
        {
            case "documents.close_owned":
                Require(!doc.GetSaveFlag(), "Save the document explicitly before closing.");
                Checkpoint(path, args);
                Close(doc);
                owned.Remove(path);
                return new { path, closed = true };
            case "appearance.inspect":
            case "appearance.set":
            case "appearance.toggle":
            case "appearance.faces":
            case "appearance.light": return Appearance(doc, operation, args);
            case "documents.close_safe": return CloseSafe(doc, path);
            case "assembly.add_mate": return AddMate(doc, args);
            case "assembly.add_gear_mate": return AddGearMate(doc, args);
            case "assembly.set_fixed": return SetFixed(doc, args);
            case "motion.run": return MotionRun(doc, args);
            case "assembly.delete_mate": return DeleteMate(doc, args);
            case "drawing.insert_model_dimensions": return InsertModelDimensions(doc, args);
            case "drawing.add_dimension": return AddDimension(doc, args);
            case "document.rebuild":
                Checkpoint(path, args);
                Rebuild(doc);
                return new { path, rebuilt = true };
            case "document.save":
                Checkpoint(path, args);
                return SaveExisting(doc, path);
            case "document.export": return Export(doc, path, args);
            case "properties.write": return WriteProperty(doc, path, args);
            case "assembly.name_components": return NameComponents(doc, args);
            case "assembly.replace_component": return ReplaceComponent(doc, args);
            case "assembly.retransform": return Retransform(doc, args);
            case "drawing.add_sheet": return AddSheet(doc, args);
            case "drawing.draw": return DrawBatch(doc, args);
            case "drawing.delete_sheet": return DeleteSheetOp(doc, args);
            case "drawing.insert_picture": return InsertPicture(doc, args);
            case "drawing.notes": return NotesBatch(doc, args);
            case "drawing.add_model_view": return AddModelView(doc, args);
            case "drawing.export_png": return ExportSheetPng(doc, path, args);
            case "drawing.add_detail_view": return AddDetailView(doc, args);
            case "assembly.pack_and_go": return PackAndGoFlat(doc, path, args);
            default: throw new ArgumentException("Unsupported CAD operation: " + operation);
        }
    }

    private void Attach()
    {
        if (targetPid > 0) { AttachByPid(); return; }
        int session = Process.GetCurrentProcess().SessionId;
        Process[] processes = Process.GetProcessesByName("SLDWORKS");
        try
        {
            Process[] matches = processes.Where(p => p.SessionId == session).ToArray();
            Require(matches.Length == 1, matches.Length == 0
                ? "SOLIDWORKS is not running in the bridge Windows session. Start it and let startup finish."
                : "Multiple SOLIDWORKS processes in this Windows session. Cannot select a unique instance.");
            var process = matches[0];
            Require(process.MainWindowHandle != IntPtr.Zero, "SOLIDWORKS main window is not ready.");
            if (app != null)
            {
                Require(process.Id == pid, "The attached process changed. Restart the bridge.");
                return;
            }

            ISldWorks candidate;
            try
            {
                candidate = (ISldWorks)Marshal.GetActiveObject("SldWorks.Application");
            }
            catch (COMException e)
            {
                throw new InvalidOperationException(
                    "COM attach failed. Check the Windows session and integrity level of SOLIDWORKS and the bridge.", e);
            }
            Require(candidate.GetProcessID() == process.Id, "COM active object does not match the expected process.");
            Require(candidate.StartupProcessCompleted, "SOLIDWORKS startup has not completed.");
            frame = new IntPtr(((IFrame)candidate.Frame()).GetHWndx64());
            pid = process.Id;
            app = candidate;
        }
        finally
        {
            foreach (Process process in processes) process.Dispose();
        }
    }

    private void CheckWindow()
    {
        Require(frame == IntPtr.Zero || IsWindowEnabled(frame),
            "The SOLIDWORKS main window is disabled, possibly by a modal dialog. Resolve it and query the existing job.");
    }

    private object Diagnostics()
    {
        try
        {
            Attach();
            CheckWindow();
            var active = app.ActiveDoc as ModelDoc2;
            return new
            {
                connected = true,
                revision = app.RevisionNumber(),
                pid,
                session_id = Process.GetCurrentProcess().SessionId,
                license_type_from_active_document = active == null ? (int?)null : active.Extension.GetLicenseType(),
                active_document = active == null ? null : Describe(active),
                documents = Documents().Length,
                templates = new
                {
                    part = Template(swDocumentTypes_e.swDocPART),
                    assembly = Template(swDocumentTypes_e.swDocASSEMBLY),
                    drawing = Template(swDocumentTypes_e.swDocDRAWING)
                },
                interop = typeof(ISldWorks).Assembly.Location
            };
        }
        catch (Exception e)
        {
            return new { connected = false, error = e.Message, hresult = (e.InnerException ?? e).HResult.ToString("X8") };
        }
    }

    private string Local(string input)
    {
        // Raices adicionales permitidas: RAIZ\cad\R1 y RAIZ\cad\R1.3 (prefijos "@cad/R1/" y "@cad/R1.3/"), mismas reglas de segmentos y reparse points.
        foreach (string tag in new[] { "R3", "R2", "R1.3", "R1", "P2", "PLANOS" })
        {
            string prefix = "@cad/" + tag + "/";
            if (!input.StartsWith(prefix, StringComparison.Ordinal)) continue;
            string cadRoot = tag == "PLANOS" ? Path.GetFullPath(Path.Combine(root, "..", "..", "planos")) : Path.GetFullPath(Path.Combine(root, "..", "..", "cad", tag == "P2" ? "" : tag));    // P2: "@cad/P2/x" = <proyecto>\cad\x (proyecto_2)
            string rest = input.Substring(prefix.Length);
            Require(!Path.IsPathRooted(rest) && !rest.Contains(":"), "Only relative paths are allowed under " + prefix);
            foreach (string segment in rest.Split('\\', '/'))
                Require(segment.Length != 0 && segment != "." && segment != ".." && segment.TrimEnd('.', ' ') == segment, "Path contains a disallowed segment.");
            string cadFull = Path.GetFullPath(Path.Combine(cadRoot, rest));
            Require(cadFull.StartsWith(cadRoot + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase), "Path is outside cad\\" + tag);
            CheckReparse(cadFull);
            return cadFull;
        }
        Require(!Path.IsPathRooted(input) && !input.Contains(":"), "Only sandbox-relative paths are allowed.");
        foreach (string segment in input.Split('\\', '/'))
        {
            Require(segment.Length != 0 && segment != "." && segment != ".." &&
                segment.TrimEnd('.', ' ') == segment, "Path contains a disallowed segment.");
            string name = segment.Split('.')[0].ToUpperInvariant();
            Require(name != "CON" && name != "PRN" && name != "AUX" && name != "NUL" &&
                !System.Text.RegularExpressions.Regex.IsMatch(name, "^(COM|LPT)[1-9¹²³]$"),
                "Path contains a reserved device name.");
        }
        string full = Path.GetFullPath(Path.Combine(root, input));
        Require(full.StartsWith(root + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase),
            "Path is outside the sandbox.");
        CheckReparse(full);
        return full;
    }

    private static void CheckReparse(string path)
    {
        for (string current = path; !string.IsNullOrEmpty(current); current = Path.GetDirectoryName(current))
        {
            try
            {
                Require((File.GetAttributes(current) & FileAttributes.ReparsePoint) == 0,
                    "Reparse point in workspace path: " + current);
            }
            catch (FileNotFoundException) { }
            catch (DirectoryNotFoundException) { }
        }
    }

    private static swDocumentTypes_e Kind(string path)
    {
        switch (Path.GetExtension(path).ToLowerInvariant())
        {
            case ".sldprt": return swDocumentTypes_e.swDocPART;
            case ".sldasm": return swDocumentTypes_e.swDocASSEMBLY;
            case ".slddrw": return swDocumentTypes_e.swDocDRAWING;
            default: throw new ArgumentException("Use .sldprt, .sldasm or .slddrw.");
        }
    }


    private ModelDoc2[] Documents()
    {
        var docs = app.GetDocuments() as object[];
        return docs == null ? new ModelDoc2[0] : docs.OfType<ModelDoc2>().ToArray();
    }

    private ModelDoc2 Find(string path)
    {
        return Documents().FirstOrDefault(doc => Paths.Equals(doc.GetPathName(), path));
    }

    private bool Owned(string path, ModelDoc2 doc)
    {
        ModelDoc2 known;
        return owned.TryGetValue(path, out known) && ReferenceEquals(known, doc);
    }

    private object Describe(ModelDoc2 doc)
    {
        string path = doc.GetPathName();
        return new
        {
            path,
            title = doc.GetTitle(),
            type = ((swDocumentTypes_e)doc.GetType()).ToString(),
            owned = Owned(path, doc),
            dirty = doc.GetSaveFlag(),
            read_only = doc.IsOpenedReadOnly()
        };
    }

    private void UniqueTitle(string title, ModelDoc2 allowed)
    {
        string name = Path.GetFileNameWithoutExtension(title);
        Require(!Documents().Any(other => !ReferenceEquals(other, allowed) &&
            (Paths.Equals(other.GetTitle(), title) ||
             Paths.Equals(Path.GetFileNameWithoutExtension(other.GetTitle()), name))),
            "An open document has the same title. Select a unique filename.");
    }

    private object Open(string path, swDocumentTypes_e kind, bool hidden = false)
    {
        var existing = Find(path);
        if (existing != null) return new { document = Describe(existing), opened = false };
        Require(File.Exists(path), "Native file not found.");
        if (!hidden) RequireRoom("documents.open");
        UniqueTitle(Path.GetFileName(path), null);
        int options = (int)swOpenDocOptions_e.swOpenDocOptions_Silent;
        if (kind == swDocumentTypes_e.swDocASSEMBLY)
            options |= (int)swOpenDocOptions_e.swOpenDocOptions_OverrideDefaultLoadLightweight;
        int errors = 0;
        int warnings = 0;
        bool hide = hidden && kind == swDocumentTypes_e.swDocPART;   // P0: pieza abierta sin ventana (no cuenta como visible)
        if (hide) app.DocumentVisible(false, (int)kind);
        ModelDoc2 doc;
        try { doc = app.OpenDoc6(path, (int)kind, options, "", ref errors, ref warnings); }
        finally { if (hide) app.DocumentVisible(true, (int)kind); }
        Require(doc != null && Paths.Equals(doc.GetPathName(), path),
            "OpenDoc6 did not return the requested document. Error mask: " + errors);
        owned[path] = doc;
        Require(errors == 0, "OpenDoc6 loaded the document with error mask: " + errors);
        return new { document = Describe(doc), opened = true, warnings };
    }

    private void Close(ModelDoc2 doc)
    {
        string title = doc.GetTitle();
        UniqueTitle(title, doc);
        app.CloseDoc(title);
        Require(!Documents().Any(open => ReferenceEquals(open, doc)), "Requested document remains open.");
    }

    private void Activate(ModelDoc2 doc)
    {
        if (ReferenceEquals(app.ActiveDoc, doc)) return;
        string title = doc.GetTitle();
        UniqueTitle(title, doc);
        int error = 0;
        var active = app.ActivateDoc3(title, false, (int)swRebuildOnActivation_e.swDontRebuildActiveDoc, ref error);
        Require(ReferenceEquals(active, doc), "Could not activate the requested document. Error: " + error);
    }

    private string Template(swDocumentTypes_e kind)
    {
        swUserPreferenceStringValue_e preference;
        string ext;
        switch (kind)
        {
            case swDocumentTypes_e.swDocPART:
                preference = swUserPreferenceStringValue_e.swDefaultTemplatePart;
                ext = ".prtdot";
                break;
            case swDocumentTypes_e.swDocASSEMBLY:
                preference = swUserPreferenceStringValue_e.swDefaultTemplateAssembly;
                ext = ".asmdot";
                break;
            default:
                preference = swUserPreferenceStringValue_e.swDefaultTemplateDrawing;
                ext = ".drwdot";
                break;
        }
        string configured = app.GetUserPreferenceStringValue((int)preference);
        if (File.Exists(configured) && Paths.Equals(Path.GetExtension(configured), ext)) return configured;
        string programData = System.Environment.GetFolderPath(System.Environment.SpecialFolder.CommonApplicationData);
        int major;
        if (!int.TryParse(app.RevisionNumber().Split('.')[0], out major)) return null;
        string folder = Path.Combine(programData, "SOLIDWORKS", "SOLIDWORKS " + (1992 + major), "templates");
        if (!Directory.Exists(folder)) return null;
        string[] matches = Directory.GetFiles(folder, "*" + ext);
        return matches.Length == 1 ? matches[0] : null;
    }

    private ModelDoc2 NewDocument(string path, swDocumentTypes_e kind)
    {
        Require(Kind(path) == kind, "Output extension does not match the document type.");
        NewPath(path);
        RequireRoom("new document");
        UniqueTitle(Path.GetFileName(path), null);
        string template = Template(kind);
        Require(template != null, "Set a default SOLIDWORKS template for " + kind + ".");
        var doc = app.NewDocument(template, 0, 0, 0) as ModelDoc2;
        Require(doc != null, "NewDocument returned null.");
        Require(doc.GetType() == (int)kind && string.IsNullOrEmpty(doc.GetPathName()),
            "NewDocument returned an unexpected document.");
        owned[path] = doc;
        // Root cause of "Part sketch did not activate" / ActiveSketch null (diagnosed 2026-11-11, probe red_r1\probe):
        // the installed part template starts a sketch (Croquis1 on the Front plane) in every new part, so the first
        // InsertSketch(true) EXITED it instead of opening a new one. Close that empty sketch here.
        if (kind == swDocumentTypes_e.swDocPART && doc.GetActiveSketch2() != null)
        {
            doc.SketchManager.InsertSketch(true);
            Require(doc.GetActiveSketch2() == null, "Could not close the template's auto-started sketch.");
        }
        return doc;
    }

    private void AbortCreation(ModelDoc2 doc, string target)
    {
        // Only this job's new, unsaved document can be discarded.
        if (doc == null || !Owned(target, doc) || !string.IsNullOrEmpty(doc.GetPathName()) ||
            !Documents().Any(open => ReferenceEquals(open, doc))) return;
        Close(doc);
        owned.Remove(target);
    }

    private object CreatePart(string path, Dictionary<string, object> args)
    {
        double width = Positive(args, "width_m");
        double height = Positive(args, "height_m");
        double depth = Positive(args, "depth_m");
        ModelDoc2 doc = null;
        try
        {
            TraceCad("part", "new_document", path);
            doc = NewDocument(path, swDocumentTypes_e.swDocPART);
            TraceCad("part", "start_sketch", path);
            // Fixed 2026-11-11: same StartSketch/ExitSketch solution as Components.cs (select plane by name, template sketch closed in NewDocument).
            SketchManager sketch = StartSketch(doc, FrontPlane);
            TraceCad("part", "rectangle", path);
            Require(sketch.CreateCornerRectangle(-width / 2, -height / 2, 0, width / 2, height / 2, 0) != null,
                "Rectangle creation failed.");
            ExitSketch(doc, sketch);
            TraceCad("part", "extrusion", path);
            Feature extrusion = Extrude(doc, depth);
            Require(extrusion != null, "FeatureExtrusion3 returned null.");
            TraceCad("part", "rebuild", path);
            Rebuild(doc);
            TraceCad("part", "measure", path);
            var geometry = Mass(doc);
            Require(Math.Abs(geometry.volume_m3 - width * height * depth) <= width * height * depth * 1e-7,
                "Measured volume differs from requested prism dimensions.");
            TraceCad("part", "zoom", path);
            doc.ViewZoomtofit2();
            TraceCad("part", "save", path);
            return new { save = SaveNew(doc, path), geometry, requested_m = new[] { width, height, depth } };
        }
        catch
        {
            AbortCreation(doc, path);
            throw;
        }
    }

    private sealed class Placement
    {
        public string path;
        public double x, y, z;
        public double[] rot; // 9 valores: matriz R 3x3 por filas, x_global = R*x_local (null = identidad)
    }

    private object CreateAssembly(string path, Dictionary<string, object> args)
    {
        var placements = Rows(args, "components").Select(row => new Placement
        {
            path = Local(Text(row, "path")),
            x = Number(row, "x_m"), y = Number(row, "y_m"), z = Number(row, "z_m"),
            rot = Numbers(row, "rot", 9)
        }).ToArray();
        foreach (Placement p in placements) if (p.rot != null) RequireRotation(p.rot);
        Require(placements.Length != 0, "At least one component is required.");
        foreach (Placement p in placements)
            RequireSavedModel(p.path, swDocumentTypes_e.swDocPART);

        ModelDoc2 doc = null;
        try
        {
            doc = NewDocument(path, swDocumentTypes_e.swDocASSEMBLY);
            var assembly = (IAssemblyDoc)doc;
            var math = (IMathUtility)app.GetMathUtility();
            foreach (Placement p in placements)
            {
                var component = assembly.AddComponent5(p.path,
                    (int)swAddComponentConfigOptions_e.swAddComponentConfigOptions_CurrentSelectedConfig,
                    "", false, "", 0, 0, 0);
                Require(component != null, "AddComponent5 returned null: " + p.path);
                PlaceComponent(doc, assembly, math, component, p);
            }
            Rebuild(doc);
            var tree = ComponentTree(doc);
            var geometry = Mass(doc);
            var boxes = ComponentBoxes(doc);
            doc.ViewZoomtofit2();
            return new { save = SaveNew(doc, path), tree, geometry, boxes };
        }
        catch
        {
            AbortCreation(doc, path);
            throw;
        }
    }

    private static void PlaceComponent(ModelDoc2 doc, IAssemblyDoc assembly, IMathUtility math,
        IComponent2 component, Placement placement)
    {
        // AddComponent5 coordinates are approximate. Set an explicit transform.
        doc.ClearSelection2(true);
        if (component.IsFixed())
        {
            Require(component.Select4(false, null, false), "Could not select fixed component for placement.");
            assembly.UnfixComponent();
            doc.ClearSelection2(true);
        }
        double[] r = placement.rot ?? new[] { 1d, 0, 0, 0, 1, 0, 0, 0, 1 };
        // API: rot = 3x3 row-major R with x_global = R * x_local (column vectors). Measured in SW2025: MathTransform.ArrayData[0..8]
        // uses the row-vector convention (x' = x * M), so the transpose of R is written here, the only place this is done.
        var values = new[] { r[0], r[3], r[6], r[1], r[4], r[7], r[2], r[5], r[8], placement.x, placement.y, placement.z, 1, 0, 0, 0 };
        component.Transform2 = (MathTransform)math.CreateTransform(values);
        var actual = (double[])component.Transform2.ArrayData;
        Require(Enumerable.Range(0, 12).All(i => Math.Abs(actual[i] - values[i]) < 1e-9),
            "SOLIDWORKS did not accept the requested component transform (rotation + translation).");
        Require(component.Select4(false, null, false), "Could not select component to fix placement.");
        assembly.FixComponent();
        Require(component.IsFixed(), "Component position was not fixed.");
        doc.ClearSelection2(true);
    }

    private static void RequireRotation(double[] r)
    {
        for (int i = 0; i < 3; i++)
            for (int j = 0; j < 3; j++)
            {
                double dot = r[3 * i] * r[3 * j] + r[3 * i + 1] * r[3 * j + 1] + r[3 * i + 2] * r[3 * j + 2];
                Require(Math.Abs(dot - (i == j ? 1 : 0)) < 1e-9, "rot is not orthonormal.");
            }
        double det = r[0] * (r[4] * r[8] - r[5] * r[7]) - r[1] * (r[3] * r[8] - r[5] * r[6]) + r[2] * (r[3] * r[7] - r[4] * r[6]);
        Require(Math.Abs(det - 1) < 1e-9, "rot must be a proper rotation (det = +1).");
    }

    private ModelDoc2 RequireSavedModel(string path, swDocumentTypes_e kind)
    {
        var model = Find(path);
        Require(Kind(path) == kind && kind != swDocumentTypes_e.swDocDRAWING &&
            model != null && Owned(path, model) && File.Exists(path) && !model.GetSaveFlag(),
            "Expected an open, saved and owned native model: " + path);
        return model;
    }


    private sealed class DrawingLine
    {
        public double x1, y1, x2, y2;
    }

    private sealed class DrawingNote
    {
        public string text;
        public double x, y;
    }

    private object CreateDrawing(string path, Dictionary<string, object> args)
    {
        string model = args.ContainsKey("model_path") ? Local(Text(args, "model_path")) : null;
        ModelDoc2 modelDoc = model == null ? null : RequireSavedModel(model, Kind(model));
        var lines = Rows(args, "lines").Select(line => new DrawingLine
        {
            x1 = Number(line, "x1_m"), y1 = Number(line, "y1_m"),
            x2 = Number(line, "x2_m"), y2 = Number(line, "y2_m")
        }).ToArray();
        var notes = Rows(args, "notes").Select(note => new DrawingNote
        {
            text = Text(note, "text"), x = Number(note, "x_m"), y = Number(note, "y_m")
        }).ToArray();
        Require(model != null || lines.Length > 0 || notes.Length > 0, "Drawing spec has no contents.");
        Require(lines.All(line => line.x1 != line.x2 || line.y1 != line.y2), "Zero-length drawing line.");

        ModelDoc2 doc = null;
        try
        {
            TraceCad("drawing", "new_document", path);
            doc = NewDocument(path, swDocumentTypes_e.swDocDRAWING);
            var drawing = (IDrawingDoc)doc;
            Sheet sheet = drawing.IGetCurrentSheet();
            double width = 0, height = 0;
            sheet.GetSize(ref width, ref height);
            Require(width > 0 && height > 0, "Drawing template has an invalid sheet size.");
            Require(lines.All(line => InSheet(line.x1, line.y1, width, height) &&
                InSheet(line.x2, line.y2, width, height)) &&
                notes.All(note => InSheet(note.x, note.y, width, height)), "Drawing coordinates are outside the sheet.");

            Require(drawing.ActivateSheet(sheet.GetName()), "Could not activate the drawing sheet.");
            if (modelDoc != null)
            {
                var viewNames = ((Array)modelDoc.GetModelViewNames()).Cast<string>().ToArray();
                string isometric = viewNames.FirstOrDefault(name =>
                    name.StartsWith("*Isom", StringComparison.OrdinalIgnoreCase));
                Require(isometric != null, "No isometric model view found. Available: " + string.Join(", ", viewNames));
                TraceCad("drawing", "view " + isometric, path);
                Require(drawing.CreateDrawViewFromModelView3(modelDoc.GetPathName(), isometric,
                    width * 0.68, height * 0.64, 0) != null, "Could not create model view " + isometric);
            }
            Require(drawing.ActivateSheet(sheet.GetName()), "Could not activate the drawing sheet.");
            doc.ClearSelection2(true);
            TraceCad("drawing", "notes", path);
            foreach (DrawingNote spec in notes)
            {
                var note = doc.InsertNote(spec.text) as INote;
                Require(note != null && note.IGetAnnotation().SetPosition2(spec.x, spec.y, 0),
                    "Could not insert a native sheet note.");
                doc.ClearSelection2(true);
            }
            TraceCad("drawing", "lines", path);
            if (lines.Length != 0) DrawLines(doc.SketchManager, lines, SheetScale(sheet));
            Rebuild(doc);
            TraceCad("drawing", "inspect", path);
            var info = DrawingInfo(doc);
            doc.ViewZoomtofit2();
            return new { save = SaveNew(doc, path), drawing = info };
        }
        catch
        {
            AbortCreation(doc, path);
            throw;
        }
    }

    private static bool InSheet(double x, double y, double width, double height)
    {
        return x >= 0 && x <= width && y >= 0 && y <= height;
    }

    private static double SheetScale(ISheet sheet)
    {
        var properties = sheet.GetProperties2() as double[];
        Require(properties != null && properties.Length >= 4 && properties[2] > 0 && properties[3] > 0,
            "Drawing sheet scale is invalid.");
        return properties[2] / properties[3];
    }

    private static void DrawLines(SketchManager sketch, DrawingLine[] lines, double sheetScale)
    {
        sketch.InsertSketch(true);
        Require(sketch.ActiveSketch != null, "Drawing sheet sketch did not activate.");
        sketch.AddToDB = true;
        try
        {
            foreach (DrawingLine line in lines)
                // CreateLine accepts sheet sketch coordinates, which SOLIDWORKS scales onto the paper.
                Require(sketch.CreateLine(line.x1 / sheetScale, line.y1 / sheetScale, 0,
                    line.x2 / sheetScale, line.y2 / sheetScale, 0) != null,
                    "Could not insert a native sheet line.");
        }
        finally
        {
            sketch.AddToDB = false;
            sketch.InsertSketch(true);
        }
    }

    private static object DrawingInfo(ModelDoc2 doc)
    {
        var drawing = doc as IDrawingDoc;
        Require(drawing != null, "Document is not a drawing.");
        Sheet sheet = drawing.IGetCurrentSheet();
        var views = new List<object>();
        IView sheetView = drawing.IGetFirstView();
        Require(sheetView != null, "Drawing sheet has no view object.");
        for (IView view = sheetView.IGetNextView(); view != null; view = view.IGetNextView())
            views.Add(new { name = view.GetName2(), referenced_model = view.GetReferencedModelName() });
        var notes = new List<string>();
        for (INote note = sheetView.IGetFirstNote(); note != null; note = note.IGetNext())
            notes.Add(note.GetText());
        ISketch sketch = sheetView.IGetSketch();
        Array segments = sketch == null ? null : sketch.GetSketchSegments() as Array;
        double width = 0, height = 0;
        sheet.GetSize(ref width, ref height);
        return new
        {
            sheet = sheet.GetName(),
            sheet_size_m = new[] { width, height },
            sheet_scale = SheetScale(sheet),
            views,
            sheet_notes = notes,
            sheet_sketch_segments = segments == null ? 0 : segments.Length
        };
    }

    private static void Rebuild(ModelDoc2 doc)
    {
        Require(doc.ForceRebuild3(false), "ForceRebuild3 reported failure.");
    }

    private static object SaveNew(ModelDoc2 doc, string path)
    {
        var result = SaveAs(doc, path, null, Silent);
        Require(Paths.Equals(doc.GetPathName(), path), "Native save did not bind the requested path.");
        return result;
    }

    private static object SaveExisting(ModelDoc2 doc, string path)
    {
        Require(!doc.IsOpenedReadOnly() && !doc.IsOpenedViewOnly(), "Document was opened read-only.");
        int errors = 0;
        int warnings = 0;
        bool saved = doc.Save3(Silent, ref errors, ref warnings);
        Require(saved && errors == 0 && File.Exists(path), "Save3 failed. Error mask: " + errors);
        return FileResult(path, warnings);
    }

    private static object SaveAs(ModelDoc2 doc, string path, object exportData, int options)
    {
        NewPath(path);
        Directory.CreateDirectory(Path.GetDirectoryName(path));
        CheckReparse(path);
        int errors = 0;
        int warnings = 0;
        bool saved = doc.Extension.SaveAs3(path, (int)swSaveAsVersion_e.swSaveAsCurrentVersion,
            options, exportData, null, ref errors, ref warnings);
        Require(saved && errors == 0 && File.Exists(path), "SaveAs3 failed. Error mask: " + errors);
        return FileResult(path, warnings);
    }

    private static object FileResult(string path, int warnings)
    {
        return new { path, bytes = new FileInfo(path).Length, warnings };
    }

    private object Export(ModelDoc2 doc, string path, Dictionary<string, object> args)
    {
        string output = Local(Text(args, "output_path"));
        NewPath(output);
        string extension = Path.GetExtension(output).ToLowerInvariant();
        object exportData = null;
        if (extension == ".pdf")
        {
            Require(Kind(path) == swDocumentTypes_e.swDocDRAWING, "PDF export requires a drawing.");
            var pdf = app.GetExportFileData((int)swExportDataFileType_e.swExportPdfData) as IExportPdfData;
            Require(pdf != null, "PDF export options unavailable.");
            pdf.ViewPdfAfterSaving = false;
            var drawing = (IDrawingDoc)doc;
            var sheetNames = (Array)drawing.GetSheetNames();
            var sheets = sheetNames.Cast<string>()
                .Select(name => new DispatchWrapper(drawing.get_Sheet(name))).ToArray();
            Require(sheets.Length > 0 && pdf.SetSheets(
                (int)swExportDataSheetsToExport_e.swExportData_ExportSpecifiedSheets, sheets),
                "Could not select PDF sheets.");
            exportData = pdf;
        }
        else
        {
            Require((extension == ".step" || extension == ".stp" || extension == ".png") && Kind(path) != swDocumentTypes_e.swDocDRAWING,
                "Use .step, .stp or .png for a part/assembly, or .pdf for a drawing.");
        }
        Activate(doc);
        doc.ClearSelection2(true);
        var hiddenHere = new List<IComponent2>();
        int stepPref = (int)swUserPreferenceIntegerValue_e.swStepAP;
        int previousAp = -1;
        bool changeAp = extension != ".pdf" && extension != ".png" && args.ContainsKey("step_ap");
        if (extension == ".png")
        {
            doc.ShowNamedView2("", NamedView(OptText(args, "view")));
            // v3.4: orientacion de camara arbitraria. "orientation" = 9 numeros (fila a fila): filas = ejes derecha, arriba y hacia el observador de la vista, expresados en el modelo
            // (x_vista = R * x_modelo). Opcional "view_scale" (>0) fija la escala de ModelView.Scale2 (si falta se hace zoom a todo).
            double[] orientation = Numbers(args, "orientation", 9);
            if (orientation != null)
            {
                var mathView = (IMathUtility)app.GetMathUtility();
                var mv = (IModelView)doc.ActiveView;
                Require(mv != null, "No active model view.");
                var viewValues = new double[] { orientation[0], orientation[1], orientation[2], orientation[3], orientation[4], orientation[5],
                    orientation[6], orientation[7], orientation[8], 0, 0, 0, 1, 0, 0, 0 };
                mv.Orientation3 = (MathTransform)mathView.CreateTransform(viewValues);
            }
            // v3.5: "perspective" true/false -> IModelView.AddPerspective/RemovePerspective (las fotos son de camara con perspectiva fuerte)
            if (args.ContainsKey("perspective"))
            {
                var pmv = (IModelView)doc.ActiveView;
                bool want = Convert.ToBoolean(args["perspective"]);
                if (pmv != null) { bool has = pmv.HasPerspective(); if (want && !has) pmv.AddPerspective(); if (!want && has) pmv.RemovePerspective(); }
            }
            // R2.4: show_only / hide (ComponentReference o Name2): oculta componentes SOLO durante la captura (vistas de seccion y fondo limpio) y los restaura al terminar
            object showRaw = null, hideRaw = null;
            bool hasShow = args.TryGetValue("show_only", out showRaw) && showRaw is IList;
            bool hasHide = args.TryGetValue("hide", out hideRaw) && hideRaw is IList;
            if ((hasShow || hasHide) && doc is IAssemblyDoc)
            {
                var showSet = hasShow ? new HashSet<string>(((IList)showRaw).Cast<object>().Select(Convert.ToString)) : null;
                var hideSet = hasHide ? new HashSet<string>(((IList)hideRaw).Cast<object>().Select(Convert.ToString)) : null;
                foreach (IComponent2 hc in ((object[])((IAssemblyDoc)doc).GetComponents(true)).Cast<IComponent2>())
                {
                    string hid = hc.ComponentReference ?? "";
                    bool hideIt = (showSet != null && !showSet.Contains(hid) && !showSet.Contains(hc.Name2)) || (hideSet != null && (hideSet.Contains(hid) || hideSet.Contains(hc.Name2)));
                    if (hideIt) hiddenHere.Add(hc);
                }
                // una sola operacion de ocultar sobre la seleccion (ocultar de uno en uno redibuja el ensamble por cada componente)
                doc.ClearSelection2(true);
                bool firstSel = true;
                foreach (IComponent2 hc in hiddenHere) { hc.Select4(!firstSel, null, false); firstSel = false; }
                if (hiddenHere.Count > 0) ((IAssemblyDoc)doc).HideComponent();
                doc.ClearSelection2(true);
            }
            double[] zoomBox = Numbers(args, "box_ft", 6);
            object zoomRaw;
            if (args.TryGetValue("zoom_components", out zoomRaw) && zoomRaw is IList && doc is IAssemblyDoc)
            {
                // Zoom to the listed components (matched by ComponentReference = hydraulic ID, or by Name2).
                var wanted = new HashSet<string>(((IList)zoomRaw).Cast<object>().Select(Convert.ToString));
                doc.ClearSelection2(true);
                int selected = 0;
                foreach (IComponent2 c in ((object[])((IAssemblyDoc)doc).GetComponents(true)).Cast<IComponent2>())
                    if (wanted.Contains(c.ComponentReference ?? "") || wanted.Contains(c.Name2))
                        if (c.Select4(selected > 0, null, false)) selected++;
                Require(selected > 0, "zoom_components matched no component.");
                doc.ViewZoomToSelection();
                doc.ClearSelection2(true);
            }
            else if (zoomBox == null) doc.ViewZoomtofit2();
            else doc.ViewZoomTo2(Units.FtToM(zoomBox[0]), Units.FtToM(zoomBox[1]), Units.FtToM(zoomBox[2]),
                Units.FtToM(zoomBox[3]), Units.FtToM(zoomBox[4]), Units.FtToM(zoomBox[5]));
        }
        if (extension == ".png")
        {
            doc.GraphicsRedraw2();
            System.Threading.Thread.Sleep(1500);
        }
        if (changeAp)
        {
            int ap = (int)Number(args, "step_ap");
            Require(ap == 203 || ap == 214, "step_ap must be 203 or 214.");
            previousAp = app.GetUserPreferenceIntegerValue(stepPref);
            Require(app.SetUserPreferenceIntegerValue(stepPref, ap), "Could not set STEP schema preference.");
        }
        try
        {
            var result = SaveAs(doc, output, exportData, Silent | (int)swSaveAsOptions_e.swSaveAsOptions_Copy);
            Require(Paths.Equals(doc.GetPathName(), path), "Export changed the native document path.");
            return result;
        }
        finally
        {
            if (changeAp) app.SetUserPreferenceIntegerValue(stepPref, previousAp);
            if (hiddenHere.Count > 0)
            {
                try
                {
                    doc.ClearSelection2(true);
                    bool firstSel2 = true;
                    foreach (IComponent2 hc in hiddenHere) { hc.Select4(!firstSel2, null, false); firstSel2 = false; }
                    ((IAssemblyDoc)doc).ShowComponent();
                    doc.ClearSelection2(true);
                }
                catch { }
            }
        }
    }


    private sealed class MassData
    {
        public double[] center_of_mass_m { get; set; }
        public double volume_m3 { get; set; }
        public double surface_area_m2 { get; set; }
        public double mass_kg { get; set; }
        public double[] minimum_m { get; set; }
        public double[] maximum_m { get; set; }
        public double[] extents_m { get; set; }
    }

    private static MassData Mass(ModelDoc2 doc)
    {
        Require(doc.GetType() != (int)swDocumentTypes_e.swDocDRAWING, "Mass properties require a part or assembly.");
        int status;
        var values = doc.Extension.GetMassProperties2(2, out status, false) as double[];
        Require(status == (int)swMassPropertiesStatus_e.swMassPropertiesStatus_OK && values != null && values.Length >= 6,
            "GetMassProperties2 failed. Status: " + status);
        var result = new MassData
        {
            center_of_mass_m = values.Take(3).ToArray(),
            volume_m3 = values[3], surface_area_m2 = values[4], mass_kg = values[5]
        };

        var part = doc as IPartDoc;
        if (part != null)
        {
            var bodies = part.GetBodies2((int)swBodyType_e.swSolidBody, false) as object[];
            Require(bodies != null && bodies.Length > 0, "No solid bodies available for dimension measurement.");
            result.minimum_m = new double[3];
            result.maximum_m = new double[3];
            result.extents_m = new double[3];
            for (int axis = 0; axis < 3; axis++)
            {
                result.minimum_m[axis] = bodies.Cast<IBody2>().Min(body => Extreme(body, axis, -1));
                result.maximum_m[axis] = bodies.Cast<IBody2>().Max(body => Extreme(body, axis, 1));
                result.extents_m[axis] = result.maximum_m[axis] - result.minimum_m[axis];
            }
        }
        return result;
    }

    private static double Extreme(IBody2 body, int axis, int sign)
    {
        double x, y, z;
        Require(body.GetExtremePoint(axis == 0 ? sign : 0, axis == 1 ? sign : 0, axis == 2 ? sign : 0,
            out x, out y, out z), "Body extreme-point measurement failed.");
        return new[] { x, y, z }[axis];
    }

    private static object ComponentTree(ModelDoc2 doc)
    {
        var assembly = doc as IAssemblyDoc;
        Require(assembly != null, "Component tree requires an assembly.");
        return Components(assembly.GetComponents(true));
    }

    private static object[] Components(object values)
    {
        var items = values as object[];
        if (items == null) return new object[0];
        return items.Cast<IComponent2>().Select(component =>
        {
            var transform = component.Transform2;
            double[] matrix = transform == null ? null : transform.ArrayData as double[];
            return (object)new
            {
                name = component.Name2,
                path = component.GetPathName(),
                suppression = component.GetSuppression2(),
                fixed_position = component.IsFixed(),
                transform = matrix,
                children = Components(component.GetChildren())
            };
        }).ToArray();
    }

    private static object ReadProperties(ModelDoc2 doc)
    {
        ICustomPropertyManager manager = doc.Extension.get_CustomPropertyManager("");
        var result = new Dictionary<string, object>();
        var names = manager.GetNames() as object[];
        if (names == null) return result;
        foreach (string name in names)
        {
            string raw, evaluated;
            bool resolved, linked;
            int status = manager.Get6(name, false, out raw, out evaluated, out resolved, out linked);
            result.Add(name, new { raw, evaluated, resolved, linked, status });
        }
        return result;
    }

    private static object WriteProperty(ModelDoc2 doc, string path, Dictionary<string, object> args)
    {
        string name = Text(args, "name");
        object raw;
        Require(args.TryGetValue("value", out raw) && raw is string, "value must be a string.");
        Require(!doc.IsOpenedReadOnly() && !doc.IsOpenedViewOnly(), "Document was opened read-only.");
        Checkpoint(path, args);
        var manager = doc.Extension.get_CustomPropertyManager("");
        int result = manager.Add3(name, (int)swCustomInfoType_e.swCustomInfoText,
            (string)raw, (int)swCustomPropertyAddOption_e.swCustomPropertyReplaceValue);
        Require(result == (int)swCustomInfoAddResult_e.swCustomInfoAddResult_AddedOrChanged,
            "Custom property update failed. Status: " + result);
        return new { name, value = raw, persisted = false };
    }

    private static void Checkpoint(string path, Dictionary<string, object> args)
    {
        string checkpoint = Text(args, "_checkpoint");
        Require(Directory.Exists(checkpoint) && File.Exists(path), "Checkpoint directory or saved baseline missing.");
        CheckReparse(checkpoint);
        File.Copy(path, Path.Combine(checkpoint, "before" + Path.GetExtension(path)), false);
    }

    private static void NewPath(string path)
    {
        Require(!File.Exists(path) && !Directory.Exists(path), "Output path already exists. Choose a new name.");
    }

    private static string Text(Dictionary<string, object> args, string key)
    {
        object value;
        string text = args.TryGetValue(key, out value) ? value as string : null;
        Require(!string.IsNullOrWhiteSpace(text), key + " must be a non-empty string.");
        return text;
    }

    private static double Number(Dictionary<string, object> args, string key)
    {
        object raw;
        Require(args.TryGetValue(key, out raw) &&
            (raw is int || raw is long || raw is decimal || raw is double || raw is float), key + " must be numeric.");
        double value = Convert.ToDouble(raw);
        Require(!double.IsNaN(value) && !double.IsInfinity(value), key + " must be finite.");
        return value;
    }

    private static double Positive(Dictionary<string, object> args, string key)
    {
        double value = Number(args, key);
        Require(value > 0, key + " must be positive.");
        return value;
    }

    private static IEnumerable<Dictionary<string, object>> Rows(Dictionary<string, object> args, string key)
    {
        object raw;
        if (!args.TryGetValue(key, out raw)) yield break;
        var items = raw as IList;
        Require(items != null, key + " must be an array.");
        foreach (object item in items)
        {
            var row = item as Dictionary<string, object>;
            Require(row != null, key + " entries must be objects.");
            yield return row;
        }
    }

    private static void TraceCad(string operation, string phase, string path)
    {
        Console.Error.WriteLine("{0:o} CAD {1}/{2} {3}", DateTime.UtcNow, operation, phase, Path.GetFileName(path));
    }

    private static void Require(bool condition, string message)
    {
        if (!condition) throw new InvalidOperationException(message);
    }
}



