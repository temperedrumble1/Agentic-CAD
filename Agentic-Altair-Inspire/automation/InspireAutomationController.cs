using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Automation;
using System.Windows.Forms;

class InspireAutomationController
{
    const int WM_COMMAND = 0x111;
    const int BM_CLICK = 0xF5;
    static readonly JavaScriptSerializer Serializer = new JavaScriptSerializer { MaxJsonLength = 10*1024*1024 };
    
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumWindowsProc lpEnumFunc,IntPtr lParam);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr hwnd);
    [DllImport("user32.dll")] static extern int GetWindowThreadProcessId(IntPtr hwnd,out int pid);
    [DllImport("user32.dll")] static extern int GetClassName(IntPtr hwnd,StringBuilder lpClassName,int nMaxCount);
    [DllImport("user32.dll")] static extern int GetWindowText(IntPtr hwnd,StringBuilder lpString,int nMaxCount);
    [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr hwnd,EnumChildWindowsProc lpEnumFunc,IntPtr lParam);
    [DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr hWnd,int Msg,int wParam,int lParam);
    delegate bool EnumWindowsProc(IntPtr hwnd,IntPtr lParam);
    delegate bool EnumChildWindowsProc(IntPtr hwnd,IntPtr lParam);
    
    static List<IntPtr> ModalHandles(Process p){
        var res=new List<IntPtr>();
        if(p==null||p.HasExited) return res;
        EnumWindows((hwnd,lParam)=>{
            if(IsWindowVisible(hwnd)){
                int pid; GetWindowThreadProcessId(hwnd,out pid);
                if(pid==p.Id){
                    StringBuilder cls=new StringBuilder(256);
                    GetClassName(hwnd,cls,256);
                    if(cls.ToString()=="#32770") res.Add(hwnd);
                }
            }
            return true;
        },IntPtr.Zero);
        return res;
    }
    
    static Dictionary<string,object> DescribeModalUia(IntPtr window){
        try{
            var root=AutomationElement.FromHandle(window);
            if(root==null) return new Dictionary<string,object>{{"uia","root_null"}};
            var list=new List<string>();
            try{
                var desc=root.FindAll(TreeScope.Descendants,Condition.TrueCondition);
                foreach(AutomationElement el in desc){
                    try{var n=el.Current.Name??""; if(!string.IsNullOrEmpty(n)&&n.Length<512&&!list.Any(x=>x.Equals(n,StringComparison.OrdinalIgnoreCase))) list.Add(n);}catch{}
                    try{var vp=el.GetCurrentPropertyValue(ValuePattern.ValueProperty); if(vp!=null){var v=vp.ToString()??""; if(!string.IsNullOrEmpty(v)&&v.Length<512&&!list.Any(x=>x.Equals(v,StringComparison.OrdinalIgnoreCase))) list.Add(v);}}catch{}
                    try{object tpObj; if(el.TryGetCurrentPattern(TextPattern.Pattern,out tpObj)){var tp=(TextPattern)tpObj; var txt=tp.DocumentRange.GetText(8000); if(!string.IsNullOrEmpty(txt)){var parts=txt.Split(new char[]{'\r','\n'},StringSplitOptions.RemoveEmptyEntries); for(int k=0;k<parts.Length;k++){var s=parts[k]; if(s.Length<512) list.Add(s.Trim());}}}}catch{}
                }
            }catch{}
            return new Dictionary<string,object>{{"uia_flat",string.Join("\r\n",list.Take(250))},{"uia_count",list.Count},{"uia_text",list.Distinct(StringComparer.OrdinalIgnoreCase).Take(150).ToList()}};
        }catch(Exception e){ return new Dictionary<string,object>{{"uia_error",e.Message}};}
    }
    
    static Dictionary<string,object> DescribeModal(IntPtr window){
        if(window==IntPtr.Zero) return new Dictionary<string,object>{{"error","zero_window"}};
        StringBuilder sb=new StringBuilder(512); GetWindowText(window,sb,512);
        string title=sb.ToString();
        StringBuilder cls=new StringBuilder(128); GetClassName(window,cls,128);
        string wcls=cls.ToString();
        var dict=new Dictionary<string,object>{{"title",title},{"window_class",wcls},{"body_text",""},{"buttons",""},{"controls",""},{"disposition","HUMAN_REQUIRED"}};
        foreach(var kv in DescribeModalUia(window)) dict[kv.Key]=kv.Value;
        return dict;
    }
    
    static Dictionary<string,object> DialogRead(int pid){
        try{
            if(!IsInspireProcess(pid)) return new Dictionary<string,object>{{"ok",false},{"error","not_inspire_target"}};
            var p=Process.GetProcessById(pid);
            if(p.HasExited) return new Dictionary<string,object>{{"error","process_exited"}};
            var mods=ModalHandles(p);
            if(mods.Count==0) return new Dictionary<string,object>{{"has_modal",false},{"process_id",pid}};
            var mod=mods[0];
            var desc=DescribeModal(mod);
            desc["has_modal"]=true; desc["process_id"]=pid;
            return desc;
        }catch(Exception e){ return new Dictionary<string,object>{{"error",e.Message}};}
    }
    
    static Dictionary<string,object> DialogRespond(int pid,string btn){
        try{
            var p=Process.GetProcessById(pid);
            if(p.HasExited) return new Dictionary<string,object>{{"error","process_exited"}};
            var mods=ModalHandles(p);
            if(mods.Count==0) return new Dictionary<string,object>{{"ok",false},{"reason","no_modal"}};
            var mod=mods[0];
            EnumChildWindows(mod,(hwnd,l)=>{
                StringBuilder txt=new StringBuilder(256); GetWindowText(hwnd,txt,256);
                if(txt.ToString().Equals(btn,StringComparison.OrdinalIgnoreCase)){ SendMessage(hwnd,BM_CLICK,0,0); return false; }
                return true;
            },IntPtr.Zero);
            return new Dictionary<string,object>{{"ok",true}};
        }catch(Exception e){ return new Dictionary<string,object>{{"error",e.Message}};}
    }
    
    static Dictionary<string,object> InspireLaunch(string exe){
        try{
            var psi=new ProcessStartInfo{ FileName=exe, UseShellExecute=true };
            var p=Process.Start(psi);
            return new Dictionary<string,object>{{"ok",true},{"pid",p.Id},{"exe",exe}};
        }catch(Exception e){ return new Dictionary<string,object>{{"ok",false},{"error",e.Message}};}
    }
    
    static Dictionary<string,object> InspireKill(int pid){
        try{ Process.GetProcessById(pid).Kill(); return new Dictionary<string,object>{{"ok",true}};}catch(Exception e){ return new Dictionary<string,object>{{"ok",false},{"error",e.Message}};}
    }
    
    static Dictionary<string,object> InspireRunPython(int pid, string scriptPath){
        try{
            var p=Process.GetProcessById(pid);
            if(p.HasExited) return new Dictionary<string,object>{{"error","process_exited"}};
            if(!File.Exists(scriptPath)) return new Dictionary<string,object>{{"ok",false},{"error","script_not_found"}};
            string altPy = Path.Combine(Path.GetDirectoryName(p.MainModule.FileName), "..", "..", "hwx", "bin", "win64", "common", "python", "python3.10", "win64", "python.exe");
            if(!File.Exists(altPy)) altPy = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Altair", "2026", "Inspire2026", "hwx", "bin", "win64", "common", "python", "python3.10", "win64", "python.exe");
            if(!File.Exists(altPy)) altPy = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Altair", "2026", "common", "python", "python3.10", "win64", "python.exe");
            if(File.Exists(altPy)){
                var psi=new ProcessStartInfo{ FileName=altPy, Arguments="\""+scriptPath+"\"", UseShellExecute=false, RedirectStandardOutput=true, RedirectStandardError=true };
                var pp=Process.Start(psi);
                pp.WaitForExit(60000);
                string outp=pp.StandardOutput.ReadToEnd()+pp.StandardError.ReadToEnd();
                return new Dictionary<string,object>{{"ok",true},{"altair_python",true},{"output",outp}};
            }
            return new Dictionary<string,object>{{"ok",false},{"error","altair_python_not_found"}};
        }catch(Exception e){ return new Dictionary<string,object>{{"ok",false},{"error",e.Message}};}
    }
    
    static Dictionary<string,object> InspireCall(int pid, string jsonPath){
        try{
            var p=Process.GetProcessById(pid);
            if(p.HasExited) return new Dictionary<string,object>{{"error","process_exited"}};
            if(!File.Exists(jsonPath)) return new Dictionary<string,object>{{"ok",false},{"error","json_not_found"}};
            string json=File.ReadAllText(jsonPath);
            var js=new JavaScriptSerializer();
            var payload=(Dictionary<string,object>)js.DeserializeObject(json);
            string cmdp=(string)payload["cmd"];
            if(cmdp=="exec"){
                string c=(string)payload["code"];
                string tmp=Path.Combine(Path.GetTempPath(),"insp_exec_"+Guid.NewGuid()+".py");
                File.WriteAllText(tmp,c);
                return InspireRunPython(pid,tmp);
            }
            return new Dictionary<string,object>{{"ok",false},{"error","unknown_cmd"}};
        }catch(Exception e){ return new Dictionary<string,object>{{"ok",false},{"error",e.Message}};}
    }
    
    static Dictionary<string,object> InspireInspect(int pid){
        try{
            var p=Process.GetProcessById(pid);
            if(p.HasExited) return new Dictionary<string,object>{{"error","process_exited"}};
            var mods=ModalHandles(p);
            var res=new Dictionary<string,object>{{"process_id",pid},{"has_modal",mods.Count>0},{"title",p.MainWindowTitle},{"process_name",p.ProcessName}};
            if(mods.Count>0) res["modal"]=DescribeModal(mods[0]);
            return res;
        }catch(Exception e){ return new Dictionary<string,object>{{"error",e.Message}};}
    }
    
    static Dictionary<string,object> UiaEnum(int pid){
        try{
            var p=Process.GetProcessById(pid);
            if(p.HasExited) return new Dictionary<string,object>{{"error","process_exited"}};
            var root=AutomationElement.FromHandle(p.MainWindowHandle);
            if(root==null) return new Dictionary<string,object>{{"error","root_null"}};
            var list=new List<Dictionary<string,object>>();
            try{
                var desc=root.FindAll(TreeScope.Descendants,new PropertyCondition(AutomationElement.IsEnabledProperty,true));
                foreach(AutomationElement el in Enumerable.Take(desc.OfType<AutomationElement>(),80)){
                    try{
                        list.Add(new Dictionary<string,object>{{"name",el.Current.Name??""},{"autid",el.Current.AutomationId??""},{"ctrl",el.Current.ControlType.ProgrammaticName??""},{"l",el.Current.LocalizedControlType??""}});
                    }catch{}
                }
            }catch{}
            return new Dictionary<string,object>{{"count",list.Count},{"elements",list}};
        }catch(Exception e){ return new Dictionary<string,object>{{"error",e.Message}};}
    }
    
    static Dictionary<string,object> UiaInvoke(int pid,string name){
        try{
            var p=Process.GetProcessById(pid);
            if(p.HasExited) return new Dictionary<string,object>{{"error","process_exited"}};
            var root=AutomationElement.FromHandle(p.MainWindowHandle);
            if(root==null) return new Dictionary<string,object>{{"error","root_null"}};
            var cond=new PropertyCondition(AutomationElement.NameProperty,name);
            var el=root.FindFirst(TreeScope.Descendants,cond);
            if(el==null) return new Dictionary<string,object>{{"ok",false},{"found",false}};
            object pat; if(el.TryGetCurrentPattern(InvokePattern.Pattern,out pat)){ ((InvokePattern)pat).Invoke(); return new Dictionary<string,object>{{"ok",true},{"action","invoke"}};}
            if(el.TryGetCurrentPattern(TogglePattern.Pattern,out pat)){ ((TogglePattern)pat).Toggle(); return new Dictionary<string,object>{{"ok",true},{"action","toggle"}};}
            return new Dictionary<string,object>{{"ok",false},{"reason","no_pattern"}};
        }catch(Exception e){ return new Dictionary<string,object>{{"ok",false},{"error",e.Message}};}
    }
    
    static void Main(string[] args){
        try{
            if(args.Length==0) return;
            string cmd=args[0];
            if(cmd=="inspire-launch"){ var exe=args.Length>1?args[1]:(Environment.GetEnvironmentVariable("ALTAIR_INSPIRE_EXEC") ?? System.IO.Path.Combine(Environment.GetEnvironmentVariable("ALTAIR_HOME") ?? "C:\\Program Files\\Altair\\2026", "Inspire2026\\hwx\\bin\\win64\\ExecWinEnvInsp.exe")); Console.WriteLine(Serializer.Serialize(InspireLaunch(exe))); return; }
            if(cmd=="inspire-kill"){ int pid=int.Parse(args[1]); Console.WriteLine(Serializer.Serialize(InspireKill(pid))); return; }
            if(cmd=="inspire-dialog-read"){ int pid=int.Parse(args[1]); Console.WriteLine(Serializer.Serialize(DialogRead(pid))); return; }
            if(cmd=="inspire-dialog-respond"){ int pid=int.Parse(args[1]); string btn=args[2]??""; Console.WriteLine(Serializer.Serialize(DialogRespond(pid,btn))); return; }
            if(cmd=="inspire-inspect"){ int pid=int.Parse(args[1]); Console.WriteLine(Serializer.Serialize(InspireInspect(pid))); return; }
            if(cmd=="inspire-run-python"){ int pid=int.Parse(args[1]); string sp=args.Length>2?args[2]:""; Console.WriteLine(Serializer.Serialize(InspireRunPython(pid,sp))); return; }
            if(cmd=="inspire-call"){ int pid=int.Parse(args[1]); string jf=args.Length>2?args[2]:""; Console.WriteLine(Serializer.Serialize(InspireCall(pid,jf))); return; }
            if(cmd=="inspire-uia-enum"){ int pid=int.Parse(args[1]); Console.WriteLine(Serializer.Serialize(UiaEnum(pid))); return; }
            if(cmd=="inspire-uia-click"){ int pid=int.Parse(args[1]); string name=args.Length>2?args[2]:""; Console.WriteLine(Serializer.Serialize(UiaInvoke(pid,name))); return; }
            if(cmd=="inspire-uia-invoke"){ int pid=int.Parse(args[1]); string name=args.Length>2?args[2]:""; Console.WriteLine(Serializer.Serialize(UiaInvoke(pid,name))); return; }
            if(cmd=="dialog-read"){ int pid=int.Parse(args[1]); Console.WriteLine(Serializer.Serialize(DialogRead(pid))); return; }
            if(cmd=="dialog-respond"){ int pid=int.Parse(args[1]); string btn=args[2]??""; Console.WriteLine(Serializer.Serialize(DialogRespond(pid,btn))); return; }
        }catch(Exception e){ Console.WriteLine(Serializer.Serialize(new Dictionary<string,object>{{"error",e.Message}}));}
    }
    
    // D7 (2026-10-10): método RESTAURADO. Su cuerpo estaba huérfano TRAS el cierre de la
    // clase (se había perdido el encabezado), de modo que el archivo no compilaba y la
    // llamada en DialogRead (línea 77) quedaba sin definición. Cuerpo original conservado.
    static bool IsInspireProcess(int pid){
        try{ var pr=Process.GetProcessById(pid); if(pr==null||pr.HasExited)return false; return true;}catch{return false;}
    }
}
