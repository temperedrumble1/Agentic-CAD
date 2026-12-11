using System;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using SolidWorks.Interop.sldworks;

// 2026-11-22: varias instancias de SOLIDWORKS en la misma sesion de Windows.
// Cada SLDWORKS.exe registra en la Running Object Table un moniker "SolidWorks_PID_<pid>" (y, al terminar el
// arranque, "SolidWorks_LaunchComplete_PID_<pid>"). Fuentes de la comunidad: xarial/xcad (SwApplicationFactory.FromProcess,
// GetMonikerName), CodeStack "connect to specific session", ycpss91255-lab/Solidworks-MCP (PID_ISOLATION),
// anthonyedgar30000/Solidworks PR #11 (GetActiveObject se pega a la instancia equivocada con 2 procesos).
// La ROT es por nivel de integridad: puente y SOLIDWORKS deben correr ambos SIN elevar (Seiraiyu/solidworks-mcp #38).
internal static class Rot
{
    [DllImport("ole32.dll")]
    private static extern int GetRunningObjectTable(int reserved, out IRunningObjectTable rot);

    [DllImport("ole32.dll")]
    private static extern int CreateBindCtx(int reserved, out IBindCtx ctx);

    // Devuelve el objeto COM registrado con ese nombre de moniker (sin el "!" inicial), o null.
    public static object Find(string name, out bool launchComplete, int pid)
    {
        launchComplete = false;
        IRunningObjectTable rot;
        IBindCtx ctx;
        if (GetRunningObjectTable(0, out rot) != 0 || CreateBindCtx(0, out ctx) != 0) return null;
        IEnumMoniker e;
        rot.EnumRunning(out e);
        object found = null;
        var one = new IMoniker[1];
        while (e.Next(1, one, IntPtr.Zero) == 0)
        {
            string display;
            try { one[0].GetDisplayName(ctx, null, out display); } catch { continue; }
            string clean = (display ?? "").TrimStart('!');
            if (string.Equals(clean, "SolidWorks_LaunchComplete_PID_" + pid, StringComparison.OrdinalIgnoreCase)) launchComplete = true;
            if (found == null && string.Equals(clean, name, StringComparison.OrdinalIgnoreCase))
            {
                object o;
                if (rot.GetObject(one[0], out o) == 0) found = o;
            }
        }
        return found;
    }
}

internal sealed partial class Cad
{
    private void AttachByPid()
    {
        Process process;
        try { process = Process.GetProcessById(targetPid); }
        catch (ArgumentException) { throw new InvalidOperationException("SOLIDWORKS PID " + targetPid + " is not running. This bridge is bound to that instance only."); }
        using (process)
        {
            Require(string.Equals(process.ProcessName, "SLDWORKS", StringComparison.OrdinalIgnoreCase), "PID " + targetPid + " is not SLDWORKS.exe.");
            Require(process.SessionId == Process.GetCurrentProcess().SessionId, "SOLIDWORKS PID " + targetPid + " is in another Windows session.");
            if (app != null) return;
            bool complete;
            object o = Rot.Find("SolidWorks_PID_" + targetPid, out complete, targetPid);
            Require(o != null, "SolidWorks_PID_" + targetPid + " not found in the Running Object Table (still starting, or bridge/SOLIDWORKS integrity levels differ: run both non-elevated).");
            var candidate = (ISldWorks)o;
            Require(candidate.GetProcessID() == targetPid, "ROT object does not match PID " + targetPid + ".");
            Require(candidate.StartupProcessCompleted, "SOLIDWORKS startup has not completed (launch_complete=" + complete + ").");
            frame = new IntPtr(((IFrame)candidate.Frame()).GetHWndx64());
            pid = targetPid;
            app = candidate;
        }
    }

    public int TargetPid { get { return targetPid; } }
}
