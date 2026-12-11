using System;
using System.Collections;
using System.Collections.Generic;
using System.Linq;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;
using SolidWorks.Interop.swmotionstudy;

// P6 (2026-11-18): Motion Study con motor rotatorio a velocidad constante. Prueba de humo, ver LEEME_CAD.
internal sealed partial class Cad
{
    // motion.run {path, component, face_index, speed (valor tal cual lo recibe ConstantSpeedMotor), duration_s, study_type?, avi_path?}
    private object MotionRun(ModelDoc2 doc, Dictionary<string, object> args)
    {
        var log = new List<string>();
        object mgrObj = doc.Extension.GetMotionStudyManager();
        Require(mgrObj != null, "GetMotionStudyManager returned null (Motion add-in not loaded?).");
        var mgr = (IMotionStudyManager)mgrObj;
        log.Add("studies_before=" + mgr.GetMotionStudyCount());
        IMotionStudy study = mgr.CreateMotionStudy();
        Require(study != null, "CreateMotionStudy returned null.");
        study.Name = "Estudio_" + DateTime.Now.ToString("HHmmss");
        int type = args.ContainsKey("study_type") ? Convert.ToInt32(args["study_type"]) : (int)swMotionStudyType_e.swMotionStudyTypeAssembly;
        study.StudyType = type;
        study.Activate();
        log.Add("study=" + study.Name + " type=" + study.StudyType);
        var comp = FindComponent(doc, Text(args, "component"));
        var faces = FacesOf(comp);
        int idx = Convert.ToInt32(args["face_index"]);
        doc.ClearSelection2(true);
        SelectData sd = ((ISelectionMgr)doc.SelectionManager).CreateSelectData();
        Require(((IEntity)faces[idx]).Select4(false, sd), "Could not select face for motor.");
        var motor = (ISimulationMotorFeatureData)study.CreateDefinition((int)swFeatureNameID_e.swFmAEMRotationalMotor);
        Require(motor != null, "CreateDefinition(rotational motor) returned null.");
        // v3.6: la cara se toma de la seleccion (contexto de ensamble) y se fijan tipo de movimiento/accionamiento/magnitud;
        // si CreateFeature devuelve null se reintenta con variantes y se registra cada intento.
        object selFace = ((ISelectionMgr)doc.SelectionManager).GetSelectedObject6(1, -1) ?? faces[idx];
        double speed = Number(args, "speed");
        object feat = null;
        for (int attempt = 0; attempt < 4 && feat == null; attempt++)
        {
            try
            {
                if (attempt > 0)
                {
                    doc.ClearSelection2(true);
                    ((IEntity)faces[idx]).Select4(false, sd);
                    selFace = ((ISelectionMgr)doc.SelectionManager).GetSelectedObject6(1, -1) ?? faces[idx];
                    motor = (ISimulationMotorFeatureData)study.CreateDefinition((int)swFeatureNameID_e.swFmAEMRotationalMotor);
                }
                motor.Location = selFace;
                if (attempt != 2) motor.DirectionReference = selFace;
                if (attempt >= 1)
                {
                    motor.MotionType = (int)swSimulationMotorMotionType_e.swSimulationMotorMotion_Constant;
                    motor.DriveType = (int)swSimulationMotorDriveType_e.swSimulationMotorDrive_Velocity;
                    motor.Magnitude = speed * 2 * Math.PI / 60.0;   // rad/s
                }
                if (attempt != 3) motor.ConstantSpeedMotor(speed);
                feat = study.CreateFeature(motor);
                log.Add("motor attempt " + attempt + " -> " + (feat != null));
            }
            catch (Exception ex) { log.Add("motor attempt " + attempt + " ex: " + ex.Message); }
        }
        log.Add("motor_feature=" + (feat != null));
        doc.ClearSelection2(true);
        study.SetDuration(Positive(args, "duration_s"));
        log.Add("Calculate=" + study.Calculate());
        log.Add("calculated; time=" + study.GetTime() + " duration=" + study.GetDuration());
        var poses = new List<object>();
        // v3.6 (2026-12-02): la lista de vigilancia venia fija de otro proyecto ("E09-1", "E08-1") y fallaba en cualquier otro ensamble.
        var watchList = new List<string> { Text(args, "component") };
        IEnumerable wl = args.ContainsKey("watch") ? args["watch"] as IEnumerable : null;
        if (wl != null && !(args["watch"] is string))
            foreach (object o in wl) if (o != null) watchList.Add(o.ToString());
        string[] watch = watchList.Distinct().ToArray();
        Func<string, double[]> pose = n => (double[])FindComponent(doc, n).Transform2.ArrayData;
        var t0 = watch.ToDictionary(n => n, pose);
        study.SetTime(study.GetDuration());
        doc.GraphicsRedraw2();
        foreach (string n in watch)
        {
            var t1 = pose(n); var r0 = t0[n];
            // angulo relativo alrededor de Z mundial (ArrayData rotacion por columnas)
            double[][] R0 = { new[] { r0[0], r0[3], r0[6] }, new[] { r0[1], r0[4], r0[7] }, new[] { r0[2], r0[5], r0[8] } };
            double[][] R1 = { new[] { t1[0], t1[3], t1[6] }, new[] { t1[1], t1[4], t1[7] }, new[] { t1[2], t1[5], t1[8] } };
            double m00 = 0, m10 = 0;
            for (int k = 0; k < 3; k++) { m00 += R1[0][k] * R0[0][k]; m10 += R1[1][k] * R0[0][k]; }
            poses.Add(new { component = n, rot_z_deg_at_end_vs_start = Math.Round(Math.Atan2(m10, m00) * 180 / Math.PI, 3) });
        }
        log.Add("time_after_SetTime=" + study.GetTime());
        string avi = OptText(args, "avi_path");
        bool aviOk = false;
        if (avi != null)
        {
            string aviFull = Local(avi);
            NewPath(aviFull);
            AVIParameter p = (AVIParameter)mgr.CreateAVIParameter();
            p.ScreenWidth = 800; p.ScreenHeight = 600; p.FramePerSecond = 15; p.SaveEntireAnimation = true;
            p.StartTime = 0; p.EndTime = study.GetDuration(); p.RendererType = 0; p.OutputType = 0;
            study.SetTime(0);
            log.Add("SaveToAVI=" + study.SaveToAVI(aviFull, p));
            aviOk = System.IO.File.Exists(aviFull);
            log.Add("avi=" + aviFull + " exists=" + aviOk);
        }
        return new { log, poses, study = study.Name, avi_created = aviOk };
    }
}
