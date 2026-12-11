<#
  Compila y ejecuta InspireAutomationController (controlador UIA/PostMessage dirigido
  para Altair Inspire). Ya NO referencia SolidWorks.

  Ejemplos:
    .\run-inspire.ps1 inspire-inspect <pid>
    .\run-inspire.ps1 inspire-uia-enum <pid>
    .\run-inspire.ps1 inspire-call <pid> <json_path>
    .\run-inspire.ps1 inspire-launch [exe]
    .\run-inspire.ps1 inspire-dialog-read <pid>
#>
param(
  [Parameter(ValueFromRemainingArguments=$true)][string[]]$Args
)
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$bin = Join-Path $root "bin\controller"
$exe = Join-Path $bin "InspireAutomationController.exe"
$csc = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$uia = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\WPF"
$src = Join-Path $root "InspireAutomationController.cs"
New-Item -ItemType Directory -Path $bin -Force | Out-Null
$refs = @(
  "/r:System.Web.Extensions.dll",
  "/r:System.Windows.Forms.dll",
  "/r:`"$(Join-Path $uia 'UIAutomationClient.dll')`"",
  "/r:`"$(Join-Path $uia 'UIAutomationTypes.dll')`""
)
$cmd = $csc + " /nologo /target:exe /out:`"$exe`" " + ($refs -join " ") + " `"$src`""
& cmd /c $cmd | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Controller compilation failed." }
& $exe @Args
