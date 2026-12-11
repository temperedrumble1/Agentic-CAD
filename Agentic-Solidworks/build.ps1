[CmdletBinding()]
param([string]$InteropDirectory = "$env:ProgramFiles\SOLIDWORKS Corp\SOLIDWORKS\api\redist")

$ErrorActionPreference = 'Stop'
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (!(Test-Path -LiteralPath $compiler)) { throw "x64 Framework csc.exe not found: $compiler" }
$bin = (New-Item -ItemType Directory -Force -Path (Join-Path $PSScriptRoot 'bin')).FullName
$target = Join-Path $bin 'Phase0Bridge.exe'
if (Get-Process Phase0Bridge -ErrorAction SilentlyContinue | Where-Object Path -eq $target) {
    throw 'Stop this bridge through mcp_server.py stop before rebuilding.'
}
$references = @('SolidWorks.Interop.sldworks.dll','SolidWorks.Interop.swconst.dll','SolidWorks.Interop.swmotionstudy.dll') | ForEach-Object {
    $installed = Join-Path $InteropDirectory $_
    if (!(Test-Path -LiteralPath $installed)) { throw "Installed interop not found: $installed" }
    Copy-Item -LiteralPath $installed -Destination $bin
    '/reference:' + (Join-Path $bin $_)
}
$sources = @(Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot 'bridge') -Filter *.cs -File | ForEach-Object FullName)
& $compiler /nologo /platform:x64 /target:exe /optimize+ /reference:System.Web.Extensions.dll /reference:System.Windows.Forms.dll "/out:$target" @references @sources
if ($LASTEXITCODE) { throw "C# compilation failed: $LASTEXITCODE" }

