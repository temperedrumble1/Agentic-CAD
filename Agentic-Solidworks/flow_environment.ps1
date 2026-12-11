[CmdletBinding()]
param(
    [string]$InstallDirectory = "$env:ProgramFiles\SOLIDWORKS Corp\SOLIDWORKS Flow Simulation"
)

$ErrorActionPreference = 'Stop'
$reportDirectory = (New-Item -ItemType Directory -Force -Path (Join-Path $PSScriptRoot 'logs')).FullName
$targets = @(
    'API\flow simulation api sdk x64.exe',
    'binCFW\EFDApiSrv.exe',
    'binCFW\EFDApi.dll',
    'binCFW\EFDApi.tlb',
    'binCFW\EFDApiSrv.tlb',
    'binCFW\NIKAPI.tlb',
    'binCFW\floworks.tlb',
    'binCFW\FW03.dll',
    'binCFW\efdsolver.exe',
    'lang\english\CFWAPI.chm',
    'lang\english\docs\validations.pdf',
    'Validation Examples\03 - flow in pipes\smooth\pipe.sldasm',
    'Validation Examples\03 - flow in pipes\smooth\pipe.sldprt',
    'Validation Examples\03 - flow in pipes\smooth\cork.sldprt'
)

function Read-FileEvidence([string]$Path) {
    if (!(Test-Path -LiteralPath $Path -PathType Leaf)) {
        return [ordered]@{ path = $Path; exists = $false }
    }
    $file = Get-Item -LiteralPath $Path
    $evidence = [ordered]@{
        path = $file.FullName
        exists = $true
        bytes = $file.Length
        sha256 = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash
    }
    if ($file.Extension -in @('.exe', '.dll')) {
        $signature = Get-AuthenticodeSignature -LiteralPath $file.FullName
        $evidence.product_version = $file.VersionInfo.ProductVersion
        $evidence.signature_status = [string]$signature.Status
        $evidence.signature_subject = if ($signature.SignerCertificate) { $signature.SignerCertificate.Subject }
    }
    return $evidence
}

function Read-ComRegistration([string]$ProgId) {
    $key = "Registry::HKEY_CLASSES_ROOT\$ProgId\CLSID"
    if (!(Test-Path -LiteralPath $key)) {
        return [ordered]@{ prog_id = $ProgId; registered = $false }
    }
    $clsid = (Get-Item -LiteralPath $key).GetValue('')
    $registration = [ordered]@{ prog_id = $ProgId; registered = $true; clsid = $clsid }
    foreach ($item in @('InprocServer32', 'LocalServer32', 'TypeLib')) {
        $classKey = "Registry::HKEY_CLASSES_ROOT\CLSID\$clsid\$item"
        if (Test-Path -LiteralPath $classKey) {
            $registration[$item] = (Get-Item -LiteralPath $classKey).GetValue('')
        }
    }
    return $registration
}

$apps = @(Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*' -ErrorAction SilentlyContinue |
    Where-Object { $_.DisplayName -match 'Flow Simulation|Flow.*API SDK' } |
    Select-Object DisplayName, DisplayVersion, InstallLocation)
$legacy = Read-ComRegistration 'NIKCommonApi2.BaseApiObject'
$installedFiles = @($targets | ForEach-Object { Read-FileEvidence (Join-Path $InstallDirectory $_) })
if ($legacy.InprocServer32) { $installedFiles += Read-FileEvidence $legacy.InprocServer32 }
$result = [ordered]@{
    timestamp_utc = [DateTime]::UtcNow.ToString('o')
    source = 'File metadata and read-only Windows registration inspection'
    product = $apps
    files = $installedFiles
    internal_water_template = Read-FileEvidence (Join-Path $env:ProgramData 'COSMOS Applications\Flow Simulation 2025\template\Internal_Water.fwp')
    registrations = @(
        (Read-ComRegistration 'FloWorks.App'),
        $legacy,
        (Read-ComRegistration 'EFDApiSrv.EFDLauncher')
    )
    license_status = 'Requires live solver verification'
}
$destination = Join-Path $reportDirectory 'flow_environment.json'
$pending = "$destination.$([Guid]::NewGuid().ToString('N')).tmp"
[IO.File]::WriteAllText($pending, ($result | ConvertTo-Json -Depth 10), [Text.UTF8Encoding]::new($false))
if ([IO.File]::Exists($destination)) { [IO.File]::Replace($pending, $destination, $null) }
else { [IO.File]::Move($pending, $destination) }
Write-Output $destination

