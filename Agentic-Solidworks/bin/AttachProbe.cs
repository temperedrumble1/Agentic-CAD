using System;
using System.Diagnostics;
using System.Runtime.InteropServices;
using SolidWorks.Interop.sldworks;
class Probe {
  [STAThread] static void Main() {
    foreach(var p in Process.GetProcessesByName("SLDWORKS"))
      Console.WriteLine("candidate " + p.Id + " session " + p.SessionId + " hwnd " + p.MainWindowHandle);
    try {
      var sw=(ISldWorks)Marshal.GetActiveObject("SldWorks.Application");
      Console.WriteLine("ROT " + sw.GetProcessID() + " " + sw.RevisionNumber() + " startup=" + sw.StartupProcessCompleted + " frame=" + ((IFrame)sw.Frame()).GetHWndx64());
    } catch(Exception e) { Console.WriteLine(e); System.Environment.ExitCode=1; }
  }
}

