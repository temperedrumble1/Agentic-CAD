[CmdletBinding()]
param([string]$InteropDirectory = "$env:ProgramFiles\SOLIDWORKS Corp\SOLIDWORKS\api\redist")
# Compila el puente v3.2 (modo PID) en broker\test_bin\ SIN tocar bin\ (el puente clasico puede estar en uso por otro agente).
# No contacta a SolidWorks: solo lee las DLL de interop instaladas.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (!(Test-Path -LiteralPath $compiler)) { throw "x64 Framework csc.exe not found: $compiler" }
$bin = (New-Item -ItemType Directory -Force -Path (Join-Path $PSScriptRoot 'test_bin')).FullName
$target = Join-Path $bin 'Phase0Bridge.exe'
if (Get-Process Phase0Bridge -ErrorAction SilentlyContinue | Where-Object Path -eq $target) {
    throw 'Hay un puente de prueba corriendo desde test_bin; detengalo antes de recompilar.'
}
$references = @('SolidWorks.Interop.sldworks.dll','SolidWorks.Interop.swconst.dll','SolidWorks.Interop.swmotionstudy.dll') | ForEach-Object {
    $installed = Join-Path $InteropDirectory $_
    if (!(Test-Path -LiteralPath $installed)) { throw "Installed interop not found: $installed" }
    Copy-Item -LiteralPath $installed -Destination $bin
    '/reference:' + (Join-Path $bin $_)
}
$sources = @(Get-ChildItem -LiteralPath (Join-Path $root 'bridge') -Filter *.cs -File | ForEach-Object FullName)
& $compiler /nologo /platform:x64 /target:exe /optimize+ /reference:System.Web.Extensions.dll /reference:System.Windows.Forms.dll "/out:$target" @references @sources
if ($LASTEXITCODE) { throw "C# compilation failed: $LASTEXITCODE" }
Write-Output "OK $target"
