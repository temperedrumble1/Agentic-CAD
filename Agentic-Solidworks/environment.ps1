[CmdletBinding()]
param()

$reports = Join-Path $PSScriptRoot 'logs'
New-Item -ItemType Directory -Force -Path $reports | Out-Null
$sw = Join-Path $env:ProgramFiles 'SOLIDWORKS Corp\SOLIDWORKS'
$fx = 'HKLM:\SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full'
$program32 = [Environment]::GetEnvironmentVariable('ProgramFiles(x86)')
$ref = Join-Path $program32 'Reference Assemblies\Microsoft\Framework\.NETFramework'
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$frameworkMsbuild = Join-Path (Split-Path -Parent $compiler) 'MSBuild.exe'
$vswhere = Join-Path $program32 'Microsoft Visual Studio\Installer\vswhere.exe'
$py = Join-Path $env:LOCALAPPDATA 'Phase0SolidWorks\Python313\python.exe'
$firewall = try { @(Get-NetFirewallProfile -ErrorAction Stop | Select-Object Name,Enabled,DefaultInboundAction,DefaultOutboundAction) } catch { @{ error = $_.Exception.Message } }
$rules = try { @(Get-NetFirewallRule -DisplayName 'AgenticSW*' -ErrorAction Stop | Group-Object Enabled,Direction,Action | Select-Object Name,Count) } catch { @{ error = $_.Exception.Message } }
$listeners = try {
    @(Get-NetTCPConnection -State Listen -ErrorAction Stop | Where-Object LocalPort -in 5000,58200,58201 | Select-Object LocalAddress,LocalPort,OwningProcess)
} catch { @{ error = $_.Exception.Message } }
$installedInterop = Get-ChildItem -LiteralPath (Join-Path $sw 'api\redist') -Filter 'SolidWorks.Interop.*.dll' -File
$data = [ordered]@{
    observed_utc = [DateTime]::UtcNow.ToString('o')
    windows = [Environment]::OSVersion.Version.ToString()
    windows_x64 = [Environment]::Is64BitOperatingSystem
    execution_session = [Diagnostics.Process]::GetCurrentProcess().SessionId
    solidworks_file = Join-Path $sw 'SLDWORKS.exe'
    solidworks_file_version = (Get-Item (Join-Path $sw 'SLDWORKS.exe')).VersionInfo.FileVersion
    solidworks_processes = @(Get-Process SLDWORKS -ErrorAction SilentlyContinue | Select-Object Id,SessionId,MainWindowTitle,Responding)
    solidworks_progid_clsid = (Get-ItemProperty 'Registry::HKEY_CLASSES_ROOT\SldWorks.Application\CLSID' -ErrorAction SilentlyContinue).'(default)'
    framework_release = (Get-ItemProperty $fx).Release
    framework_reference_targets = @(Get-ChildItem -LiteralPath $ref -Directory -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Name)
    framework_x64_compiler = @{ path = $compiler; version = (Get-Item $compiler).VersionInfo.FileVersion }
    framework_x64_msbuild = if (Test-Path -LiteralPath $frameworkMsbuild) { @{ path = $frameworkMsbuild; version = (Get-Item $frameworkMsbuild).VersionInfo.FileVersion } }
    vswhere_present = Test-Path -LiteralPath $vswhere
    msbuild_on_path = @(Get-Command msbuild -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source)
    dotnet_on_path = @(Get-Command dotnet -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source)
    python = if (Test-Path -LiteralPath $py) { @{ path = $py; version = (& $py --version); signature = (Get-AuthenticodeSignature $py).Status.ToString() } }
    codex_version = (& codex --version)
    installed_interop = @($installedInterop | ForEach-Object { @{ path = $_.FullName; assembly_version = [Reflection.AssemblyName]::GetAssemblyName($_.FullName).Version.ToString() } })
    licensing_services = @(Get-Service | Where-Object DisplayName -match 'FlexNet|SolidWorks.*Licens' | Select-Object Name,DisplayName,@{n='status';e={$_.Status.ToString()}})
    historical_port_listeners = @($listeners | Where-Object { $_ -ne $null })
    cad_type_libraries = @(Get-ChildItem -LiteralPath $sw -Filter *.tlb -File | Select-Object Name,Length)
    firewall_profiles = $firewall
    historical_firewall_rules = $rules
}
$target = Join-Path $reports 'environment.json'
$tmp = "$target.$PID.tmp"
$data | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $tmp -Encoding utf8
[IO.File]::Move($tmp, $target, $true)
$target

