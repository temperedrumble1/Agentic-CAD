using System;
using System.Collections.Generic;
using System.Linq;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

// v3.7: auditoria geometrica nativa (Herramientas > Evaluar > Comprobar): IBody2.Check3 por solido, caras y tipo de cuerpo.
internal sealed partial class Cad
{
    private static object CheckBodies(ModelDoc2 doc)
    {
        var part = doc as IPartDoc;
        Require(part != null, "geometry.check_bodies needs a part document.");
        var all = part.GetBodies2((int)swBodyType_e.swAllBodies, false) as object[] ?? new object[0];
        var rows = new List<object>(); int faults = 0, sheets = 0;
        foreach (IBody2 b in all.Cast<IBody2>())
        {
            bool solid = b.GetType() == (int)swBodyType_e.swSolidBody; if (!solid) sheets++;
            var f = b.Check3 as IFaultEntity; int n = f == null ? 0 : f.Count; faults += n;
            var codes = new List<string>();
            for (int i = 0; i < Math.Min(n, 20); i++)
            {
                string where = ""; var face = f.Entity[i] as IFace2;
                if (face != null) { var bx = face.GetBox() as double[]; if (bx != null) where = " face@" + string.Join(",", Enumerable.Range(0, 3).Select(k => Math.Round((bx[k] + bx[k + 3]) * 500, 2).ToString(System.Globalization.CultureInfo.InvariantCulture))) + "mm"; }
                codes.Add(((swFaultEntityErrorCode_e)f.ErrorCode[i]) + where);
            }
            rows.Add(new { body = b.Name, solid, faces = b.GetFaceCount(), faults = n, codes });
        }
        return new { bodies = all.Length, sheets, faults, detail = rows };
    }
}
