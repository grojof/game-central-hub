# Game Central Hub - Windows Server installer (2019, 2022, 2025, including Server Core)
# Run as Administrator from the project root:
#   powershell -ExecutionPolicy Bypass -File .\setup\setup-server.ps1 [-Offline]
#
# Every third-party file comes from prerequisites.json, verified by SHA256 and kept in
# <InstallRoot>\cache. The panel runs with its own embeddable Python in <InstallRoot>\python; no
# system Python is installed or used. Everything is obtained and the new runtime is built while the
# panel keeps running; only then is the service stopped (design D9 of change prerequisites-cache).
# Kept ASCII-only: Windows PowerShell 5.1 misreads UTF-8 without BOM.

[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSReviewUnusedParameter', '',
    Justification = 'The parameters are read by the functions below; the rule only checks the declaring scope')]
param(
    [string]$InstallRoot = "C:\gamehub",
    [string]$AppDir = "C:\gamehub\app",
    [string]$ServiceName = "gamehub_service",
    [string]$ServerCoreAppCompatSource = "",
    [string]$MediaFoundationSource = "",
    [int]$StartPort = 0,
    [switch]$Offline,
    [switch]$SkipVcRuntimeInstall,
    [switch]$SkipServerCoreAppCompatInstall,
    [switch]$SkipMediaFoundationInstall,
    [switch]$SkipDirectXInstall,
    [switch]$SkipServiceStart
)

$ErrorActionPreference = "Stop"
$script:ConfigPreserved = $false

# Write-Step/OK/Warn, the manifest, verified downloads, the cache and Invoke-Python (shared with deploy.ps1).
. (Join-Path $PSScriptRoot "prerequisites.ps1")

function Assert-Admin {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = [Security.Principal.WindowsPrincipal]::new($identity)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw "This installer must run as Administrator. Open PowerShell with 'Run as administrator' and try again."
    }
}

# ------------------------------------------------------- Visual C++ and DirectX (design D5, D6) --

# Where Windows keeps the 64-bit system DLLs games load; tests point it at a temporary folder.
$script:SystemDir = Join-Path $env:WINDIR "System32"
$script:VcRuntimeKeys = @(
    "HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\X64",
    "HKLM:\SOFTWARE\WOW6432Node\Microsoft\VisualStudio\14.0\VC\Runtimes\x64"
)
# Exit codes of the Visual C++ installer: restart needed, and "a newer version is installed".
$script:RestartExitCodes = @(3010, 1641)
$script:NewerInstalledExitCode = 1638

function Get-VcRuntimeVersion {
    # The installed Visual C++ 2015-2022 x64 runtime version, or $null when none is installed.
    $best = $null
    foreach ($key in $script:VcRuntimeKeys) {
        $values = Get-ItemProperty -LiteralPath $key -ErrorAction SilentlyContinue
        if (-not $values -or $values.Installed -ne 1 -or $null -eq $values.Major) { continue }
        $version = [version]::new([int]$values.Major, [int]$values.Minor, [int]$values.Bld, [int]$values.Rbld)
        if (-not $best -or $version -gt $best) { $best = $version }
    }
    return $best
}

function Test-VcRuntimeNeeded([string]$Minimum) {
    $installed = Get-VcRuntimeVersion
    return (-not $installed -or $installed -lt [version]$Minimum)
}

function Install-VcRuntime([string]$Installer) {
    Write-Step "Installing Microsoft Visual C++ Redistributable x64..."
    $process = Start-Process -FilePath $Installer -ArgumentList "/install /quiet /norestart" -Wait -PassThru -WindowStyle Hidden
    $code = $process.ExitCode
    $result = [pscustomobject]@{ RestartNeeded = $false; Failed = $false }
    if ($code -eq 0 -or $code -eq $script:NewerInstalledExitCode) {
        Write-OK "Visual C++ Runtime x64 installed"
    } elseif ($script:RestartExitCodes -contains $code) {
        $result.RestartNeeded = $true
        Write-Warn "Visual C++ Runtime x64 installed; Windows must restart to finish."
    } else {
        $result.Failed = $true
        Write-Warn ("The Visual C++ installer ended with code $code, so games may not start. The installation " +
            "goes on; run the installer again later, or install Visual C++ by hand (docs\games.md).")
    }
    return $result
}

function Test-DirectXNeeded {
    # The DirectX End-User Runtime files Unreal Engine games load; dsound.dll is part of Windows
    # itself, not of this package, and is only reported (Get-GamePrerequisiteReport).
    foreach ($dll in "d3dx9_43.dll", "xinput1_3.dll") {
        if (-not (Test-Path -LiteralPath (Join-Path $script:SystemDir $dll))) { return $true }
    }
    return $false
}

function Write-GamePrerequisiteReport([string]$Python, [string]$AppDir) {
    # What games still lack, from the panel's own checks (manage.py prerequisites, design D6): the
    # summary and the System page cannot disagree. A failure here never fails the installation.
    Write-Step "Checking what games need from Windows..."
    $run = Invoke-Python -Exe $Python -Arguments @((Join-Path $AppDir "manage.py"), "prerequisites")
    if ($run.ExitCode -ne 0) {
        Write-Warn "Could not check the game prerequisites. Open the System page of the panel to see them."
        return @()
    }
    return $run.Lines
}

function Install-DirectX([string]$Package) {
    # The pinned June 2010 offline package: extract, then run its setup silently. Nothing is ever
    # copied into the Windows folder by hand (spec "Game DLLs are checked, never copied").
    Write-Step "Installing the DirectX End-User Runtime (June 2010)..."
    $extractDir = Join-Path $env:TEMP "gamehub_dx_$PID"
    New-Item -ItemType Directory -Path $extractDir -Force | Out-Null
    try {
        $unpack = Start-Process -FilePath $Package -ArgumentList "/Q /T:$extractDir" -Wait -PassThru -WindowStyle Hidden
        if ($unpack.ExitCode -ne 0) {
            Write-Warn "The DirectX package could not be extracted (code $($unpack.ExitCode)); Unreal Engine games may not start."
            return
        }
        $setup = Start-Process -FilePath (Join-Path $extractDir "DXSETUP.exe") -ArgumentList "/silent" -Wait -PassThru -WindowStyle Hidden
        if ($setup.ExitCode -notin @(0, 3010)) {
            Write-Warn "DirectX setup ended with code $($setup.ExitCode); Unreal Engine games may not start."
        } else {
            Write-OK "DirectX End-User Runtime installed"
        }
    } finally {
        Remove-Item -LiteralPath $extractDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}

function Install-ServerCoreAppCompatibilityIfNeeded {
    Write-Step "Checking the Server Core App Compatibility feature..."

    $installationType = $null
    try {
        $installationType = (Get-ItemProperty -LiteralPath "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion" -Name InstallationType).InstallationType
    } catch { Write-Verbose "InstallationType not readable: $($_.Exception.Message)" }

    if ($installationType -notlike "*Server Core*") {
        Write-OK "Not a Server Core installation: App Compatibility is not needed"
        return $false
    }

    $capabilityName = "ServerCore.AppCompatibility~~~~0.0.1.0"
    $capability = Get-WindowsCapability -Online -Name $capabilityName -ErrorAction SilentlyContinue
    if ($capability -and $capability.State -eq "Installed") {
        Write-OK "Server Core App Compatibility is already installed"
        return $false
    }

    if ($SkipServerCoreAppCompatInstall) {
        Write-Warn "Server Core detected, but -SkipServerCoreAppCompatInstall was given: App Compatibility is not installed."
        Write-Warn "Unreal Engine games such as Windrose may fail on system DLLs such as OPENGL32.dll."
        return $false
    }

    Write-Warn "Server Core detected. Installing App Compatibility, which adds system DLLs Unreal Engine games need..."

    $result = $null
    if ($ServerCoreAppCompatSource) {
        $source = $ServerCoreAppCompatSource
        $mountedImage = $null

        if ($source.EndsWith(".iso", [System.StringComparison]::OrdinalIgnoreCase)) {
            if (-not (Test-Path -LiteralPath $source)) {
                throw "The ISO given in -ServerCoreAppCompatSource does not exist: $source"
            }
            $mountedImage = Mount-DiskImage -ImagePath $source -PassThru
            $driveLetter = ($mountedImage | Get-Volume).DriveLetter
            $source = "${driveLetter}:\LanguagesAndOptionalFeatures\"
        }

        try {
            $result = Add-WindowsCapability -Online -Name $capabilityName -Source $source -LimitAccess
        } finally {
            if ($mountedImage) {
                Dismount-DiskImage -ImagePath $ServerCoreAppCompatSource | Out-Null
            }
        }
    } else {
        $result = Add-WindowsCapability -Online -Name $capabilityName
    }

    if ($result.RestartNeeded) {
        Write-Warn "Server Core App Compatibility installed; Windows must restart to finish."
        return $true
    }

    Write-OK "Server Core App Compatibility installed"
    return $false
}

function Install-MediaFoundationIfNeeded {
    Write-Step "Checking Media Foundation (ResampleDmo.dll)..."

    $feature = Get-WindowsFeature -Name Server-Media-Foundation -ErrorAction SilentlyContinue
    if (-not $feature) {
        Write-Warn "The Server-Media-Foundation feature is not available on this system."
        return $false
    }

    if ($feature.InstallState -eq "Installed") {
        Write-OK "Media Foundation is already installed"
        return $false
    }

    if ($SkipMediaFoundationInstall) {
        Write-Warn "Media Foundation is missing, but -SkipMediaFoundationInstall was given: it is not installed."
        Write-Warn "Unreal Engine games such as Windrose may fail on ResampleDmo.dll."
        return $false
    }

    Write-Warn "Installing Media Foundation..."
    $result = if ($MediaFoundationSource) {
        Install-WindowsFeature -Name Server-Media-Foundation -Source $MediaFoundationSource
    } else {
        Install-WindowsFeature -Name Server-Media-Foundation
    }

    if (-not $result.Success) {
        throw "Could not install Server-Media-Foundation (exit code $($result.ExitCode))."
    }

    if ($result.RestartNeeded -eq "Yes") {
        Write-Warn "Media Foundation installed; Windows must restart to finish."
        return $true
    }

    Write-OK "Media Foundation installed"
    return $false
}

# ------------------------------------------------------ installation folder permissions (D8) --
# The panel and the games run as LocalSystem from inside the installation folder, so only
# Administrators and SYSTEM may change it (or read config.yaml and hub.db). Well-known SIDs keep
# this independent of the Windows language ("Administradores").
$script:AdministratorsSid = "S-1-5-32-544"
$script:SystemSid = "S-1-5-18"

function Assert-DedicatedInstallRoot([string]$Path) {
    # Refuses a drive root or a Windows, program or user profile folder (or one inside them): the
    # permissions below would lock everyone else out of it.
    $full = [IO.Path]::GetFullPath($Path).TrimEnd('\')
    $refuse = "The installation needs a folder of its own, such as C:\gamehub; $Path is not one, so nothing was changed."
    if ($full.Length -le 2 -or $full -ieq ([IO.Path]::GetPathRoot($full)).TrimEnd('\')) { throw $refuse }
    $system = @($env:WINDIR, $env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:ProgramData, (Join-Path $env:SystemDrive "Users"))
    foreach ($base in $system) {
        if (-not $base) { continue }
        $base = $base.TrimEnd('\')
        if ($full -ieq $base -or $full.StartsWith("$base\", [StringComparison]::OrdinalIgnoreCase)) { throw $refuse }
    }
}

function Invoke-AclTool([string[]]$Arguments) {
    # One mockable entry point; returns the exit code.
    & icacls @Arguments 2>&1 | Out-Null
    return $LASTEXITCODE
}

function Test-InstallRootAccess([string]$Path) {
    # True when the folder grants exactly Administrators and SYSTEM full control, inherited by its
    # contents, and inherits nothing from its parent.
    $acl = Get-Acl -LiteralPath $Path
    if (-not $acl.AreAccessRulesProtected) { return $false }
    $rules = @($acl.GetAccessRules($true, $true, [System.Security.Principal.SecurityIdentifier]))
    if ($rules.Count -ne 2) { return $false }
    $full = [System.Security.AccessControl.FileSystemRights]::FullControl
    $inherit = [System.Security.AccessControl.InheritanceFlags]"ContainerInherit, ObjectInherit"
    $sids = @()
    foreach ($rule in $rules) {
        if ($rule.AccessControlType -ne "Allow" -or ($rule.FileSystemRights -band $full) -ne $full -or $rule.InheritanceFlags -ne $inherit) {
            return $false
        }
        $sids += $rule.IdentityReference.Value
    }
    return (@($sids | Sort-Object) -join ",") -eq (@($script:SystemSid, $script:AdministratorsSid | Sort-Object) -join ",")
}

function Set-InstallRootAccess([string]$Path) {
    if (Test-InstallRootAccess -Path $Path) { return }
    Write-Step "Making $Path writable only by Administrators and SYSTEM..."
    Write-Warn "This is done once; on large game folders it can take a few minutes."
    $code = Invoke-AclTool -Arguments @($Path, "/inheritance:r", "/grant:r",
        "*$($script:AdministratorsSid):(OI)(CI)F", "*$($script:SystemSid):(OI)(CI)F")
    if ($code -ne 0) {
        throw "Could not set the permissions of $Path (icacls ended with code $code). Run the installer as Administrator."
    }
    # A file a local user created while the folder was open must not let them change its permissions.
    if ((Invoke-AclTool -Arguments @($Path, "/setowner", "*$($script:AdministratorsSid)", "/T", "/C", "/Q")) -ne 0) {
        Write-Warn "Some files in $Path could not be given to Administrators; they keep their owner."
    }
    if ((Invoke-AclTool -Arguments @((Join-Path $Path "*"), "/reset", "/T", "/C", "/Q")) -ne 0) {
        Write-Warn "The permissions of some files in $Path could not be reset; they keep their own."
    }
    Write-OK "Only Administrators and SYSTEM can change $Path"
}

# Names (folders or files, at any depth; wildcards allowed) that are not needed to run the panel.
# One list shared with deploy.ps1 (design D8): setup\runtime-exclude.txt.
function Get-RuntimeExclusion([string]$Path = (Join-Path $PSScriptRoot "runtime-exclude.txt")) {
    if (-not (Test-Path -LiteralPath $Path)) {
        throw "The exclusion list $Path is missing, so the installation package is incomplete. Download it again."
    }
    return @(Get-Content -LiteralPath $Path | ForEach-Object { $_.Trim() } | Where-Object { $_ -and -not $_.StartsWith("#") })
}

function Test-RuntimeExcluded([string]$Name, [string[]]$Exclusions) {
    foreach ($pattern in $Exclusions) {
        if ($Name -like $pattern) { return $true }
    }
    return $false
}

# The installer never copies its own folder, nor the version stamp the deploy tool writes once the
# installation has succeeded.
$script:InstallerOnlyExclusions = @("setup", "DEPLOYED_VERSION.txt")
# Excluded from the copy but part of the installed application: never removed as leftovers.
$script:KeepInApplication = @(".venv", "venv", "config.yaml", "DEPLOYED_VERSION.txt")

function Copy-ProjectItem([string]$Source, [string]$Destination, [string[]]$Exclusions) {
    $item = Get-Item -LiteralPath $Source -Force
    if (Test-RuntimeExcluded -Name $item.Name -Exclusions $Exclusions) {
        return
    }
    if ($item.PSIsContainer) {
        if (-not (Test-Path -LiteralPath $Destination)) {
            New-Item -ItemType Directory -Path $Destination | Out-Null
        }
        Get-ChildItem -LiteralPath $Source -Force | ForEach-Object {
            Copy-ProjectItem -Source $_.FullName -Destination (Join-Path $Destination $_.Name) -Exclusions $Exclusions
        }
    } else {
        # Never overwrite the production config on update: it holds secret_key,
        # the admin password and the chosen port.
        if ($item.Name -eq "config.yaml" -and (Test-Path -LiteralPath $Destination)) {
            Write-Warn "Existing config.yaml kept: $Destination"
            $script:ConfigPreserved = $true
            return
        }

        Copy-Item -LiteralPath $Source -Destination $Destination -Force
    }
}

function Remove-DevelopmentLeftover([string]$TargetDir, [string[]]$Exclusions) {
    # Earlier installers copied folders that are now excluded (tests, specs, analysis...).
    # Only top-level entries named in the shared list are removed; the venv and config stay.
    foreach ($item in Get-ChildItem -LiteralPath $TargetDir -Force) {
        if ($script:KeepInApplication -contains $item.Name) { continue }
        if (Test-RuntimeExcluded -Name $item.Name -Exclusions $Exclusions) {
            Write-Warn "Removing from the application what it does not need to run: $($item.Name)"
            Remove-Item -LiteralPath $item.FullName -Recurse -Force
        }
    }
}

function Copy-Application([string]$SourceRoot, [string]$TargetDir) {
    Write-Step "Copying the application to $TargetDir..."
    $resolvedSource = (Resolve-Path -LiteralPath $SourceRoot).Path
    $resolvedTarget = if (Test-Path -LiteralPath $TargetDir) { (Resolve-Path -LiteralPath $TargetDir).Path } else { $TargetDir }
    if ($resolvedSource.TrimEnd("\") -ieq $resolvedTarget.TrimEnd("\")) {
        Write-OK "The application is already in $TargetDir"
        return
    }

    # The list travels with the source being installed (setup\ is in every package).
    $shared = Get-RuntimeExclusion -Path (Join-Path $SourceRoot "setup\runtime-exclude.txt")
    $exclusions = $shared + $script:InstallerOnlyExclusions
    if (-not (Test-Path -LiteralPath $TargetDir)) {
        New-Item -ItemType Directory -Path $TargetDir -Force | Out-Null
    } else {
        Remove-DevelopmentLeftover -TargetDir $TargetDir -Exclusions $shared
    }

    Get-ChildItem -LiteralPath $SourceRoot -Force | ForEach-Object {
        Copy-ProjectItem -Source $_.FullName -Destination (Join-Path $TargetDir $_.Name) -Exclusions $exclusions
    }
    Write-OK "Application copied"
}

# ---------------------------------------------------------------- private Python runtime (D4) --
# The panel runs from <InstallRoot>\python: the embeddable Python plus the locked packages. A new
# runtime is built in python.new while the service still runs, then swapped in; runtime.json
# records what it was built from, so an update rebuilds it only when that changed.

# The panel's direct dependencies (requirements.in), imported once to check a new runtime.
$script:RuntimeSmokeImports = "fastapi, uvicorn, jinja2, sqlalchemy, alembic, bcrypt, itsdangerous, psutil, python_multipart, yaml, babel, truststore"

function Get-RuntimeRecord($PythonEntry, [string]$Requirements, [string]$AppDir) {
    return [ordered]@{
        python_version = $PythonEntry.version
        python_sha256 = $PythonEntry.sha256.ToLowerInvariant()
        requirements_sha256 = (Get-Sha256 $Requirements)
        app_dir = $AppDir
    }
}

function Write-RuntimeRecord([string]$RuntimeDir, $PythonEntry, [string]$Requirements, [string]$AppDir) {
    $record = Get-RuntimeRecord -PythonEntry $PythonEntry -Requirements $Requirements -AppDir $AppDir
    $record["built_at"] = (Get-Date).ToString("s")
    [System.IO.File]::WriteAllText((Join-Path $RuntimeDir "runtime.json"), ($record | ConvertTo-Json), [System.Text.Encoding]::ASCII)
}

function Get-RuntimeState([string]$RuntimeDir, $PythonEntry, [string]$Requirements, [string]$AppDir) {
    # Ok, or the reason the runtime has to be built again (spec "The runtime matches the pinned
    # Python and lock").
    $result = { param($ok, $reason) [pscustomobject]@{ Ok = $ok; Reason = $reason } }
    if (-not (Test-Path -LiteralPath $RuntimeDir)) { return & $result $false "there is none yet" }
    if (-not (Test-Path -LiteralPath (Join-Path $RuntimeDir "python.exe"))) { return & $result $false "python.exe is missing" }
    if (-not (Get-ChildItem -LiteralPath $RuntimeDir -Filter "python3*._pth" -File)) { return & $result $false "python314._pth is missing" }
    $recordPath = Join-Path $RuntimeDir "runtime.json"
    if (-not (Test-Path -LiteralPath $recordPath)) { return & $result $false "the build record is missing" }
    $built = Get-Content -LiteralPath $recordPath -Raw | ConvertFrom-Json
    $wanted = Get-RuntimeRecord -PythonEntry $PythonEntry -Requirements $Requirements -AppDir $AppDir
    if ($built.python_sha256 -ne $wanted.python_sha256) {
        return & $result $false "it was built from another Python ($($built.python_version))"
    }
    if ($built.requirements_sha256 -ne $wanted.requirements_sha256) { return & $result $false "the dependency lock changed" }
    if ($built.app_dir -ne $wanted.app_dir) { return & $result $false "it was built for another application folder ($($built.app_dir))" }
    return & $result $true ""
}

function Test-RuntimePackageSet([string]$Python, [string]$PipWheel, [string]$SitePackages, [string]$Requirements) {
    # Throws unless the runtime holds exactly the locked name==version set (spec "Intact locked set").
    $run = Invoke-Python -Exe $Python -Arguments @((Join-Path $PipWheel "pip"), "list", "--path", $SitePackages,
        "--format=json", "--disable-pip-version-check")
    if ($run.ExitCode -ne 0) { throw "Could not list the packages of the new Python runtime (pip ended with code $($run.ExitCode))." }
    $installed = @{}
    foreach ($item in (($run.Lines -join "") | ConvertFrom-Json)) { $installed["$(Get-WheelKey $item.name)==$($item.version)"] = "$($item.name)==$($item.version)" }
    $locked = @{}
    foreach ($package in Get-LockedPackage $Requirements) { $locked["$(Get-WheelKey $package.Name)==$($package.Version)"] = "$($package.Name)==$($package.Version)" }
    $missing = @($locked.Keys | Where-Object { -not $installed.ContainsKey($_) } | ForEach-Object { $locked[$_] } | Sort-Object)
    $extra = @($installed.Keys | Where-Object { -not $locked.ContainsKey($_) } | ForEach-Object { $installed[$_] } | Sort-Object)
    if ($missing -or $extra) {
        throw ("The new Python runtime does not hold exactly the locked packages: missing " +
            $(if ($missing) { $missing -join ", " } else { "none" }) + "; not locked " +
            $(if ($extra) { $extra -join ", " } else { "none" }) + ".")
    }
}

function New-PythonRuntime {
    # Builds <InstallRoot>\python.new from the verified embeddable ZIP and wheelhouse, checks it and
    # returns its path. On any failure python.new is removed and the current runtime is untouched.
    param([string]$InstallRoot, [string]$PythonZip, [string]$PipWheel, [string]$WheelDir,
          [string]$Requirements, [string]$AppDir, $PythonEntry)
    $new = Join-Path $InstallRoot "python.new"
    if (Test-Path -LiteralPath $new) { Remove-Item -LiteralPath $new -Recurse -Force }
    try {
        Expand-PythonRuntime -Zip $PythonZip -Destination $new -AppDir $AppDir
        $python = Join-Path $new "python.exe"
        $sitePackages = Join-Path $new "Lib\site-packages"
        $run = Invoke-Python -Exe $python -Arguments @((Join-Path $PipWheel "pip"), "install", "--no-index",
            "--find-links", $WheelDir, "--require-hashes", "--only-binary=:all:", "--disable-pip-version-check",
            "--no-input", "--target", $sitePackages, "-r", $Requirements)
        if ($run.ExitCode -ne 0) { throw (Get-PipFailureMessage -Lines $run.Lines -ExitCode $run.ExitCode) }
        Test-RuntimePackageSet -Python $python -PipWheel $PipWheel -SitePackages $sitePackages -Requirements $Requirements
        $check = Invoke-Python -Exe $python -Arguments @("-c", "import $script:RuntimeSmokeImports")
        if ($check.ExitCode -ne 0) {
            throw "The new Python runtime cannot import the panel's packages: $($check.Lines -join ' ')"
        }
        Write-RuntimeRecord -RuntimeDir $new -PythonEntry $PythonEntry -Requirements $Requirements -AppDir $AppDir
    } catch {
        if (Test-Path -LiteralPath $new) { Remove-Item -LiteralPath $new -Recurse -Force }
        throw
    }
    return $new
}

function Switch-PythonRuntime([string]$InstallRoot) {
    # With the service stopped: python -> python.old, python.new -> python (renames on one volume).
    $current = Join-Path $InstallRoot "python"
    $new = Join-Path $InstallRoot "python.new"
    $old = Join-Path $InstallRoot "python.old"
    if (-not (Test-Path -LiteralPath $new)) { return }
    if (Test-Path -LiteralPath $old) { Remove-Item -LiteralPath $old -Recurse -Force }
    if (Test-Path -LiteralPath $current) { Rename-Item -LiteralPath $current -NewName "python.old" }
    Rename-Item -LiteralPath $new -NewName "python"
}

function Restore-PythonRuntime([string]$InstallRoot) {
    # After a failure once the runtime was swapped: put the previous runtime back. Without one (the
    # first update from the venv layout) the new, verified runtime stays (design D4).
    $current = Join-Path $InstallRoot "python"
    $old = Join-Path $InstallRoot "python.old"
    if (-not (Test-Path -LiteralPath $old)) { return }
    if (Test-Path -LiteralPath $current) { Remove-Item -LiteralPath $current -Recurse -Force }
    Rename-Item -LiteralPath $old -NewName "python"
}

function Complete-PythonRuntime([string]$InstallRoot) {
    $old = Join-Path $InstallRoot "python.old"
    if (Test-Path -LiteralPath $old) { Remove-Item -LiteralPath $old -Recurse -Force }
}

function Initialize-AppConfig([string]$Python, [string]$ConfigPath) {
    Write-Step "Updating config.yaml and checking the port..."
    $configureScript = @'
import socket
import sys
from pathlib import Path

import yaml

config_path = Path(sys.argv[1])
install_root = Path(sys.argv[2])
start_port = int(sys.argv[3])
# 1 = update over an existing config.yaml: keep paths the user changed
# (Settings page or by hand); only fill in missing ones.
preserve_paths = sys.argv[4] == "1"

with config_path.open("r", encoding="utf-8") as f:
    config = yaml.safe_load(f) or {}

app = config.setdefault("app", {})
paths = config.setdefault("paths", {})
steamcmd = config.setdefault("steamcmd", {})

def port_is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("0.0.0.0", port))
        except OSError:
            return False
    return True

def find_free_port(initial: int) -> int:
    port = max(1, initial)
    while port <= 65535:
        if port_is_free(port):
            return port
        port += 1
    raise RuntimeError("No free TCP port between the configured port and 65535.")

configured_port = int(start_port or app.get("port") or 8080)
selected_port = find_free_port(configured_port)

app["host"] = app.get("host") or "0.0.0.0"
app["port"] = selected_port

defaults = {
    "steamcmd": str(install_root / "steamcmd"),
    "servers_base": str(install_root / "gameservers"),
    "backups": str(install_root / "gameservers" / "backups"),
    "data": str(install_root / "data"),
}
for key, value in defaults.items():
    if not preserve_paths or not paths.get(key):
        paths[key] = value
paths["steamcmd_auto_detect"] = bool(paths.get("steamcmd_auto_detect", True))

common_paths = steamcmd.setdefault("common_paths", [])
for value in [str(install_root / "steamcmd"), r"C:\steamcmd", r"C:\Program Files\SteamCMD", r"C:\Program Files (x86)\SteamCMD"]:
    if value not in common_paths:
        common_paths.append(value)

with config_path.open("w", encoding="utf-8", newline="\n") as f:
    yaml.safe_dump(config, f, sort_keys=False, allow_unicode=True)

print(selected_port)
'@

    $scriptPath = Join-Path $env:TEMP "gamehub_configure_$PID.py"
    try {
        Set-Content -LiteralPath $scriptPath -Value $configureScript -Encoding UTF8
        $preserveFlag = if ($script:ConfigPreserved) { "1" } else { "0" }
        $output = & $Python $scriptPath $ConfigPath $InstallRoot $StartPort $preserveFlag
        if ($LASTEXITCODE -ne 0) {
            throw "Could not update config.yaml. See the output above."
        }
    } finally {
        if (Test-Path -LiteralPath $scriptPath) {
            Remove-Item -LiteralPath $scriptPath -Force
        }
    }

    $port = [int]($output | Select-Object -Last 1)
    Write-OK "Port: $port"
    return $port
}

function Import-InstalledWinSW($Entry, [string]$CacheRoot, [string]$ToolsDir) {
    # Earlier installers left WinSW in tools\ (as WinSW.exe and as the service executable). A copy
    # that matches the pinned hash fills the cache, so it is not downloaded again; any other copy
    # is ignored here and overwritten by Install-Service (spec "WinSW is pinned and verified").
    $target = Join-Path $CacheRoot (Get-PrerequisiteRelativePath $Entry)
    if (Test-PinnedFile $target $Entry) { return }
    foreach ($name in "WinSW.exe", "$ServiceName.exe") {
        $candidate = Join-Path $ToolsDir $name
        if (Test-PinnedFile $candidate $Entry) {
            New-Item -ItemType Directory -Force -Path (Split-Path $target) | Out-Null
            Copy-Item -LiteralPath $candidate -Destination $target -Force
            return
        }
    }
}

function Invoke-ServiceWrapper([string]$Exe, [string]$Verb) {
    # WinSW verbs (install, uninstall, stop); returns the exit code. One mockable entry point.
    & $Exe $Verb 2>$null | Out-Null
    return $LASTEXITCODE
}

function Install-Service([string]$WinSWExe, [int]$Port) {
    Write-Step "Creating the $ServiceName service..."
    # The private runtime (design D4). -u: the embeddable Python ignores PYTHONUNBUFFERED, and the
    # service log must show output as it is written.
    $servicePython = Join-Path $InstallRoot "python\python.exe"
    $logsDir = Join-Path $InstallRoot "logs"
    New-Item -ItemType Directory -Path $logsDir -Force | Out-Null

    # WinSW requires the exe and its XML config to share the same name and folder.
    $svcDir = Join-Path $InstallRoot "tools"
    New-Item -ItemType Directory -Path $svcDir -Force | Out-Null
    $svcExe = Join-Path $svcDir "$ServiceName.exe"
    $svcXml = Join-Path $svcDir "$ServiceName.xml"

    $existing = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
    if ($existing) {
        Write-Warn "The $ServiceName service already exists; it is installed again."
        try {
            if ($existing.Status -ne "Stopped") {
                Invoke-ServiceWrapper -Exe $svcExe -Verb "stop" | Out-Null
                Start-Sleep -Seconds 2
            }
            Invoke-ServiceWrapper -Exe $svcExe -Verb "uninstall" | Out-Null
            Start-Sleep -Seconds 1
        } catch { Write-Verbose "Old service wrapper not uninstalled: $($_.Exception.Message)" }
    }

    # Always the verified, pinned WinSW: a copy that does not match is replaced (spec "WinSW is
    # pinned and verified").
    Copy-Item -LiteralPath $WinSWExe -Destination $svcExe -Force

    $x = { param($value) [Security.SecurityElement]::Escape($value) }
    $lines = @(
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<service>',
        ('  <id>' + (& $x $ServiceName) + '</id>'),
        '  <name>Game Central Hub</name>',
        '  <description>Game Central Hub web panel and game server manager</description>',
        ('  <executable>' + (& $x $servicePython) + '</executable>'),
        '  <arguments>-u run.py</arguments>',
        ('  <workingdirectory>' + (& $x $AppDir) + '</workingdirectory>'),
        '  <startmode>Automatic</startmode>',
        '  <log mode="roll-by-size">',
        ('    <logpath>' + (& $x $logsDir) + '</logpath>'),
        '    <sizeThreshold>10240</sizeThreshold>',
        '    <keepFiles>5</keepFiles>',
        '  </log>',
        '  <onfailure action="restart" delay="10 sec"/>',
        '  <onfailure action="restart" delay="30 sec"/>',
        '  <onfailure action="none"/>',
        '</service>'
    )
    [System.IO.File]::WriteAllLines($svcXml, $lines, [System.Text.UTF8Encoding]::new($false))

    $code = Invoke-ServiceWrapper -Exe $svcExe -Verb "install"
    if ($code -ne 0) {
        throw "WinSW could not install the $ServiceName service (exit code $code). See $logsDir for its log."
    }

    Write-OK "Service installed: $ServiceName"
    return $svcExe
}

function Add-PanelFirewallRule([int]$Port) {
    Write-Step "Opening TCP $Port in the firewall..."
    $group = "Game Central Hub"
    $ruleName = "Game Central Hub ($ServiceName)"
    # Only replace this service's rule: other instances (e.g. gamehub_dev) keep theirs.
    Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    New-NetFirewallRule -DisplayName $ruleName -Group $group -Direction Inbound -Protocol TCP -LocalPort $Port -Action Allow | Out-Null
    Write-OK "Firewall ready"
}

function Remove-LegacyGameFirewallRule {
    # Earlier Enshrouded drivers opened their port to any program under this name; the panel now
    # keeps one rule per server limited to the game's executable (spec panel-installer "Old per-game
    # firewall rules removed"). Best-effort: a failure is only a warning.
    try {
        $old = @(Get-NetFirewallRule -DisplayName 'GameHub Enshrouded UDP *' -ErrorAction SilentlyContinue)
        if (-not $old) { return }
        $old | Remove-NetFirewallRule
        Write-OK "Removed $($old.Count) old Enshrouded firewall rule(s); the panel opens each game's ports itself now"
    } catch {
        Write-Warn "The old Enshrouded firewall rules could not be removed: $($_.Exception.Message)"
    }
}

function Test-Panel([int]$Port) {
    $url = "http://127.0.0.1:$Port/login"
    Start-Sleep -Seconds 4
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 10
        return "OK HTTP $($response.StatusCode)"
    } catch {
        return "Not verified: $($_.Exception.Message)"
    }
}

function Get-OldVenvPython([string]$AppDir) {
    # The system Python an earlier installer built app\.venv from (pyvenv.cfg "home"), or "".
    $cfg = Join-Path $AppDir ".venv\pyvenv.cfg"
    if (-not (Test-Path -LiteralPath $cfg)) { return "" }
    foreach ($line in Get-Content -LiteralPath $cfg) {
        if ($line -match '^\s*home\s*=\s*(.+?)\s*$') { return $Matches[1] }
    }
    return ""
}

function Get-AcquireAdvice {
    if ($Offline) {
        return ("Nothing was changed. Bring them with the deploy tool (deploy.bat, answer yes to 'Include the " +
            "prerequisites'), or copy them into $(Join-Path $InstallRoot 'cache'), then run the installer again.")
    }
    return ("Nothing was changed. Check the server's internet access and run the installer again, or bring them " +
        "with the deploy tool (deploy.bat, answer yes to 'Include the prerequisites').")
}

function Invoke-ServerSetup {
    # The main program, as a function so tests can run it with every step mocked. Phases 1-4 run
    # while the panel keeps running; nothing in the application or the service changes before
    # phase 5 (design D9).
    Assert-Admin
    $sourceRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path

    Write-Host "`n=== Game Central Hub - Windows Server setup ===" -ForegroundColor White
    Write-Host "Source:       $sourceRoot"
    Write-Host "Base:         $InstallRoot"
    Write-Host "Application:  $AppDir"
    Write-Host "Service:      $ServiceName"
    if ($Offline) { Write-Host "Mode:         offline (no network access)" }

    # 1. Prepare: a folder of its own, protected before anything that runs as SYSTEM is put in it.
    Assert-DedicatedInstallRoot -Path $InstallRoot
    Write-Step "Creating the folders..."
    $cacheRoot = Join-Path $InstallRoot "cache"
    foreach ($dir in @($InstallRoot, $AppDir, (Join-Path $InstallRoot "data"), (Join-Path $InstallRoot "logs"),
                       (Join-Path $InstallRoot "steamcmd"), (Join-Path $InstallRoot "gameservers"),
                       (Join-Path $InstallRoot "gameservers\backups"), (Join-Path $InstallRoot "tools"), $cacheRoot)) {
        New-Item -ItemType Directory -Path $dir -Force | Out-Null
    }
    Set-InstallRootAccess -Path $InstallRoot
    $manifest = Read-PrerequisiteManifest -Path (Join-Path $sourceRoot "prerequisites.json")
    $packageRoot = Join-Path $sourceRoot "prerequisites"
    $requirements = Join-Path $sourceRoot "requirements.txt"
    $runtimeDir = Join-Path $InstallRoot "python"
    $python = Join-Path $runtimeDir "python.exe"
    $pythonEntry = Get-ManifestEntry -Manifest $manifest -Id "python"

    # 2. Plan: what this server needs.
    Write-Step "Checking what this server needs..."
    $runtime = Get-RuntimeState -RuntimeDir $runtimeDir -PythonEntry $pythonEntry -Requirements $requirements -AppDir $AppDir
    $needVc = (-not $SkipVcRuntimeInstall) -and (Test-VcRuntimeNeeded -Minimum (Get-ManifestEntry -Manifest $manifest -Id "vc_redist").version)
    $needDx = (-not $SkipDirectXInstall) -and (Test-DirectXNeeded)
    if ($SkipVcRuntimeInstall) { Write-Warn "-SkipVcRuntimeInstall: Visual C++ is not checked or installed; games may not start." }
    if ($SkipDirectXInstall) { Write-Warn "-SkipDirectXInstall: DirectX is not checked or installed; Unreal Engine games may not start." }
    $winswEntry = Get-ManifestEntry -Manifest $manifest -Id "winsw"
    Import-InstalledWinSW -Entry $winswEntry -CacheRoot $cacheRoot -ToolsDir (Join-Path $InstallRoot "tools")
    $wanted = @("winsw")
    if (-not $runtime.Ok) { $wanted += @("python", "pip"); Write-Host "    Python runtime: to build ($($runtime.Reason))" }
    if ($needVc) { $wanted += "vc_redist" }
    if ($needDx) { $wanted += "directx" }
    $oldVenvPython = Get-OldVenvPython -AppDir $AppDir

    # 3. Acquire: every file, verified, collecting every failure into one error.
    Write-Step "Obtaining the prerequisites..."
    $files = @{}
    $failures = @()
    foreach ($id in $wanted) {
        try {
            $files[$id] = Get-Prerequisite -Entry (Get-ManifestEntry -Manifest $manifest -Id $id) -CacheRoot $cacheRoot -PackageRoot $packageRoot -Offline:$Offline
        } catch { $failures += $_.Exception.Message }
    }
    if (-not $runtime.Ok -and $files["python"] -and $files["pip"]) {
        $tool = Join-Path $InstallRoot "python.tool"
        try {
            $toolPython = New-ToolPython -Zip $files["python"] -Folder $tool
            Get-Wheelhouse -Python $toolPython -PipWheel $files["pip"] -Requirements $requirements -WheelDir (Join-Path $cacheRoot "wheels") `
                -PackageWheelDir (Join-Path $packageRoot "wheels") -Offline:$Offline
        } catch { $failures += $_.Exception.Message } finally { Remove-ToolPython -Folder $tool }
    }
    if ($failures) {
        throw ("These prerequisites could not be obtained:`n  - " + ($failures -join "`n  - ") + "`n" + (Get-AcquireAdvice))
    }

    # 4. Build the new runtime and install the system prerequisites; the panel keeps running.
    if (-not $runtime.Ok) {
        Write-Step "Building the Python runtime next to the current one..."
        New-PythonRuntime -InstallRoot $InstallRoot -PythonZip $files["python"] -PipWheel $files["pip"] `
            -WheelDir (Join-Path $cacheRoot "wheels") -Requirements $requirements -AppDir $AppDir -PythonEntry $pythonEntry | Out-Null
        Write-OK "Python runtime built and checked"
    }
    $restarts = @()
    if ($needVc) {
        $vc = Install-VcRuntime -Installer $files["vc_redist"]
        if ($vc.RestartNeeded) { $restarts += "Visual C++" }
    }
    try {
        if (Install-ServerCoreAppCompatibilityIfNeeded) { $restarts += "Server Core App Compatibility" }
    } catch {
        Write-Warn ("Server Core App Compatibility: " + $_.Exception.Message + " The installation goes on.")
        Write-Warn "If Windrose fails on OPENGL32.dll, install ServerCore.AppCompatibility by hand (docs\games.md)."
    }
    try {
        if (Install-MediaFoundationIfNeeded) { $restarts += "Media Foundation" }
    } catch {
        Write-Warn ("Media Foundation: " + $_.Exception.Message + " The installation goes on.")
        Write-Warn "If Windrose fails on ResampleDmo.dll, install Server-Media-Foundation by hand (docs\games.md)."
    }
    if ($needDx) {
        try { Install-DirectX -Package $files["directx"] } catch {
            Write-Warn ("DirectX: " + $_.Exception.Message + " The installation goes on.")
        }
    }

    # 5. Switch: stop the panel, put the new application and runtime in place, define the service.
    $stoppedForUpdate = $false
    $running = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
    if ($running -and $running.Status -ne "Stopped") {
        Write-Step "Stopping $ServiceName to update its files..."
        Stop-Service -Name $ServiceName -Force
        $stoppedForUpdate = $true
        Write-OK "Service stopped"
    }
    $swapped = $false
    try {
        Copy-Application -SourceRoot $sourceRoot -TargetDir $AppDir
        Switch-PythonRuntime -InstallRoot $InstallRoot
        $swapped = $true
        Set-Location $AppDir
        $port = Initialize-AppConfig -Python $python -ConfigPath (Join-Path $AppDir "config.yaml")
        Add-PanelFirewallRule -Port $port
        Remove-LegacyGameFirewallRule
        Install-Service -WinSWExe $files["winsw"] -Port $port | Out-Null
    } catch {
        # Do not leave the panel down: previous runtime back, previous service started again.
        if ($swapped) { Restore-PythonRuntime -InstallRoot $InstallRoot }
        if ($stoppedForUpdate -and (Get-Service -Name $ServiceName -ErrorAction SilentlyContinue)) {
            Write-Warn "The installation failed. Starting $ServiceName again..."
            try { Start-Service -Name $ServiceName; Write-Warn "Service started again; check that the panel works." } catch {
                Write-Warn ("Could not start the service: " + $_.Exception.Message)
            }
        }
        throw
    }

    # 6. Finish: start, clean up what the new runtime replaced, report.
    if (-not $SkipServiceStart) {
        Write-Step "Starting the service..."
        Start-Service -Name $ServiceName
        Write-OK "Service started"
    }
    Complete-PythonRuntime -InstallRoot $InstallRoot
    foreach ($leftover in (Join-Path $AppDir ".venv"), (Join-Path $InstallRoot "tools\WinSW.exe")) {
        if (Test-Path -LiteralPath $leftover) {
            try { Remove-Item -LiteralPath $leftover -Recurse -Force } catch {
                Write-Warn "Could not remove $leftover (it is no longer used): $($_.Exception.Message)"
            }
        }
    }
    Remove-StaleCache -Manifest $manifest -CacheRoot $cacheRoot -Requirements $requirements
    $report = @(Write-GamePrerequisiteReport -Python $python -AppDir $AppDir)

    $service = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
    $health = if ($SkipServiceStart) { "Not verified: -SkipServiceStart was given" } else { Test-Panel -Port $port }

    Write-Host ''
    Write-Host '=== Installation complete ===' -ForegroundColor Green
    Write-Host ''
    Write-Host ('Base:             ' + $InstallRoot) -ForegroundColor Green
    Write-Host ('Application:      ' + $AppDir) -ForegroundColor Green
    Write-Host ('Python runtime:   ' + $runtimeDir) -ForegroundColor Green
    Write-Host ('Data:             ' + (Join-Path $InstallRoot 'data')) -ForegroundColor Green
    Write-Host ('Game servers:     ' + (Join-Path $InstallRoot 'gameservers')) -ForegroundColor Green
    Write-Host ('Backups:          ' + (Join-Path $InstallRoot 'gameservers\backups')) -ForegroundColor Green
    Write-Host ('SteamCMD:         ' + (Join-Path $InstallRoot 'steamcmd')) -ForegroundColor Green
    Write-Host ('Prerequisites:    ' + $cacheRoot) -ForegroundColor Green
    Write-Host ('Service:          ' + $ServiceName + ' (' + $service.Status + ')') -ForegroundColor Green
    Write-Host ('Port:             ' + $port) -ForegroundColor Green
    Write-Host ('Panel here:       http://127.0.0.1:' + $port) -ForegroundColor Green
    Write-Host ('Panel on the LAN: http://<SERVER_IP>:' + $port) -ForegroundColor Green
    Write-Host ('Health check:     ' + $health) -ForegroundColor Green
    Write-Host ''
    Write-Host 'What games need from Windows:' -ForegroundColor Green
    if ($report) {
        foreach ($line in $report) {
            $color = if ($line -like '`[ok`]*') { 'Green' } else { 'Yellow' }
            Write-Host ('  ' + $line) -ForegroundColor $color
        }
    } else {
        Write-Host '  See the System page of the panel.' -ForegroundColor Yellow
    }
    Write-Host ''
    Write-Host 'Logs:' -ForegroundColor Green
    Write-Host ('  ' + (Join-Path $InstallRoot ('logs\' + $ServiceName + '.out.log'))) -ForegroundColor Green
    Write-Host ('  ' + (Join-Path $InstallRoot ('logs\' + $ServiceName + '.err.log'))) -ForegroundColor Green
    Write-Host ''
    Write-Host 'Useful commands:' -ForegroundColor Green
    Write-Host ('  Get-Service ' + $ServiceName) -ForegroundColor Green
    Write-Host ('  Restart-Service ' + $ServiceName) -ForegroundColor Green
    Write-Host ('  Stop-Service ' + $ServiceName) -ForegroundColor Green
    Write-Host ''
    Write-Host 'Notes:' -ForegroundColor Green
    Write-Host '  The port is read from config.yaml; if it was taken, the next free one was used.' -ForegroundColor Green
    Write-Host '  The first login asks for a new admin password; set a new secret_key in Settings.' -ForegroundColor Green
    if ($oldVenvPython) {
        Write-Host ('  The Python in ' + $oldVenvPython + ' is no longer used by the panel; the installer has not removed it. ' +
            'Uninstall it only if nothing else on this server uses it.') -ForegroundColor Green
    }
    foreach ($what in $restarts) {
        Write-Host ('  Restart Windows to finish installing ' + $what + ' before starting games.') -ForegroundColor Yellow
    }
    Write-Host ''
}

# Dot-sourced (e.g. by Pester tests): define the functions above, run nothing.
if ($MyInvocation.InvocationName -eq '.') { return }

Invoke-ServerSetup
