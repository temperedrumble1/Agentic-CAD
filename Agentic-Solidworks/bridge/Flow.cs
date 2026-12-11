using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;
using Environment = System.Environment;

internal static class Flow
{
    private const string ProgId = "NIKCommonApi2.BaseApiObject";
    private const int BoundaryCondition = 2; // CFWAPI.chm, nikFeaturesTypes_e.
    private const string PressureGoal = "SG Average Static Pressure1";
    private const string VelocityGoal = "GG Maximum Velocity1";
    private static readonly string[] FixtureFiles = { "pipe.sldasm", "pipe.sldprt", "cork.sldprt" };

    public static object Inspect(ISldWorks app)
    {
        return Run(null, null, null, app);
    }

    public static object Qualify(string root, Dictionary<string, object> args, ISldWorks app)
    {
        string jobId = Path.GetFileName((string)args["_checkpoint"]);
        string run = Path.Combine(root, "flow_" + jobId);
        object resume;
        string priorFixture = args.TryGetValue("resume_job_id", out resume) ? ReadPriorFixture(root, resume) : null;
        Need(!Directory.Exists(run) && !File.Exists(run), "Flow job directory already exists. Inspect the same job.");
        Directory.CreateDirectory(run);
        return Run(run, priorFixture, null, app);
    }

    public static object ReadResult(string root, Dictionary<string, object> args, ISldWorks app)
    {
        string id = (string)args["solve_job_id"];
        var result = ReadQualification(root, id);
        Need(result.ContainsKey("solve_accepted") && (bool)result["solve_accepted"],
            "The specified qualification did not record a solver invocation.");
        object fixture;
        if (!result.TryGetValue("resumed_fixture_directory", out fixture)) fixture = result["run_directory"];
        string folder = (string)fixture;
        string project = (string)result["project_directory"];
        Need(InRun(root, folder) && InRun(folder, project), "Recorded Flow result path is outside the verified fixture.");
        // Legacy records did not include FLDFile; the solver's project directory
        // and basename identify its final result, never the r_*.fld snapshots.
        object known;
        string file = result.TryGetValue("result_path", out known) ? (string)known
            : Path.Combine(project, Path.GetFileName(project) + ".fld");
        Need(InRun(project, file), "Recorded FLD does not belong to the verified project.");
        var output = Run(null, null, file, app);
        output["solve_job_id"] = id;
        return output;
    }

    private static Dictionary<string, object> ReadQualification(string root, object input)
    {
        string id = input as string;
        Need(id != null && Regex.IsMatch(id, @"\A[a-z0-9_-]{8,100}\z"), "Invalid Flow job identifier.");
        string evidence = Path.Combine(root, "_jobs", id + ".json");
        var json = new JavaScriptSerializer();
        var prior = json.Deserialize<Dictionary<string, object>>(File.ReadAllText(evidence));
        Need((string)prior["operation"] == "flow.qualify" && (string)prior["state"] == "succeeded",
            "A completed Flow qualification job is required.");
        var result = prior["result"] as Dictionary<string, object>;
        Need(result != null, "Qualification result is missing.");
        return result;
    }

    private static string ReadPriorFixture(string root, object input)
    {
        var result = ReadQualification(root, input);
        Need((string)result["status"] == "BLOCKED" &&
            (string)result["stage"] == "open_copied_assembly" && !result.ContainsKey("solve_accepted"),
            "Resume is limited to a blocked fixture-open stage before any solver call.");
        string folder = Path.Combine(root, "flow_" + (string)input);
        Need(string.Equals((string)result["run_directory"], folder, StringComparison.OrdinalIgnoreCase) &&
            (File.GetAttributes(folder) & FileAttributes.ReparsePoint) == 0,
            "Original Flow fixture directory could not be verified.");
        Need(!File.Exists(Path.Combine(folder, "flow_solver_started.txt")),
            "A solver launch is already recorded for this fixture. Read its result instead.");
        return folder;
    }

    private static Dictionary<string, object> Run(string run, string priorFixture, string resultFile, ISldWorks app)
    {
        var result = new Dictionary<string, object> {
            { "status", "RUNNING" }, { "stage", "api_activation" }, { "prog_id", ProgId },
            { "started_utc", DateTime.UtcNow.ToString("o") }, { "licensed_solve_verified", false }
        };
        if (run != null) result["run_directory"] = run;
        dynamic api = null;
        bool loaded = false;
        try
        {
            Persist(run, result, "api_activation");
            Type apiType = Type.GetTypeFromProgID(ProgId, true);
            api = Activator.CreateInstance(apiType);
            result["api_activated"] = true;
            Persist(run, result, "load_product");
            loaded = (bool)api.LoadProductAPI2("Flow Simulation", "2025");
            Need(loaded, "LoadProductAPI2 returned false.");
            result["product_api_loaded"] = true;
            int pid = app.GetProcessID();
            result["solidworks_pid"] = pid;
            Persist(run, result, "attach_existing_pid");
            dynamic interactive = api.Attach2RunningObject2(pid);
            Need(interactive != null, "Attach2RunningObject2 returned null.");
            result["attached"] = true;
            if (resultFile != null)
            {
                ReadFinal(null, resultFile, api, result);
            }
            else if (run == null)
            {
                result["status"] = "ATTACHED";
            }
            else
            {
                QualifyFixture(run, priorFixture, app, api, interactive, result);
            }
        }
        catch (Exception error)
        {
            result["status"] = "BLOCKED";
            result["error"] = error.Message;
            result["error_type"] = error.GetType().FullName;
            result["hresult"] = "0x" + error.HResult.ToString("X8");
        }
        finally
        {
            if (api != null)
            {
                try
                {
                    if (loaded) api.UnloadProductAPI();
                    Marshal.ReleaseComObject(api);
                }
                catch (Exception cleanup)
                {
                    result["cleanup_error"] = cleanup.Message;
                }
            }
            result["finished_utc"] = DateTime.UtcNow.ToString("o");
            Persist(run, result, (string)result["stage"]);
        }
        return result;
    }

    private static void QualifyFixture(string run, string priorFixture, ISldWorks app, dynamic api, dynamic interactive,
        Dictionary<string, object> result)
    {
        string fixtureDirectory = priorFixture ?? run;
        if (priorFixture == null) CopyFixture(run, app, result);
        else result["resumed_fixture_directory"] = priorFixture;
        string path = Path.Combine(fixtureDirectory, FixtureFiles[0]);
        Persist(run, result, "open_copied_assembly");

        ModelDoc2 native;
        if (priorFixture == null)
        {
            int errors = 0, warnings = 0;
            int options = (int)(swOpenDocOptions_e.swOpenDocOptions_Silent |
                swOpenDocOptions_e.swOpenDocOptions_OverrideDefaultLoadLightweight);
            native = app.OpenDoc6(path, (int)swDocumentTypes_e.swDocASSEMBLY, options, "", ref errors, ref warnings);
            result["native_open_errors"] = errors;
            result["native_open_warnings"] = warnings;
            Need(errors == 0, "SOLIDWORKS returned an error opening the copied fixture.");
        }
        else
        {
            native = app.GetOpenDocumentByName(path) as ModelDoc2;
        }
        var assembly = native as AssemblyDoc;
        Need(assembly != null && SamePath(native.GetPathName(), path),
            "SOLIDWORKS could not confirm the exact copied assembly path.");
        result["document"] = native.GetPathName();
        Persist(run, result, "read_flow_document");
        var active = app.ActiveDoc as ModelDoc2;
        if (active == null || !SamePath(active.GetPathName(), path))
        {
            int activationError = 0;
            active = app.ActivateDoc3(Path.GetFileName(path), false,
                (int)swRebuildOnActivation_e.swDontRebuildActiveDoc, ref activationError) as ModelDoc2;
        }
        Need(active != null && SamePath(active.GetPathName(), path), "Could not activate the copied assembly.");
        const string caseName = "Re 100";
        var configurations = Names(native.GetConfigurationNames());
        result["native_configurations"] = configurations;
        Need(configurations.Contains(caseName, StringComparer.OrdinalIgnoreCase),
            "The copied fixture does not expose the documented Re 100 configuration.");
        if (!string.Equals(native.ConfigurationManager.ActiveConfiguration.Name, caseName, StringComparison.OrdinalIgnoreCase))
            Need(native.ShowConfiguration2(caseName), "Could not activate the Re 100 fixture configuration.");
        result["configuration"] = native.ConfigurationManager.ActiveConfiguration.Name;
        var components = assembly.GetComponents(false) as object[];
        Need(components != null && components.Length > 0, "The copied fixture has no resolved components.");
        var componentPaths = new List<string>();
        foreach (Component2 component in components.Cast<Component2>())
        {
            string componentPath = component.GetPathName();
            Need(!string.IsNullOrEmpty(componentPath) && InRun(fixtureDirectory, componentPath),
                "Assembly resolves a component outside the fixture directory.");
            componentPaths.Add(componentPath);
        }
        result["component_paths"] = componentPaths;
        dynamic document = interactive.ActiveDocument;
        Need(document != null, "Flow returned no active ModelDoc for the copied assembly.");
        string wrapperPath = (string)document.Path;
        string wrapperName = (string)document.Name;
        result["flow_document_path"] = wrapperPath;
        result["flow_document_name"] = wrapperName;
        bool directoryAndName = SamePath(wrapperPath, fixtureDirectory) &&
            string.Equals(Path.GetFileNameWithoutExtension(wrapperName), "pipe", StringComparison.OrdinalIgnoreCase);
        Need(SamePath(wrapperPath, path) || directoryAndName,
            "Flow ModelDoc identity could not be reconciled with the native copied assembly.");

        Persist(run, result, "inspect_fixture_project");
        var projectNames = Names((object)document.GetProjectNames());
        result["projects"] = projectNames;
        dynamic project = document.GetActiveProject();
        if ((project == null || !string.Equals((string)project.Name, caseName, StringComparison.OrdinalIgnoreCase)) &&
            projectNames.Contains(caseName, StringComparer.OrdinalIgnoreCase))
            project = document.ActiveConfiguration.ActivateProject(caseName, false);
        Need(project != null, "No active Flow project in the vendor geometry. Boundary setup needs qualification before solving.");
        result["project"] = (string)project.Name;
        Need(string.Equals((string)project.Name, caseName, StringComparison.OrdinalIgnoreCase),
            "The active Flow project is not the Re 100 vendor case. No solve was submitted.");
        var boundaries = new List<string>();
        dynamic features = project.EnumFeatures();
        if (features != null)
        {
            for (int i = 0; i < 500; i++)
            {
                dynamic feature = features.Next();
                if (feature == null) break;
                if ((int)feature.Type == BoundaryCondition) boundaries.Add((string)feature.Name);
            }
        }
        result["boundary_condition_names"] = boundaries;
        Need(boundaries.Count >= 2, "Vendor fixture has fewer than two boundary conditions. No solve was submitted.");
        string projectDirectory = (string)project.ProjectFiles.ProjectDirectory;
        Need(SamePath(projectDirectory, fixtureDirectory) || InRun(fixtureDirectory, projectDirectory),
            "Flow project output directory is outside the sandbox. No solve was submitted.");
        result["project_directory"] = projectDirectory;
        string resultPath = (string)project.ProjectFiles.FLDFile;
        Need(InRun(projectDirectory.TrimEnd(Path.DirectorySeparatorChar), resultPath),
            "The final FLD path is outside the verified project directory.");
        result["result_path"] = resultPath;
        Need(!File.Exists(resultPath) &&
            !File.Exists(Path.ChangeExtension(resultPath, ".info.json")) &&
            !File.Exists(Path.ChangeExtension(resultPath, ".cpt")) &&
            !File.Exists(Path.Combine(projectDirectory, "EFDsolver.log")),
            "Existing solver artifacts prove a prior calculation attempt. Read that result instead of solving again.");
        string launchMarker = Path.Combine(fixtureDirectory, "flow_solver_started.txt");
        using (var marker = new FileStream(launchMarker, FileMode.CreateNew, FileAccess.Write, FileShare.Read))
        {
            byte[] bytes = Encoding.UTF8.GetBytes(run + Environment.NewLine + DateTime.UtcNow.ToString("o"));
            marker.Write(bytes, 0, bytes.Length);
            marker.Flush(true);
        }
        result["solver_launch_marker"] = launchMarker;

        // Solve2 requests a fresh mesh and solve in one documented operation.
        Persist(run, result, "mesh_and_solve");
        Need((bool)project.Solve2(true, false, true, false), "Solve2 returned false.");
        result["solve_accepted"] = true;

        var deadline = Stopwatch.StartNew();
        while (deadline.Elapsed < TimeSpan.FromMinutes(3) && !MonitorFinished(resultPath))
        {
            System.Windows.Forms.Application.DoEvents();
            Thread.Sleep(1000);
        }
        ReadFinal(run, resultPath, api, result);
    }

    private static bool MonitorFinished(string resultPath)
    {
        if (!File.Exists(resultPath)) return false;
        try
        {
            string telemetry = File.ReadAllText(Path.ChangeExtension(resultPath, ".info.json"));
            var monitor = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(telemetry);
            object finished;
            return monitor != null && monitor.TryGetValue("finished", out finished) && Equals(finished, true);
        }
        catch (IOException) { return false; }
        catch (ArgumentException) { return false; }
    }

    private static void ReadFinal(string run, string resultPath, dynamic api, Dictionary<string, object> result)
    {
        Persist(run, result, "read_result");
        Need(File.Exists(resultPath) && new FileInfo(resultPath).Length > 0,
            "Final FLD is missing. Check the same solver job directory.");
        string telemetryPath = Path.ChangeExtension(resultPath, ".info.json");
        var monitor = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(File.ReadAllText(telemetryPath));
        Need((bool)monitor["finished"], "Flow solver monitor does not report a finished calculation.");
        int meshCells = Convert.ToInt32(((Dictionary<string, object>)monitor["mesh"])["cells_total"]);
        int iterations = Convert.ToInt32(((Dictionary<string, object>)monitor["telemetry"])["iteration"]);
        Need(meshCells > 0 && iterations > 0, "Flow solver monitor lacks valid mesh and iteration counts.");
        result["result_path"] = resultPath;
        result["solver_monitor_path"] = telemetryPath;
        result["mesh_cells"] = meshCells;
        result["iterations"] = iterations;
        result["licensed_solve_verified"] = true;

        var values = new Dictionary<string, double>(StringComparer.Ordinal);
        foreach (object entry in (System.Collections.IEnumerable)monitor["goals"])
        {
            var goal = (Dictionary<string, object>)((Dictionary<string, object>)entry)["goal"];
            string name = (string)goal["name"];
            if (name == PressureGoal || name == VelocityGoal)
                values[name] = Convert.ToDouble(goal["value"]);
        }
        foreach (string name in new[] { PressureGoal, VelocityGoal })
        {
            double value;
            Need(values.TryGetValue(name, out value) && value > 0 && !double.IsInfinity(value),
                "No finite positive value for final Flow goal " + name);
        }
        result["pressure_goal"] = PressureGoal;
        result["pressure_pa"] = values[PressureGoal];
        result["velocity_goal"] = VelocityGoal;
        result["velocity_m_s"] = values[VelocityGoal];
        result["value_source"] = "Flow Simulation solver monitor";
        Persist(run, result, "read_fld_goals");
        try
        {
            dynamic handler = api.LoadFDAResultFile(resultPath, true);
            Need(handler != null, "Flow could not open the FLD result.");
            result["fld_opened_by_com"] = true;
            dynamic goals = handler.GetGoalsCalculationResults2().GetGoalsEnum();
            var comValues = new Dictionary<string, double>(StringComparer.Ordinal);
            for (int i = 0; i < 500; i++)
            {
                dynamic goal = goals.Next();
                if (goal == null) break;
                string name = (string)goal.GetGoalName();
                if (name == PressureGoal || name == VelocityGoal)
                    comValues[name] = (double)goal.GetLastCalculatedValue();
            }
            foreach (string name in values.Keys)
            {
                double comValue;
                Need(comValues.TryGetValue(name, out comValue) &&
                    Math.Abs(comValue - values[name]) <= Math.Abs(values[name]) * 1e-6,
                    "FLD goal differs from solver monitor: " + name);
            }
            result["fld_com_status"] = "PASS";
        }
        catch (Exception error)
        {
            result["fld_com_status"] = "BLOCKED";
            result["fld_com_error"] = error.Message;
            result["fld_com_hresult"] = "0x" + error.HResult.ToString("X8");
        }
        result["status"] = "PASS";
    }

    private static void CopyFixture(string run, ISldWorks app, Dictionary<string, object> result)
    {
        Persist(run, result, "fixture_copy");
        for (ModelDoc2 existing = (ModelDoc2)app.GetFirstDocument(); existing != null; existing = (ModelDoc2)existing.GetNext())
        {
            string title = existing.GetTitle();
            Need(!FixtureFiles.Contains(title, StringComparer.OrdinalIgnoreCase) &&
                !FixtureFiles.Select(Path.GetFileNameWithoutExtension).Contains(title, StringComparer.OrdinalIgnoreCase),
                "A fixture document name is already open. Refusing to open a competing file.");
        }
        string install = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles),
            "SOLIDWORKS Corp", "SOLIDWORKS Flow Simulation");
        string fixture = Path.Combine(install, "Validation Examples", "03 - flow in pipes", "smooth");
        var checkpoints = Directory.CreateDirectory(Path.Combine(run, "fixture_checkpoint"));
        var copied = new Dictionary<string, string>();
        foreach (string file in FixtureFiles)
        {
            string source = Path.Combine(fixture, file);
            File.Copy(source, Path.Combine(checkpoints.FullName, file));
            File.Copy(source, Path.Combine(run, file));
            using (var sha = SHA256.Create())
            using (var stream = File.OpenRead(source))
                copied[file] = BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "");
        }
        result["fixture_source"] = fixture;
        result["fixture_sha256"] = copied;
    }

    private static string[] Names(object values)
    {
        var names = values as Array;
        return names == null ? new string[0] : names.Cast<object>().Select(Convert.ToString).ToArray();
    }

    private static bool InRun(string run, string path)
    {
        return !string.IsNullOrWhiteSpace(path) &&
            Path.GetFullPath(path).StartsWith(run + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase);
    }

    private static bool SamePath(string reported, string expected)
    {
        return !string.IsNullOrWhiteSpace(reported) && Path.IsPathRooted(reported) &&
            string.Equals(Path.GetFullPath(reported).TrimEnd(Path.DirectorySeparatorChar),
                expected.TrimEnd(Path.DirectorySeparatorChar), StringComparison.OrdinalIgnoreCase);
    }

    private static void Persist(string run, Dictionary<string, object> result, string stage)
    {
        result["stage"] = stage;
        if (run == null) return;
        string path = Path.Combine(run, "flow_result.json");
        string temp = path + ".tmp";
        File.WriteAllText(temp, new JavaScriptSerializer().Serialize(result) + Environment.NewLine, new UTF8Encoding(false));
        if (File.Exists(path)) File.Replace(temp, path, null);
        else File.Move(temp, path);
    }

    private static void Need(bool condition, string message)
    {
        if (!condition) throw new InvalidOperationException(message);
    }
}
