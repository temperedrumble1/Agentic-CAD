using System;

// Unico punto de conversion de unidades del puente (entrada inglesa -> API SolidWorks en SI).
internal static class Units
{
    public const double MetersPerInch = 0.0254;
    public const double MetersPerFoot = 0.3048;
    public const double KilogramsPerPound = 0.45359237;

    public static double InToM(double inches) { return inches * MetersPerInch; }
    public static double FtToM(double feet) { return feet * MetersPerFoot; }
    public static double MToIn(double meters) { return meters / MetersPerInch; }
    public static double KgToLb(double kilograms) { return kilograms / KilogramsPerPound; }
    public static double DegToRad(double degrees) { return degrees * Math.PI / 180.0; }
    public static double RadToDeg(double radians) { return radians * 180.0 / Math.PI; }
}
