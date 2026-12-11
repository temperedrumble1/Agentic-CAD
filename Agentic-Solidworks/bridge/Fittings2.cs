using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

// Piezas parametricas simplificadas de la red R1 (pulgadas de entrada; Units/M() convierte a metros).
// Convencion de planos medida (probe 2026-11-11):  Alzado/Front (u,v)->(X,Y) normal +Z;  Planta/Top (u,v)->(X,-Z) normal +Y;
// Vista lateral/Right (u,v)->(-Z,Y) normal +X.
// Marcos locales: tubo +Z desde el origen; te: corrida en Z (centrada), ramal +X; piezas en linea (union, valvula, reduccion):
// eje Y centrado, vastago de valvula hacia +Z, flujo hacia +Y; codo: ver CreateElbow (puertos en (R,0,0) y (R cos t, 0, -R sin t)).
internal sealed partial class Cad
{
    private const double BoreClearanceIn = 0.004;   // holgura radial entre el tubo y el orificio del accesorio (unico punto)

    private static double Opt(Dictionary<string, object> args, string key, double fallback)
    {
        return args.ContainsKey(key) ? Number(args, key) : fallback;
    }

    // ---------------------------------------------------------------- te
    private object CreateTee(string path, Dictionary<string, object> args)
    {
        double od = Positive(args, "od_in"), ce = Positive(args, "center_to_end_in");
        double bore = od / 2 + BoreClearanceIn, ro = 0.75 * od;
        Require(ce > ro, "center_to_end_in must exceed the body radius.");
        return BuildPart(path, "tee", args, (doc, log) =>
        {
            BossExtrude(doc, log, FrontPlane, sk => Circle(sk, 0, 0, ro), 2 * ce, true, 0, false);
            BossExtrude(doc, log, RightPlane, sk => Circle(sk, 0, 0, ro), ce, false, 0, false);
            CutExtrude(doc, log, FrontPlane, sk => Circle(sk, 0, 0, bore), 2 * ce + 0.2, true, 0, false);
            CutExtrude(doc, log, RightPlane, sk => Circle(sk, 0, 0, bore), ce + 0.2, false, 0, false);
        }, new { od_in = od, center_to_end_in = ce, body_radius_in = ro, bore_radius_in = bore });
    }

    // ---------------------------------------------------------------- reduccion / buje
    private object CreateReducer(string path, Dictionary<string, object> args)
    {
        string kind = OptText(args, "kind") ?? "reducer";
        Require(kind == "reducer" || kind == "bushing", "kind must be reducer or bushing.");
        double odB = Positive(args, "od_big_in"), odS = Positive(args, "od_small_in"), len = Positive(args, "length_in");
        Require(odS < odB, "od_small_in must be smaller than od_big_in.");
        double bS = odS / 2 + BoreClearanceIn, bB = odB / 2 + BoreClearanceIn;
        return BuildPart(path, kind, args, (doc, log) =>
        {
            if (kind == "reducer")
            {
                double h = len / 2, rB = 0.75 * odB, rS = 0.75 * odS;
                RevolveRings(doc, log, new[] { bB, -h, rB, -0.1 * h }, new[] { bS, -0.1 * h, rS, h });
            }
            else
            {
                // buje: manguito macho (radio exterior = el del orificio de la te) con orificio del tubo menor; eje Y, cara en y_end.
                double yEnd = Opt(args, "y_end_in", len / 2), y0 = yEnd - len, rO = odB / 2;
                RevolveRings(doc, log, new[] { bS, y0, rO, yEnd });
            }
        }, new { kind, od_big_in = odB, od_small_in = odS, length_in = len });
    }

    // ---------------------------------------------------------------- union universal
    private object CreateUnion(string path, Dictionary<string, object> args)
    {
        double od = Positive(args, "od_in"), ff = Positive(args, "face_to_face_in");
        double b = od / 2 + BoreClearanceIn, h = ff / 2, re = 0.75 * od, rn = 1.0 * od;
        return BuildPart(path, "union", args, (doc, log) =>
        {
            RevolveRings(doc, log, new[] { b, -h, re, -0.4 * h }, new[] { b, -0.4 * h, rn, 0.4 * h }, new[] { b, 0.4 * h, re, h });
        }, new { od_in = od, face_to_face_in = ff });
    }

    // ---------------------------------------------------------------- valvula generica (compuerta, globo, retencion, pie)
    private object CreateValve(string path, Dictionary<string, object> args)
    {
        string variant = OptText(args, "variant");
        Require(variant == "gate" || variant == "globe" || variant == "check" || variant == "foot", "variant must be gate, globe, check or foot.");
        double od = Positive(args, "od_in"), ff = Positive(args, "face_to_face_in");
        double b = od / 2 + BoreClearanceIn, h = ff / 2, re = 0.80 * od;
        return BuildPart(path, "valve_" + variant, args, (doc, log) =>
        {
            double z0 = b + 0.05;
            switch (variant)
            {
                case "gate":
                {
                    double rc = 1.15 * od, hb = rc + 0.8 * od, hs = hb + 1.0 * od;
                    RevolveRings(doc, log, new[] { b, -h, re, h }, new[] { b, -0.6 * h, rc, 0.6 * h });
                    BossExtrude(doc, log, FrontPlane, sk => Circle(sk, 0, 0, 0.45 * od), hb - z0, false, z0, false);
                    BossExtrude(doc, log, FrontPlane, sk => Circle(sk, 0, 0, 0.12 * od), hs - hb + 0.05, false, hb - 0.05, false);
                    BossExtrude(doc, log, FrontPlane, sk => Circle(sk, 0, 0, 0.95 * od), 0.12 * od, false, hs - 0.12 * od, false);
                    break;
                }
                case "globe":
                {
                    double rg = 1.35 * od, hb = rg + 0.4 * od, hs = hb + 0.6 * od;
                    RevolveRings(doc, log, new[] { b, -h, re, h }, new[] { b, -0.55 * h, 0.8 * rg, 0.55 * h }, new[] { b, -0.3 * h, rg, 0.3 * h });
                    BossExtrude(doc, log, FrontPlane, sk => Circle(sk, 0, 0, 0.4 * od), hb - z0, false, z0, false);
                    BossExtrude(doc, log, FrontPlane, sk => Circle(sk, 0, 0, 0.1 * od), hs - hb + 0.05, false, hb - 0.05, false);
                    BossExtrude(doc, log, FrontPlane, sk => Circle(sk, 0, 0, 0.7 * od), 0.1 * od, false, hs - 0.1 * od, false);
                    break;
                }
                case "check":
                {
                    double rc = 1.1 * od, hc = rc + 0.5 * od;
                    RevolveRings(doc, log, new[] { b, -h, re, h }, new[] { b, -0.55 * h, rc, 0.55 * h });
                    BossExtrude(doc, log, FrontPlane, sk => Circle(sk, 0, 0, 0.8 * od), hc - z0, false, z0, false);
                    BossExtrude(doc, log, FrontPlane, sk => Circle(sk, 0, 0, 0.25 * od), 0.3 * od + 0.05, false, hc - 0.05, false);
                    break;
                }
                default: // foot: colador (cilindro grande) en el extremo de entrada (-Y)
                {
                    double rs = 1.5 * od, rb = 1.0 * od;
                    RevolveRings(doc, log, new[] { b, -h, rs, -0.15 * h }, new[] { b, -0.15 * h, rb, h });
                    BossExtrude(doc, log, FrontPlane, sk => Circle(sk, 0, 0, 0.35 * od), 0.5 * od, false, rb - 0.05, false);
                    break;
                }
            }
        }, new { variant, od_in = od, face_to_face_in = ff });
    }

    // ---------------------------------------------------------------- bomba (origen local = centro de la boca de succion, +X hacia la bomba)
    private object CreatePump(string path, Dictionary<string, object> args)
    {
        double length = Positive(args, "length_in"), halfW = Positive(args, "half_width_in");
        double dischX = Positive(args, "discharge_x_in"), dischZ = Positive(args, "discharge_z_in");
        double plinthDown = Positive(args, "plinth_down_in"), fl = Positive(args, "port_flange_radius_in");
        double bodyX0 = 2.4, bodyX1 = Positive(args, "body_end_x_in"), bodyHalfW = Positive(args, "body_half_width_in");
        Require(bodyX1 < length && dischX > bodyX0 && dischX < bodyX1, "Pump dimensions are inconsistent.");
        return BuildPart(path, "pump", args, (doc, log) =>
        {
            BossExtrude(doc, log, RightPlane, sk => Circle(sk, 0, 0, fl), bodyX0, false, 0, false);                       // brida de succion axial
            BossExtrude(doc, log, FrontPlane, sk => RectUV(sk, bodyX0, -bodyHalfW, bodyX1, bodyHalfW), 2 * bodyHalfW, true, 0, false); // cuerpo
            BossExtrude(doc, log, FrontPlane, sk => Circle(sk, dischX, 0, fl), dischZ - (bodyHalfW - 0.4), false, bodyHalfW - 0.4, false); // descarga superior
            BossExtrude(doc, log, FrontPlane, sk => RectUV(sk, bodyX1, -halfW, length, halfW), 6.0, true, 0, false);       // bloque motor
            BossExtrude(doc, log, FrontPlane, sk => RectUV(sk, 1.0, -halfW, length, halfW), plinthDown, false, 0, true);   // base (supuesto)
        }, new { length_in = length, discharge_x_in = dischX, discharge_z_in = dischZ });
    }

    // ---------------------------------------------------------------- tanque prismatico hueco cerrado con una boquilla
    // origen local: centro de la boquilla en la cara exterior de la pared (plano lateral X=0), z = 0 en el fondo; el cuerpo ocupa x in [-L,0].
    private object CreateTankBox(string path, Dictionary<string, object> args)
    {
        double L = Positive(args, "length_in"), W = Positive(args, "width_in"), H = Positive(args, "height_in"), w = Positive(args, "wall_in");
        double nz = Positive(args, "nozzle_z_in"), nOd = Positive(args, "nozzle_od_in");
        return BuildPart(path, "tank_box", args, (doc, log) =>
        {
            BossExtrude(doc, log, FrontPlane, sk => RectUV(sk, -L, -W / 2, 0, W / 2), H, false, 0, false);
            CutExtrude(doc, log, FrontPlane, sk => RectUV(sk, -L + w, -W / 2 + w, -w, W / 2 - w), H - 2 * w, false, w, false);
            CutExtrude(doc, log, RightPlane, sk => Circle(sk, -nz, 0, nOd / 2 + BoreClearanceIn), w + 1, false, 0, false);
        }, new { length_in = L, width_in = W, height_in = H, wall_in = w });
    }

    // ---------------------------------------------------------------- tanque cilindrico vertical hueco cerrado con dos boquillas laterales
    // origen local: centro del fondo. Boquilla 1 hacia -X a z1; boquilla 2 hacia -Y a z2.
    private object CreateTankCyl(string path, Dictionary<string, object> args)
    {
        double D = Positive(args, "diameter_in"), H = Positive(args, "height_in"), w = Positive(args, "wall_in");
        double z1 = Positive(args, "nozzle1_z_in"), od1 = Positive(args, "nozzle1_od_in");
        double z2 = Positive(args, "nozzle2_z_in"), od2 = Positive(args, "nozzle2_od_in");
        return BuildPart(path, "tank_cyl", args, (doc, log) =>
        {
            BossExtrude(doc, log, FrontPlane, sk => Circle(sk, 0, 0, D / 2), H, false, 0, false);
            CutExtrude(doc, log, FrontPlane, sk => Circle(sk, 0, 0, D / 2 - w), H - 2 * w, false, w, false);
            CutExtrude(doc, log, RightPlane, sk => Circle(sk, -z1, 0, od1 / 2 + BoreClearanceIn), D / 2 + 1, false, 0, false);
            CutExtrude(doc, log, TopPlane, sk => Circle(sk, 0, -z2, od2 / 2 + BoreClearanceIn), D / 2 + 1, false, 0, false);
        }, new { diameter_in = D, height_in = H, wall_in = w });
    }

    // ---------------------------------------------------------------- torre (4 patas + plataforma); origen local: centro, z = 0 en la base
    private object CreateTower(string path, Dictionary<string, object> args)
    {
        double leg = Positive(args, "leg_section_in"), off = Positive(args, "leg_offset_in"), Hl = Positive(args, "leg_height_in");
        double half = Positive(args, "platform_half_in"), t = Positive(args, "platform_thickness_in");
        return BuildPart(path, "tower", args, (doc, log) =>
        {
            BossExtrude(doc, log, FrontPlane, sk =>
            {
                foreach (int sx in new[] { -1, 1 })
                    foreach (int sy in new[] { -1, 1 })
                        RectUV(sk, sx * off - leg / 2, sy * off - leg / 2, sx * off + leg / 2, sy * off + leg / 2);
            }, Hl, false, 0, false);
            BossExtrude(doc, log, FrontPlane, sk => RectUV(sk, -half, -half, half, half), t, false, Hl, false);
        }, new { leg_height_in = Hl, platform_half_in = half });
    }

    // ---------------------------------------------------------------- losa (placa delgada; origen local = esquina SO, z in [0, t])
    private object CreateSlab(string path, Dictionary<string, object> args)
    {
        double L = Positive(args, "length_in"), W = Positive(args, "width_in"), t = Positive(args, "thickness_in");
        var holes = new List<double[]>();
        object raw;
        if (args.TryGetValue("holes", out raw))
        {
            var list = raw as IList;
            Require(list != null, "holes must be an array.");
            foreach (object item in list)
            {
                var a = item as IList;
                Require(a != null && a.Count == 3, "each hole is [x_in, y_in, radius_in].");
                holes.Add(new[] { Convert.ToDouble(a[0]), Convert.ToDouble(a[1]), Convert.ToDouble(a[2]) });
            }
        }
        return BuildPart(path, "slab", args, (doc, log) =>
        {
            BossExtrude(doc, log, FrontPlane, sk => RectUV(sk, 0, 0, L, W), t, false, 0, false);
            if (holes.Count > 0)
                CutExtrude(doc, log, FrontPlane, sk => { foreach (var hole in holes) Circle(sk, hole[0], hole[1], hole[2]); }, t + 1, false, 0, false);
        }, new { length_in = L, width_in = W, thickness_in = t, holes = holes.Count });
    }
}
