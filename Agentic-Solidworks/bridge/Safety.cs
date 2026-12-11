using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

// P0 (2026-11-18): estabilidad. Limite de documentos visibles, CommandInProgress, cierre seguro, estado/handles.
internal sealed partial class Cad
{
    private const int MaxVisibleDocs = 3;

    private int VisibleCount() { return Documents().Count(d => d.Visible); }

    private void RequireNoCommand()
    {
        Require(!app.CommandInProgress, "SOLIDWORKS reports CommandInProgress (a UI command is running). Wait and retry; nothing was executed.");
    }

    // Antes de abrir/crear un documento con ventana: nunca mas de MaxVisibleDocs.
    private void RequireRoom(string what)
    {
        if (hiddenMode) return;
        int visible = VisibleCount();
        Require(visible < MaxVisibleDocs, "Refused (" + what + "): " + visible + " visible documents already open (max " + MaxVisibleDocs + "). Close some first.");
    }

    private static void ReleaseCom(object o)
    {
        try { if (o != null && Marshal.IsComObject(o)) Marshal.ReleaseComObject(o); } catch { }
    }

    private object DocumentsStatus()
    {
        var docs = Documents();
        Process p = null;
        try { p = Process.GetProcessById(pid); } catch { }
        return new
        {
            command_in_progress = app.CommandInProgress,
            loaded = docs.Length,
            visible = docs.Count(d => d.Visible),
            owned = owned.Count,
            max_visible = MaxVisibleDocs,
            dirty = docs.Where(d => d.GetSaveFlag()).Select(d => d.GetTitle()).ToArray(),
            documents = docs.Select(d => new { title = d.GetTitle(), type = ((swDocumentTypes_e)d.GetType()).ToString(), visible = d.Visible, dirty = d.GetSaveFlag(), owned = Owned(d.GetPathName(), d) }).ToArray(),
            sw_handles = p == null ? (int?)null : p.HandleCount,
            sw_working_set_mb = p == null ? (long?)null : p.WorkingSet64 / (1024 * 1024),
            bridge_managed_mb = GC.GetTotalMemory(false) / (1024 * 1024)
        };
    }

    // Guarda si esta sucio (solo documentos del puente) y cierra.
    private object CloseSafe(ModelDoc2 doc, string path)
    {
        Require(Owned(path, doc), "close_safe only closes documents owned by this bridge.");
        bool saved = false;
        if (doc.GetSaveFlag() && !doc.IsOpenedReadOnly())
        {
            int e = 0, w = 0;
            Require(doc.Save3(Silent, ref e, ref w) && e == 0, "Save before close failed. Error mask: " + e);
            saved = true;
        }
        string title = doc.GetTitle();
        app.CloseDoc(title);
        bool stillOpen = Documents().Any(d => ReferenceEquals(d, doc));
        owned.Remove(path);
        ReleaseCom(doc);
        GC.Collect(); GC.WaitForPendingFinalizers();
        Require(!stillOpen, "Document remains open: " + title);
        return new { path, closed = true, saved_before_close = saved };
    }

    // Cierra todos los documentos del puente (planos, ensambles, luego piezas) guardando si estan sucios.
    private object CloseAllOwned()
    {
        var closed = new List<string>();
        var order = new[] { swDocumentTypes_e.swDocDRAWING, swDocumentTypes_e.swDocASSEMBLY, swDocumentTypes_e.swDocPART };
        foreach (var kind in order)
            foreach (var kv in owned.ToArray())
            {
                ModelDoc2 d = Find(kv.Key);
                if (d == null) { owned.Remove(kv.Key); continue; }
                if (d.GetType() != (int)kind) continue;
                CloseSafe(d, kv.Key);
                closed.Add(Path.GetFileName(kv.Key));
            }
        return new { closed, remaining = Documents().Length };
    }

    // Cierra SIN guardar y sin dialogo (QuitDoc). Restringido a carpetas cad\R3 y cad\R2\piezasB.
    private object CloseDiscard(string path)
    {
        string dir = Path.GetDirectoryName(path) + Path.DirectorySeparatorChar;
        string r3 = Path.GetFullPath(Path.Combine(root, "..", "..", "cad", "R3")) + Path.DirectorySeparatorChar;
        string piezasB = Path.GetFullPath(Path.Combine(root, "..", "..", "cad", "R2", "piezasB")) + Path.DirectorySeparatorChar;
        Require(dir.StartsWith(r3, StringComparison.OrdinalIgnoreCase) || dir.StartsWith(piezasB, StringComparison.OrdinalIgnoreCase),
            "close_discard is restricted to cad\\R3 and cad\\R2\\piezasB.");
        var closed = new List<string>();
        foreach (ModelDoc2 d in Documents().OrderBy(x => x.GetType() == (int)swDocumentTypes_e.swDocPART ? 1 : 0).ToArray())
        {
            string p = d.GetPathName() ?? "";
            string title = d.GetTitle();
            if (p.Length > 0 && !File.Exists(p) && title.EndsWith(".step", StringComparison.OrdinalIgnoreCase) && dir.EndsWith("R3" + Path.DirectorySeparatorChar + "src" + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
            { app.QuitDoc(p); closed.Add(title); continue; }    // resto en memoria de una importacion STEP fallida (el archivo nunca se guardo)
            if (p.Length == 0 && dir.EndsWith("R3" + Path.DirectorySeparatorChar + "src" + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
            {
                // restos sin ruta de importaciones STEP fallidas: titulo "X.step" o "X" con X.step en cad\R3\src
                string bare = Path.GetFileNameWithoutExtension(title);
                if (title.EndsWith(".step", StringComparison.OrdinalIgnoreCase) || File.Exists(Path.Combine(dir, bare + ".step")))
                { app.QuitDoc(title); closed.Add(title); }
                continue;
            }
            if (!p.StartsWith(dir, StringComparison.OrdinalIgnoreCase)) continue;
            app.QuitDoc(p);
            owned.Remove(p);
            closed.Add(title);
        }
        GC.Collect(); GC.WaitForPendingFinalizers();
        return new { folder = dir, closed, loaded_now = Documents().Length };
    }
}
