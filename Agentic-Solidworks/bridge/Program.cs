using System;
using System.Collections;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.IO.Pipes;
using System.Linq;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;

using Map = System.Collections.Generic.Dictionary<string, object>;

internal sealed class Bridge
{
    private static readonly HashSet<string> Reads = new HashSet<string> {
        "diagnostics", "documents.list", "geometry.mass_properties", "geometry.check_bodies", "geometry.component_tree",
        "properties.read", "drawing.inspect", "documents.status", "drawing.list_view_edges", "assembly.list_faces", "assembly.component_pose", "assembly.mates", "flow.inspect", "flow.read_result", "geometry.component_boxes", "assembly.interference", "drawing.counts"
    };
    private static readonly HashSet<string> Writes = new HashSet<string> {
        "documents.open", "documents.close_owned", "appearance.inspect", "appearance.set", "appearance.light", "appearance.faces", "appearance.toggle", "part.create_parametric", "assembly.create_from_manifest",
        "drawing.create_from_spec", "document.rebuild", "document.save", "document.export", "properties.write", "flow.qualify",
        "part.create_pipe", "part.create_elbow", "part.probe_planes",
        "part.create_tee", "part.create_reducer", "part.create_union", "part.create_valve", "part.create_pump",
        "part.create_tank_box", "part.create_tank_cyl", "part.create_tower", "part.create_slab", "part.build", "part.import_step", "assembly.retransform", "documents.close_under", "assembly.add_components", "assembly.name_components",
        "drawing.new", "drawing.add_sheet", "drawing.delete_sheet", "drawing.draw", "drawing.insert_picture", "drawing.notes", "drawing.add_model_view", "drawing.export_png", "drawing.add_detail_view", "assembly.pack_and_go", "assembly.replace_component",
        "documents.close_safe", "documents.close_all_owned", "documents.close_discard", "assembly.add_mate", "assembly.add_gear_mate", "assembly.delete_mate", "motion.run", "assembly.set_fixed", "drawing.insert_model_dimensions", "drawing.add_dimension"
    };
    private static readonly UTF8Encoding Utf8 = new UTF8Encoding(false, true);
    private static readonly Regex SafeId = new Regex(@"\A[A-Za-z0-9_-]{8,100}\z");
    private readonly ConcurrentQueue<string> queue = new ConcurrentQueue<string>();
    private readonly object gate = new object();
    private readonly string root, jobs, pipe;
    private readonly int targetPid;   // 2026-11-22: 0 = modo clasico (una sola instancia); >0 = instancia con ese PID
    private volatile bool stopping;
    private int pending;

    private Bridge(string root, string pipe, int targetPid)
    {
        this.targetPid = targetPid;
        this.root = Path.GetFullPath(root);
        this.pipe = pipe;
        jobs = Path.Combine(root, "_jobs");
        RequireOrdinaryDirectory(jobs);
        foreach (string path in Directory.GetFiles(jobs, "*.json"))
        {
            Map job = Read(path);
            string state = (string)job["state"];
            if (state == "queued" || state == "running")
            {
                job["state"] = "interrupted";
                job["error"] = "Prior bridge exited. Reconcile the checkpoint and CAD session before issuing a new operation.";
                job["finished_utc"] = Now();
                Write(path, job);
            }
        }
    }

    private static void RequireOrdinaryDirectory(string path)
    {
        var directory = new DirectoryInfo(path);
        if (directory.Parent != null) RequireOrdinaryDirectory(directory.Parent.FullName);
        if (!directory.Exists) Directory.CreateDirectory(path);
        if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
            throw new IOException("Reparse point rejected: " + path);
    }

    private static JavaScriptSerializer Json()
    {
        return new JavaScriptSerializer { MaxJsonLength = 4 * 1024 * 1024, RecursionLimit = 30 };
    }

    private static string Now() { return DateTime.UtcNow.ToString("o"); }
    private static Map Read(string path)
    {
        if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
            throw new IOException("Reparse point rejected: " + path);
        return Json().Deserialize<Map>(File.ReadAllText(path, Utf8));
    }

    private static void Write(string path, Map value)
    {
        var temp = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
        using (var stream = new FileStream(temp, FileMode.CreateNew, FileAccess.Write, FileShare.None))
        {
            byte[] bytes = Utf8.GetBytes(Json().Serialize(value));
            stream.Write(bytes, 0, bytes.Length);
            stream.Flush(true);
        }
        for (int attempt = 0; ; attempt++)
        {
            try
            {
                if (File.Exists(path)) File.Replace(temp, path, null);
                else File.Move(temp, path);
                return;
            }
            catch (Exception error)
            {
                int win32 = error.HResult & 0xFFFF;
                bool shared = (error is IOException || error is UnauthorizedAccessException)
                    && (win32 == 5 || win32 == 32 || win32 == 33);
                if (!shared || attempt == 9) throw;
                Thread.Sleep(50);
            }
        }
    }

    private static object Canonical(object value)
    {
        var map = value as Map;
        if (map != null)
            return new SortedDictionary<string, object>(map.ToDictionary(x => x.Key, x => Canonical(x.Value)), StringComparer.Ordinal);
        var sequence = value as IList;
        if (sequence != null) return sequence.Cast<object>().Select(Canonical).ToArray();
        return value;
    }

    private static string Fingerprint(string operation, Map args)
    {
        using (var sha = SHA256.Create())
            return Convert.ToBase64String(sha.ComputeHash(Utf8.GetBytes(Json().Serialize(new object[] { operation, Canonical(args) }))));
    }

    private string PathFor(string id)
    {
        if (id == null || !SafeId.IsMatch(id) || id != id.ToLowerInvariant())
            throw new ArgumentException("ID must contain 8-100 lowercase ASCII letters, digits, underscores or hyphens.");
        return Path.Combine(jobs, id + ".json");
    }

    private static Map View(Map job, bool includeResult)
    {
        var output = new Map(job);
        output.Remove("arguments");
        output.Remove("fingerprint");
        if (!includeResult) output.Remove("result");
        return output;
    }

    private object Dispatch(Map request)
    {
        string method = (string)request["method"];
        lock (gate)
        {
            switch (method)
            {
                case "ping":
                    return new Map { { "protocol", 1 }, { "pid", Process.GetCurrentProcess().Id }, { "pending", pending }, { "transport", "local_named_pipe" },
                        { "bridge_version", "phase0-v3.2-instancias" }, { "target_pid", targetPid }, { "pipe", pipe }, { "operations", Reads.Concat(Writes).OrderBy(x => x, StringComparer.Ordinal).ToArray() } };
                case "stop":
                    if (pending != 0) throw new InvalidOperationException("Jobs active. Consult status and wait before stopping.");
                    stopping = true;
                    return new Map { { "stopping", true } };
                case "status":
                case "result":
                    string path = PathFor((string)request["job_id"]);
                    if (!File.Exists(path)) throw new KeyNotFoundException("Unknown job_id.");
                    return View(Read(path), method == "result");
                case "submit":
                    return Submit(request);
                default:
                    throw new ArgumentException("Unknown RPC method.");
            }
        }
    }

    private Map Submit(Map request)
    {
        string operation = (string)request["operation"];
        if (!Reads.Contains(operation) && !Writes.Contains(operation))
            throw new ArgumentException("Unknown CAD operation.");
        var args = (Map)request["arguments"];
        if (args.Keys.Any(key => key.StartsWith("_", StringComparison.Ordinal)))
            throw new ArgumentException("Internal arguments are reserved.");
        string id = request.ContainsKey("operation_id") ? (string)request["operation_id"] : null;
        if (id == null && Writes.Contains(operation)) throw new ArgumentException("operation_id required for writes.");
        id = id ?? Guid.NewGuid().ToString("N");
        string path = PathFor(id);
        string fingerprint = Fingerprint(operation, args);
        if (File.Exists(path))
        {
            Map prior = Read(path);
            if ((string)prior["fingerprint"] != fingerprint)
                throw new ArgumentException("operation_id already used with different arguments.");
            return View(prior, false);
        }
        if (pending >= 64) throw new InvalidOperationException("Queue full; wait for active work to finish.");
        var job = new Map {
            { "job_id", id }, { "state", "queued" }, { "operation", operation },
            { "arguments", args }, { "fingerprint", fingerprint }, { "queued_utc", Now() }
        };
        Write(path, job);
        pending++;
        queue.Enqueue(id);
        return View(job, false);
    }

    private void Worker()
    {
        var cad = new Cad(root, targetPid);
        while (!stopping)
        {
            Application.DoEvents();
            string id;
            if (!queue.TryDequeue(out id))
            {
                Thread.Sleep(15);
                continue;
            }
            string path = PathFor(id);
            Map job;
            lock (gate)
            {
                job = Read(path);
                job["state"] = "running";
                job["started_utc"] = Now();
                job["sta_thread"] = Thread.CurrentThread.ManagedThreadId;
                Write(path, job);
            }
            try
            {
                string operation = (string)job["operation"];
                var args = new Map((Map)job["arguments"]);
                if (Writes.Contains(operation))
                {
                    string checkpoint = Path.Combine(root, "_checkpoints", id);
                    RequireOrdinaryDirectory(checkpoint);
                    Write(Path.Combine(checkpoint, "before.json"), job);
                    args["_checkpoint"] = checkpoint;
                }
                job["result"] = cad.Execute(operation, args);
                job["state"] = "succeeded";
            }
            catch (Exception ex)
            {
                job["state"] = "failed";
                job["error"] = ex.Message;
                job["error_type"] = ex.GetType().FullName;
                job["hresult"] = ex.HResult.ToString("X8", CultureInfo.InvariantCulture);
            }
            job["finished_utc"] = Now();
            lock (gate)
            {
                Write(path, job);
                pending--;
            }
        }
    }

    private void Serve(SecurityIdentifier user)
    {
        var security = new PipeSecurity();
        security.SetAccessRuleProtection(true, false);
        security.AddAccessRule(new PipeAccessRule(new SecurityIdentifier(WellKnownSidType.NetworkSid, null),
            PipeAccessRights.FullControl, AccessControlType.Deny));
        security.AddAccessRule(new PipeAccessRule(user, PipeAccessRights.FullControl, AccessControlType.Allow));
        var worker = new Thread(Worker);
        worker.SetApartmentState(ApartmentState.STA);
        worker.Start();
        try
        {
            while (!stopping)
            {
                using (var server = new NamedPipeServerStream(pipe, PipeDirection.InOut, 1,
                    PipeTransmissionMode.Byte, PipeOptions.Asynchronous, 4096, 4096, security))
                {
                    server.WaitForConnection();
                    try
                    {
                        Map response;
                        try
                        {
                            response = new Map { { "ok", true }, { "data", Dispatch(Json().Deserialize<Map>(ReadRequest(server))) } };
                        }
                        catch (Exception ex)
                        {
                            response = new Map { { "ok", false }, { "error", ex.Message } };
                        }
                        byte[] data = Utf8.GetBytes(Json().Serialize(response) + "\n");
                        var send = server.WriteAsync(data, 0, data.Length);
                        if (send.Wait(5000)) System.Threading.Tasks.Task.Run(() => server.WaitForPipeDrain()).Wait(3000);
                    }
                    catch (IOException) { }
                    catch (AggregateException ex)
                    {
                        if (!(ex.GetBaseException() is IOException)) throw;
                    }
                }
            }
        }
        finally
        {
            stopping = true;
            worker.Join();
        }
    }

    private static string ReadRequest(Stream stream)
    {
        using (var bytes = new MemoryStream())
        {
            var buffer = new byte[4096];
            var timer = Stopwatch.StartNew();
            while (bytes.Length <= 128 * 1024)
            {
                var read = stream.ReadAsync(buffer, 0, buffer.Length);
                if (!read.Wait(Math.Max(1, 5000 - (int)timer.ElapsedMilliseconds)))
                    throw new TimeoutException("Request timed out.");
                int count = read.Result;
                if (count == 0) throw new EndOfStreamException();
                int end = Array.IndexOf(buffer, (byte)'\n', 0, count);
                bytes.Write(buffer, 0, end < 0 ? count : end);
                if (bytes.Length > 128 * 1024) break;
                if (end >= 0) return Utf8.GetString(bytes.ToArray());
            }
            throw new ArgumentException("RPC line too long.");
        }
    }

    private static int Main(string[] args)
    {
        if (args.Length != 2 && args.Length != 3) return 2;
        int targetPid = args.Length == 3 ? int.Parse(args[2], CultureInfo.InvariantCulture) : 0;
        try
        {
            using (var identity = WindowsIdentity.GetCurrent())
            using (var owner = new Mutex(false, @"Local\Phase0SolidWorks-COM-owner" + (targetPid > 0 ? "-pid-" + targetPid : "")))
            {
                bool acquired;
                try { acquired = owner.WaitOne(0); }
                catch (AbandonedMutexException) { acquired = true; }
                if (!acquired) throw new InvalidOperationException(targetPid > 0 ? "SOLIDWORKS PID " + targetPid + " already has a bridge." : "This Windows session already has a Phase 0 COM owner.");
                try { new Bridge(args[0], args[1], targetPid).Serve(identity.User); }
                finally { owner.ReleaseMutex(); }
            }
            return 0;
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine(ex);
            return 1;
        }
    }
}

