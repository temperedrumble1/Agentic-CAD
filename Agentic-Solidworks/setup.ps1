[CmdletBinding()]
param(
    [string]$Python = (Join-Path $env:LOCALAPPDATA 'Phase0SolidWorks\Python313\python.exe'),
    [switch]$InstallEmbeddedPython
)

$ErrorActionPreference = 'Stop'
if (!(Test-Path -LiteralPath $Python)) {
    if (!$InstallEmbeddedPython) {
        throw 'Provide -Python with a Python 3.10+ executable, or add -InstallEmbeddedPython.'
    }
    $archive = Join-Path $env:TEMP ("phase0-python-" + [Guid]::NewGuid().ToString('N') + ".zip")
    $staging = Join-Path $env:TEMP ("phase0-python-" + [Guid]::NewGuid().ToString('N'))
    Invoke-WebRequest 'https://www.python.org/ftp/python/3.13.7/python-3.13.7-embed-amd64.zip' -OutFile $archive
    Expand-Archive -LiteralPath $archive -DestinationPath $staging
    foreach ($name in 'python.exe','python3.dll','python313.dll') {
        $signature = Get-AuthenticodeSignature (Join-Path $staging $name)
        if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'CN=Python Software Foundation') {
            throw "Python binary signature validation failed: $name"
        }
    }
    $destination = Split-Path -Parent $Python
    New-Item -ItemType Directory -Force -Path $destination | Out-Null
    Copy-Item -Path (Join-Path $staging '*') -Destination $destination
    Remove-Item -LiteralPath $archive
}
$Python = (Resolve-Path -LiteralPath $Python).Path
& $Python -c 'import sys; assert sys.version_info >= (3,10), sys.version'
if ($LASTEXITCODE) { throw 'Python version check failed.' }
& (Join-Path $PSScriptRoot 'build.ps1')
$server = Join-Path $PSScriptRoot 'mcp_server.py'
codex mcp add solidworks_phase0 -- $Python $server
if ($LASTEXITCODE) { throw 'Codex MCP registration failed.' }
codex mcp get solidworks_phase0

