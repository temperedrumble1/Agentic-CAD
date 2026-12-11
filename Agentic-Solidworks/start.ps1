[CmdletBinding()]
param([switch]$LaunchSolidWorks, [string]$Proyecto = 'proyecto_1')

$ErrorActionPreference = 'Stop'
# herramienta\puente_sw -> raiz del repo = dos niveles arriba; $Proyecto relativo a la raiz del repo (o absoluto)
$repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$raizProyecto = if ([IO.Path]::IsPathRooted($Proyecto)) { $Proyecto } else { Join-Path $repo $Proyecto }
$session = [Diagnostics.Process]::GetCurrentProcess().SessionId
if ($session -eq 0) { throw 'Run in the interactive SOLIDWORKS Windows session.' }
if ($LaunchSolidWorks -and !(Get-Process SLDWORKS -ErrorAction SilentlyContinue)) {
    $solidworks = Join-Path $env:ProgramFiles 'SOLIDWORKS Corp\SOLIDWORKS\SLDWORKS.exe'
    Start-Process -FilePath $solidworks
}
$exe = Join-Path $PSScriptRoot 'bin\Phase0Bridge.exe'
if (!(Test-Path -LiteralPath $exe)) { throw 'Run herramienta\puente_sw\build.ps1 first.' }
# El puente confina la escritura a esta carpeta y resuelve "@cad/<tag>/" como <proyecto>\cad\<tag> (sandbox\..\..\cad\<tag>).
$sandbox = Join-Path $raizProyecto 'cad\sandbox_puente'
New-Item -ItemType Directory -Force -Path $sandbox | Out-Null
$logs = Join-Path $PSScriptRoot 'logs'
New-Item -ItemType Directory -Force -Path $logs | Out-Null
$stamp = [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssffff')
$process = Start-Process -FilePath $exe -ArgumentList @('"' + $sandbox + '"', "phase0-solidworks-$session") -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logs "bridge-$stamp.out.log") -RedirectStandardError (Join-Path $logs "bridge-$stamp.err.log") -PassThru
Start-Sleep -Milliseconds 500
$process.Refresh()
if ($process.HasExited) { throw "Bridge exited ($($process.ExitCode)). See herramienta\puente_sw\logs\bridge-$stamp.err.log." }
"Bridge PID $($process.Id) in Windows session $session"

