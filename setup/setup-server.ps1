# Game Central Hub - Windows Server 2025 installer
# Run as Administrator from the project root:
#   powershell -ExecutionPolicy Bypass -File .\setup\setup-server.ps1

[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSReviewUnusedParameter', '',
    Justification = 'The parameters are read by the functions below; the rule only checks the declaring scope')]
param(
    [string]$InstallRoot = "C:\gamehub",
    [string]$AppDir = "C:\gamehub\app",
    [string]$ServiceName = "gamehub_service",
    [string]$PythonInstallerVersion = "3.14.10",
    [string]$PythonInstallerUrl = "",
    [string]$ServerCoreAppCompatSource = "",
    [string]$MediaFoundationSource = "",
    [int]$StartPort = 0,
    [switch]$SkipPythonInstall,
    [switch]$SkipVcRuntimeInstall,
    [switch]$SkipServerCoreAppCompatInstall,
    [switch]$SkipMediaFoundationInstall,
    [switch]$SkipDirectXInstall,
    [switch]$SkipServiceStart
)

$ErrorActionPreference = "Stop"
# The only supported Python minor version (spec panel-installer); not a parameter on purpose.
$PythonVersion = "3.14"
$script:ConfigPreserved = $false

function Write-Step([string]$Message) { Write-Host "`n[*] $Message" -ForegroundColor Cyan }
function Write-OK([string]$Message) { Write-Host "[OK] $Message" -ForegroundColor Green }
function Write-Warn([string]$Message) { Write-Host "[!] $Message" -ForegroundColor Yellow }

function Invoke-Download([string]$Url, [string]$Destination) {
    try {
        Invoke-WebRequest -Uri $Url -OutFile $Destination -UseBasicParsing
    } catch {
        throw "No se pudo descargar $Url. Detalle: $($_.Exception.Message)"
    }
}

function Assert-Admin {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = [Security.Principal.WindowsPrincipal]::new($identity)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw "Este instalador debe ejecutarse como Administrador."
    }
}

function Get-PythonExe {
    $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($pyLauncher) {
        try {
            $exe = & py "-$PythonVersion" -c "import sys; print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $exe -and (Test-Path $exe.Trim())) {
                return $exe.Trim()
            }
        } catch { Write-Verbose "py launcher lookup failed: $($_.Exception.Message)" }
    }

    $python = Get-Command python -ErrorAction SilentlyContinue
    if ($python) {
        try {
            $version = & $python.Source -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
            if ($LASTEXITCODE -eq 0 -and $version.Trim() -eq $PythonVersion) {
                return $python.Source
            }
        } catch { Write-Verbose "python on PATH not usable: $($_.Exception.Message)" }
    }

    return $null
}

function Install-PythonIfNeeded {
    Write-Step "Comprobando Python $PythonVersion..."
    $pythonExe = Get-PythonExe
    if ($pythonExe) {
        Write-OK "Python encontrado: $pythonExe"
        return $pythonExe
    }

    if ($SkipPythonInstall) {
        throw ("Falta Python $PythonVersion y se indico -SkipPythonInstall, asi que no se instala ni se toca la aplicacion. " +
            "Instala Python $PythonInstallerVersion (64 bits, para todos los usuarios) desde " +
            "https://www.python.org/downloads/windows/ o vuelve a ejecutar el instalador sin -SkipPythonInstall.")
    }

    if ($PythonInstallerVersion -notlike "$PythonVersion.*") {
        throw ("-PythonInstallerVersion $PythonInstallerVersion no es Python ${PythonVersion}: el panel solo funciona con " +
            "Python $PythonVersion. Usa una version $PythonVersion.x (por defecto 3.14.10).")
    }

    # Always the pinned version from python.org: winget installs whatever 3.14.x is newest and is
    # unreliable in non-interactive and WinRM sessions.
    $url = if ($PythonInstallerUrl) {
        $PythonInstallerUrl
    } else {
        "https://www.python.org/ftp/python/$PythonInstallerVersion/python-$PythonInstallerVersion-amd64.exe"
    }
    $installer = Join-Path $env:TEMP "python-$PythonInstallerVersion-amd64.exe"
    Write-Warn "Python $PythonVersion no encontrado. Descargando Python $PythonInstallerVersion desde python.org..."
    Invoke-Download -Url $url -Destination $installer
    Write-Step "Instalando Python $PythonInstallerVersion..."
    $process = Start-Process -FilePath $installer -ArgumentList "/quiet InstallAllUsers=1 PrependPath=1 Include_test=0" -Wait -PassThru -WindowStyle Hidden
    if ($process.ExitCode -ne 0) {
        throw "El instalador de Python termino con codigo $($process.ExitCode). Revisa su registro en $env:TEMP (Python*.log)."
    }

    $machinePath = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = "$machinePath;$userPath"

    $pythonExe = Get-PythonExe
    if (-not $pythonExe) {
        throw "No se pudo localizar Python $PythonVersion despues de instalarlo."
    }

    Write-OK "Python instalado: $pythonExe"
    return $pythonExe
}

function Install-VcRuntimeIfNeeded {
    Write-Step "Comprobando Microsoft Visual C++ Redistributable 2015-2022 x64..."
    $runtimeDlls = @(
        (Join-Path $env:WINDIR "System32\vcruntime140.dll"),
        (Join-Path $env:WINDIR "System32\vcruntime140_1.dll"),
        (Join-Path $env:WINDIR "System32\msvcp140.dll")
    )
    $missing = $runtimeDlls | Where-Object { -not (Test-Path -LiteralPath $_) }
    if (-not $missing) {
        Write-OK "Visual C++ Runtime x64 ya instalado"
        return
    }

    if ($SkipVcRuntimeInstall) {
        Write-Warn "Faltan DLLs de Visual C++ Runtime, pero se indico -SkipVcRuntimeInstall."
        return
    }

    # Buscar instalador local primero (setup\redist\VC_redist.x64.exe)
    $localInstaller = Join-Path $PSScriptRoot "redist\VC_redist.x64.exe"
    if (Test-Path -LiteralPath $localInstaller) {
        Write-Warn "Instalando Visual C++ Runtime desde copia local..."
        $installer = $localInstaller
    } else {
        $winget = Get-Command winget -ErrorAction SilentlyContinue
        if ($winget) {
            Write-Warn "Instalando Microsoft.VCRedist.2015+.x64 con winget..."
            & winget install --id Microsoft.VCRedist.2015+.x64 --exact --scope machine --silent --accept-source-agreements --accept-package-agreements
            if ($LASTEXITCODE -ne 0) {
                & winget upgrade --id Microsoft.VCRedist.2015+.x64 --exact --scope machine --silent --accept-source-agreements --accept-package-agreements
            }
            Write-OK "Visual C++ Runtime x64 instalado via winget"
            return
        }
        # URL oficial Microsoft VC++ 2015-2022 Redistributable x64
        $vcUrl = "https://aka.ms/vs/17/release/VC_redist.x64.exe"
        $installer = Join-Path $env:TEMP "VC_redist.x64.exe"
        Write-Warn "Descargando Visual C++ Redistributable x64 desde Microsoft..."
        Invoke-Download -Url $vcUrl -Destination $installer
    }

    $process = Start-Process -FilePath $installer -ArgumentList "/install /quiet /norestart" -Wait -PassThru -WindowStyle Hidden
    if ($process.ExitCode -notin @(0, 3010)) {
        throw "El instalador de Visual C++ Runtime termino con codigo $($process.ExitCode)."
    }
    if ($process.ExitCode -eq 3010) {
        Write-Warn "Visual C++ Runtime instalado. Windows solicita reinicio para completar."
    }

    $missing = $runtimeDlls | Where-Object { -not (Test-Path -LiteralPath $_) }
    if ($missing) {
        throw "No se pudo verificar Visual C++ Redistributable x64. Faltan: $($missing -join ', ')"
    }
    Write-OK "Visual C++ Runtime x64 instalado"
}

function Install-ServerCoreAppCompatibilityIfNeeded {
    Write-Step "Comprobando Server Core App Compatibility Feature on Demand..."

    $installationType = $null
    try {
        $installationType = (Get-ItemProperty -LiteralPath "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion" -Name InstallationType).InstallationType
    } catch { Write-Verbose "InstallationType not readable: $($_.Exception.Message)" }

    if ($installationType -notlike "*Server Core*") {
        Write-OK "No es una instalacion Server Core; no hace falta App Compatibility FOD"
        return $false
    }

    $capabilityName = "ServerCore.AppCompatibility~~~~0.0.1.0"
    $capability = Get-WindowsCapability -Online -Name $capabilityName -ErrorAction SilentlyContinue
    if ($capability -and $capability.State -eq "Installed") {
        Write-OK "Server Core App Compatibility FOD ya instalado"
        return $false
    }

    if ($SkipServerCoreAppCompatInstall) {
        Write-Warn "Server Core detectado, pero se indico -SkipServerCoreAppCompatInstall."
        Write-Warn "Windrose puede fallar por DLLs del sistema como OPENGL32.dll o ResampleDmo.dll."
        return $false
    }

    Write-Warn "Server Core detectado. Instalando App Compatibility FOD para DLLs del sistema requeridas por UE/Windrose..."

    $result = $null
    if ($ServerCoreAppCompatSource) {
        $source = $ServerCoreAppCompatSource
        $mountedImage = $null

        if ($source.EndsWith(".iso", [System.StringComparison]::OrdinalIgnoreCase)) {
            if (-not (Test-Path -LiteralPath $source)) {
                throw "No existe la ISO indicada en -ServerCoreAppCompatSource: $source"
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
        Write-Warn "Server Core App Compatibility FOD instalado. Reinicia Windows para completar."
        return $true
    }

    Write-OK "Server Core App Compatibility FOD instalado"
    return $false
}

function Install-MediaFoundationIfNeeded {
    Write-Step "Comprobando Media Foundation (requerido por ResampleDmo.dll)..."

    $feature = Get-WindowsFeature -Name Server-Media-Foundation -ErrorAction SilentlyContinue
    if (-not $feature) {
        Write-Warn "La feature Server-Media-Foundation no esta disponible en este sistema."
        return $false
    }

    if ($feature.InstallState -eq "Installed") {
        Write-OK "Media Foundation ya instalado"
        return $false
    }

    if ($SkipMediaFoundationInstall) {
        Write-Warn "Falta Media Foundation, pero se indico -SkipMediaFoundationInstall."
        Write-Warn "Windrose puede fallar por ResampleDmo.dll."
        return $false
    }

    Write-Warn "Instalando Media Foundation..."
    $result = if ($MediaFoundationSource) {
        Install-WindowsFeature -Name Server-Media-Foundation -Source $MediaFoundationSource
    } else {
        Install-WindowsFeature -Name Server-Media-Foundation
    }

    if (-not $result.Success) {
        throw "No se pudo instalar Server-Media-Foundation. ExitCode=$($result.ExitCode)."
    }

    if ($result.RestartNeeded -eq "Yes") {
        Write-Warn "Media Foundation instalado. Reinicia Windows para completar."
        return $true
    }

    Write-OK "Media Foundation instalado"
    return $false
}

function Install-DirectXIfNeeded {
    Write-Step "Comprobando DirectX End-User Runtime (requerido por Unreal Engine 5)..."

    # DLLs que deben existir para que UE5 arranque en Windows Server
    $requiredDlls = @("dsound.dll", "d3dx9_43.dll", "xinput1_3.dll")
    $missingDlls = $requiredDlls | Where-Object { -not (Test-Path (Join-Path $env:WINDIR "System32\$_")) }

    if (-not $missingDlls) {
        Write-OK "DirectX End-User Runtime ya instalado"
        return
    }

    Write-Warn "Faltan DLLs de DirectX: $($missingDlls -join ', ')"

    if ($SkipDirectXInstall) {
        Write-Warn "Se indico -SkipDirectXInstall: no se instala. Los juegos con Unreal Engine pueden no arrancar."
        return
    }

    # Preferir paquete offline completo (directx_Jun2010_redist.exe) sobre el web installer
    $offlineInstaller = Join-Path $PSScriptRoot "redist\directx_Jun2010_redist.exe"
    $webInstaller     = Join-Path $PSScriptRoot "redist\dxwebsetup.exe"

    if (Test-Path -LiteralPath $offlineInstaller) {
        Write-Warn "Instalando DirectX Runtime desde paquete offline completo..."
        $extractDir = Join-Path $env:TEMP "dx_redist_$PID"
        New-Item -ItemType Directory -Path $extractDir -Force | Out-Null
        $proc = Start-Process -FilePath $offlineInstaller -ArgumentList "/Q /T:$extractDir" -Wait -PassThru -WindowStyle Hidden
        $dxSetup = Join-Path $extractDir "DXSETUP.exe"
        if (Test-Path -LiteralPath $dxSetup) {
            $proc2 = Start-Process -FilePath $dxSetup -ArgumentList "/silent" -Wait -PassThru -WindowStyle Hidden
            if ($proc2.ExitCode -notin @(0, 3010)) {
                Write-Warn "DXSETUP termino con codigo $($proc2.ExitCode)"
            }
        }
        Remove-Item -LiteralPath $extractDir -Recurse -Force -ErrorAction SilentlyContinue
    } elseif (Test-Path -LiteralPath $webInstaller) {
        Write-Warn "Instalando DirectX Runtime desde dxwebsetup.exe (requiere internet para completar)..."
        $proc = Start-Process -FilePath $webInstaller -ArgumentList "/silent" -Wait -PassThru -WindowStyle Hidden
        if ($proc.ExitCode -notin @(0, 3010)) {
            Write-Warn "dxwebsetup termino con codigo $($proc.ExitCode)"
        }
    } else {
        $dxUrl = "https://download.microsoft.com/download/1/7/1/1718CCC4-6315-4D8E-9543-8E28A4E18C4C/dxwebsetup.exe"
        $installer = Join-Path $env:TEMP "dxwebsetup.exe"
        Write-Warn "Descargando DirectX End-User Runtime web installer..."
        Invoke-Download -Url $dxUrl -Destination $installer
        $proc = Start-Process -FilePath $installer -ArgumentList "/silent" -Wait -PassThru -WindowStyle Hidden
        if ($proc.ExitCode -notin @(0, 3010)) {
            Write-Warn "dxwebsetup termino con codigo $($proc.ExitCode)"
        }
    }

    # Copiar DLLs desde redist si el instalador no los puso (dsound.dll no se instala en Windows Server)
    $redistDir = Join-Path $PSScriptRoot "redist"
    foreach ($dll in $requiredDlls) {
        $sys32 = Join-Path $env:WINDIR "System32\$dll"
        if (-not (Test-Path $sys32)) {
            $src = Join-Path $redistDir $dll
            if (Test-Path -LiteralPath $src) {
                Copy-Item -LiteralPath $src -Destination $sys32 -Force
                Write-OK "Copiado $dll a System32 desde redist"
            }
        }
    }

    # Verificar resultado
    $stillMissing = $requiredDlls | Where-Object { -not (Test-Path (Join-Path $env:WINDIR "System32\$_")) }
    if ($stillMissing) {
        Write-Warn "Aun faltan DLLs tras la instalacion: $($stillMissing -join ', ')"
        Write-Warn "Coloca los archivos en setup\redist\ para instalacion offline"
    } else {
        Write-OK "DirectX End-User Runtime instalado correctamente"
    }
}

# Names (folders or files, at any depth; wildcards allowed) that are not needed to run the panel.
# One list shared with deploy.ps1 (design D8): setup\runtime-exclude.txt.
function Get-RuntimeExclusion([string]$Path = (Join-Path $PSScriptRoot "runtime-exclude.txt")) {
    if (-not (Test-Path -LiteralPath $Path)) {
        throw "Falta la lista de exclusiones $Path; el paquete de instalacion esta incompleto. Vuelve a descargarlo."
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
            Write-Warn "config.yaml existente conservado: $Destination"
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
            Write-Warn "Eliminando de la aplicacion lo que no hace falta para funcionar: $($item.Name)"
            Remove-Item -LiteralPath $item.FullName -Recurse -Force
        }
    }
}

function Copy-Application([string]$SourceRoot, [string]$TargetDir) {
    Write-Step "Copiando aplicacion a $TargetDir..."
    $resolvedSource = (Resolve-Path -LiteralPath $SourceRoot).Path
    $resolvedTarget = if (Test-Path -LiteralPath $TargetDir) { (Resolve-Path -LiteralPath $TargetDir).Path } else { $TargetDir }
    if ($resolvedSource.TrimEnd("\") -ieq $resolvedTarget.TrimEnd("\")) {
        Write-OK "La aplicacion ya esta en $TargetDir"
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
    Write-OK "Aplicacion copiada"
}

function Invoke-Python([string]$Exe, [string[]]$Arguments) {
    # Single entry point for python/pip: shows the output as it arrives and returns the lines and
    # the exit code. Native stderr must not become a terminating error (pip writes to it).
    $ErrorActionPreference = "Continue"
    $lines = New-Object System.Collections.Generic.List[string]
    & $Exe @Arguments 2>&1 | ForEach-Object {
        $text = "$_"
        $lines.Add($text)
        Write-Host "    $text"
    }
    return [pscustomobject]@{ ExitCode = $LASTEXITCODE; Lines = $lines.ToArray() }
}

function Get-VenvState([string]$VenvDir) {
    # Returns Ok, or the reason the virtual environment has to be recreated (design D7).
    $result = { param($ok, $reason) [pscustomobject]@{ Ok = $ok; Reason = $reason } }
    if (-not (Test-Path -LiteralPath $VenvDir)) { return & $result $false "no existe" }
    if (-not (Test-Path -LiteralPath (Join-Path $VenvDir "Scripts\python.exe"))) { return & $result $false "falta Scripts\python.exe" }
    $cfg = Join-Path $VenvDir "pyvenv.cfg"
    if (-not (Test-Path -LiteralPath $cfg)) { return & $result $false "falta pyvenv.cfg" }
    $values = @{}
    foreach ($line in Get-Content -LiteralPath $cfg) {
        if ($line -match '^\s*([^=]+?)\s*=\s*(.*?)\s*$') { $values[$Matches[1]] = $Matches[2] }
    }
    $version = $values["version"]
    if (-not $version) { return & $result $false "pyvenv.cfg no indica la version" }
    $minor = ($version -split '\.')[0..1] -join '.'
    if ($minor -ne $PythonVersion) { return & $result $false "se creo con Python $version" }
    $baseHome = $values["home"]
    if ($baseHome -and -not (Test-Path -LiteralPath (Join-Path $baseHome "python.exe"))) {
        return & $result $false "el Python con el que se creo ya no existe ($baseHome)"
    }
    return & $result $true ""
}

function Initialize-AppVenv([string]$PythonExe, [string]$AppDir) {
    Write-Step "Preparando entorno virtual..."
    $venvDir = Join-Path $AppDir ".venv"
    $venvPython = Join-Path $venvDir "Scripts\python.exe"
    $state = Get-VenvState $venvDir
    if ($state.Ok) {
        Write-OK "Entorno virtual reutilizado (Python $PythonVersion)"
        return $venvPython
    }
    if (Test-Path -LiteralPath $venvDir) {
        # Only the venv folder is removed: config.yaml, data and games live elsewhere.
        Write-Warn "Se vuelve a crear el entorno virtual: $($state.Reason). Esta actualizacion tardara un poco mas."
        Remove-Item -LiteralPath $venvDir -Recurse -Force
    }
    $run = Invoke-Python -Exe $PythonExe -Arguments @("-m", "venv", $venvDir)
    if ($run.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $venvPython)) {
        throw "No se pudo crear el entorno virtual en $venvDir con $PythonExe (codigo $($run.ExitCode)). Revisa la salida de arriba."
    }
    Write-OK "Entorno virtual creado con Python $PythonVersion"
    return $venvPython
}

function Get-PipFailureMessage([string[]]$Lines, [int]$ExitCode) {
    # Turns pip's output into a message that names the package and what to do (spec scenarios
    # "Hash mismatch" and "Package that would need compiling").
    $mismatched = @(); $unhashed = @(); $missing = @(); $block = ""
    foreach ($line in $Lines) {
        if ($line -match 'DO NOT MATCH THE HASHES') { $block = "mismatch"; continue }
        if ($line -match 'Hashes are required in --require-hashes mode') { $block = "unhashed"; continue }
        if ($block -eq "mismatch" -and $line -match '^\s+(\S+==\S+) from ') { $mismatched += $Matches[1]; continue }
        if ($block -eq "unhashed" -and $line -match '^\s+(\S+==\S+) --hash=') { $unhashed += $Matches[1]; continue }
        if ($line -match 'No matching distribution found for (\S+)') { $missing += $Matches[1] }
    }
    if ($unhashed) {
        return ("Dependencias no instaladas: requirements.txt no trae el hash de $($unhashed -join ', '), asi que no se " +
            "puede verificar. No se ha instalado nada. Usa el requirements.txt del proyecto, sin editarlo a mano.")
    }
    if ($mismatched) {
        return ("Dependencias no instaladas: $($mismatched -join ', ') no coincide con el hash de requirements.txt " +
            "(descarga corrupta o manipulada). No se ha instalado nada de ese paquete. Vuelve a intentarlo; " +
            "si se repite, no sigas y avisa en el repositorio del proyecto.")
    }
    if ($missing) {
        return ("Dependencias no instaladas: no hay paquete precompilado para Windows de $($missing -join ', ') " +
            "y el instalador no compila paquetes. Comprueba la conexion a internet del servidor y que requirements.txt " +
            "es el del proyecto.")
    }
    return "Dependencias no instaladas: pip termino con codigo $ExitCode. Revisa la salida de arriba."
}

function Install-AppDependency([string]$VenvPython, [string]$Requirements) {
    # Exactly the locked set, every file checked against its hash, prebuilt wheels only (design D6).
    # pip, setuptools and wheel are not upgraded: the pip bundled with Python 3.14 is used.
    Write-Step "Instalando dependencias verificadas..."
    $run = Invoke-Python -Exe $VenvPython -Arguments @(
        "-m", "pip", "install", "--require-hashes", "--only-binary=:all:",
        "--disable-pip-version-check", "--no-input", "-r", $Requirements)
    if ($run.ExitCode -ne 0) {
        throw (Get-PipFailureMessage -Lines $run.Lines -ExitCode $run.ExitCode)
    }
    Write-OK "Dependencias instaladas y verificadas"
}

function Initialize-AppConfig([string]$VenvPython, [string]$ConfigPath) {
    Write-Step "Actualizando config.yaml y comprobando puerto..."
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
    raise RuntimeError("No hay puertos TCP libres entre el puerto configurado y 65535.")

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
        $output = & $VenvPython $scriptPath $ConfigPath $InstallRoot $StartPort $preserveFlag
        if ($LASTEXITCODE -ne 0) {
            throw "No se pudo actualizar config.yaml."
        }
    } finally {
        if (Test-Path -LiteralPath $scriptPath) {
            Remove-Item -LiteralPath $scriptPath -Force
        }
    }

    $port = [int]($output | Select-Object -Last 1)
    Write-OK "Puerto configurado: $port"
    return $port
}

function Install-WinSW {
    $toolsDir = Join-Path $InstallRoot "tools"
    $winswExe = Join-Path $toolsDir "WinSW.exe"
    if (Test-Path -LiteralPath $winswExe) {
        return $winswExe
    }

    Write-Step "Obteniendo WinSW (Windows Service Wrapper)..."
    New-Item -ItemType Directory -Path $toolsDir -Force | Out-Null

    # 1. Copia local en setup\redist\WinSW.exe
    $localExe = Join-Path $PSScriptRoot "redist\WinSW.exe"
    if (Test-Path -LiteralPath $localExe) {
        Copy-Item -LiteralPath $localExe -Destination $winswExe -Force
        Write-OK "WinSW listo (copia local): $winswExe"
        return $winswExe
    }

    # 2. Descarga desde GitHub oficial (winsw/winsw)
    $winswUrl = "https://github.com/winsw/winsw/releases/download/v2.12.0/WinSW-x64.exe"
    try {
        Write-Warn "Descargando WinSW desde GitHub..."
        Invoke-WebRequest -Uri $winswUrl -OutFile $winswExe -UseBasicParsing -TimeoutSec 60
    } catch {
        throw "No se pudo descargar WinSW.`nColoca WinSW.exe en setup\redist\WinSW.exe y reintenta.`nDescarga: https://github.com/winsw/winsw/releases/latest`nDetalle: $($_.Exception.Message)"
    }

    Write-OK "WinSW listo: $winswExe"
    return $winswExe
}

function Install-Service([string]$WinSWExe, [int]$Port) {
    Write-Step "Creando servicio $ServiceName..."
    $servicePython = Join-Path $AppDir ".venv\Scripts\python.exe"
    $logsDir = Join-Path $InstallRoot "logs"
    New-Item -ItemType Directory -Path $logsDir -Force | Out-Null

    # WinSW requires the exe and its XML config to share the same name/location
    $svcDir = Join-Path $InstallRoot "tools"
    $svcExe = Join-Path $svcDir "$ServiceName.exe"
    $svcXml = Join-Path $svcDir "$ServiceName.xml"

    # Stop and uninstall existing service first
    $existing = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
    if ($existing) {
        Write-Warn "Servicio existente encontrado. Reinstalando..."
        try {
            if ($existing.Status -ne "Stopped") {
                & $svcExe stop 2>$null
                Start-Sleep -Seconds 2
            }
            & $svcExe uninstall 2>$null
            Start-Sleep -Seconds 1
        } catch { Write-Verbose "Old service wrapper not uninstalled: $($_.Exception.Message)" }
    }

    Copy-Item -LiteralPath $WinSWExe -Destination $svcExe -Force

    # Build XML line by line using concatenation (avoids PS redirection on bare < chars)
    $lines = @(
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<service>',
        ('  <id>' + $ServiceName + '</id>'),
        '  <name>Game Central Hub</name>',
        '  <description>Game Central Hub web panel and game server manager</description>',
        ('  <executable>' + $servicePython + '</executable>'),
        '  <arguments>run.py</arguments>',
        ('  <workingdirectory>' + $AppDir + '</workingdirectory>'),
        '  <startmode>Automatic</startmode>',
        '  <env name="PYTHONUNBUFFERED" value="1"/>',
        '  <log mode="roll-by-size">',
        ('    <logpath>' + $logsDir + '</logpath>'),
        '    <sizeThreshold>10240</sizeThreshold>',
        '    <keepFiles>5</keepFiles>',
        '  </log>',
        '  <onfailure action="restart" delay="10 sec"/>',
        '  <onfailure action="restart" delay="30 sec"/>',
        '  <onfailure action="none"/>',
        '</service>'
    )
    [System.IO.File]::WriteAllLines($svcXml, $lines, [System.Text.UTF8Encoding]::new($false))

    & $svcExe install
    if ($LASTEXITCODE -ne 0) {
        throw ('WinSW no pudo instalar el servicio (codigo ' + $LASTEXITCODE + ').')
    }

    Write-OK "Servicio instalado: $ServiceName"
    return $svcExe
}

function Add-PanelFirewallRule([int]$Port) {
    Write-Step "Configurando firewall para TCP $Port..."
    $group = "Game Central Hub"
    $ruleName = "Game Central Hub ($ServiceName)"
    # Only replace this service's rule: other instances (e.g. gamehub_dev) keep theirs.
    Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    New-NetFirewallRule -DisplayName $ruleName -Group $group -Direction Inbound -Protocol TCP -LocalPort $Port -Action Allow | Out-Null
    Write-OK "Firewall preparado"
}

function Test-Panel([int]$Port) {
    $url = "http://127.0.0.1:$Port/login"
    Start-Sleep -Seconds 4
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 10
        return "OK HTTP $($response.StatusCode)"
    } catch {
        return "No verificado: $($_.Exception.Message)"
    }
}

function Invoke-ServerSetup {
    # The main program, as a function so tests can run it with every step mocked.
    Assert-Admin
    $sourceRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path

    Write-Host "`n=== Game Central Hub - Windows Server setup ===" -ForegroundColor White
    Write-Host "Origen:      $sourceRoot"
    Write-Host "Base:        $InstallRoot"
    Write-Host "Aplicacion:  $AppDir"
    Write-Host "Servicio:    $ServiceName"

    Write-Step "Creando estructura base..."
    foreach ($dir in @($InstallRoot, $AppDir, (Join-Path $InstallRoot "data"), (Join-Path $InstallRoot "logs"), (Join-Path $InstallRoot "steamcmd"), (Join-Path $InstallRoot "gameservers"), (Join-Path $InstallRoot "gameservers\backups"))) {
        New-Item -ItemType Directory -Path $dir -Force | Out-Null
    }
    Write-OK "Directorios listos"

    $stoppedForUpdate = $false
    $runningService = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
    if ($runningService -and $runningService.Status -ne "Stopped") {
        Write-Step "Deteniendo servicio existente antes de actualizar archivos..."
        Stop-Service -Name $ServiceName -Force
        $stoppedForUpdate = $true
        Write-OK "Servicio detenido"
    }

    try {

    $pythonExe = Install-PythonIfNeeded

    try { Install-VcRuntimeIfNeeded } catch {
        Write-Warn ('Visual C++ Runtime: ' + $_.Exception.Message + '. Continua de todos modos.')
    }
    $appCompatRestartNeeded = $false
    try {
        $appCompatRestartNeeded = Install-ServerCoreAppCompatibilityIfNeeded
    } catch {
        Write-Warn ('Server Core App Compatibility FOD: ' + $_.Exception.Message + '. Continua de todos modos.')
        Write-Warn 'Si Windrose falla con OPENGL32.dll o ResampleDmo.dll, instala ServerCore.AppCompatibility manualmente.'
    }
    $mediaFoundationRestartNeeded = $false
    try {
        $mediaFoundationRestartNeeded = Install-MediaFoundationIfNeeded
    } catch {
        Write-Warn ('Media Foundation: ' + $_.Exception.Message + '. Continua de todos modos.')
        Write-Warn 'Si Windrose falla con ResampleDmo.dll, instala Server-Media-Foundation manualmente.'
    }
    try { Install-DirectXIfNeeded } catch {
        Write-Warn ('DirectX Runtime: ' + $_.Exception.Message + '. Continua de todos modos.')
    }

    Copy-Application -SourceRoot $sourceRoot -TargetDir $AppDir

    Set-Location $AppDir
    $venvPython = Initialize-AppVenv -PythonExe $pythonExe -AppDir $AppDir
    Install-AppDependency -VenvPython $venvPython -Requirements (Join-Path $AppDir "requirements.txt")

    $port = Initialize-AppConfig -VenvPython $venvPython -ConfigPath (Join-Path $AppDir "config.yaml")
    Add-PanelFirewallRule -Port $port
    $winswExe = Install-WinSW
    Install-Service -WinSWExe $winswExe -Port $port
    } catch {
        # Don't leave the panel down: bring the previous service back if we stopped it.
        if ($stoppedForUpdate -and (Get-Service -Name $ServiceName -ErrorAction SilentlyContinue)) {
            Write-Warn "La instalacion fallo. Intentando volver a arrancar $ServiceName..."
            try { Start-Service -Name $ServiceName; Write-Warn "Servicio arrancado de nuevo (revisa que funcione)." } catch {
                Write-Warn ("No se pudo arrancar el servicio: " + $_.Exception.Message)
            }
        }
        throw
    }

    if (-not $SkipServiceStart) {
        Write-Step "Arrancando servicio..."
        Start-Service -Name $ServiceName
        Write-OK "Servicio arrancado"
    }

    $service = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
    $health = if ($SkipServiceStart) { "No verificado: se uso -SkipServiceStart" } else { Test-Panel -Port $port }

    Write-Host ''
    Write-Host '=== Instalacion completada ===' -ForegroundColor Green
    Write-Host ''
    Write-Host ('Base:             ' + $InstallRoot)                              -ForegroundColor Green
    Write-Host ('Aplicacion:       ' + $AppDir)                                  -ForegroundColor Green
    Write-Host ('Datos:            ' + (Join-Path $InstallRoot 'data'))           -ForegroundColor Green
    Write-Host ('Servidores:       ' + (Join-Path $InstallRoot 'gameservers'))    -ForegroundColor Green
    Write-Host ('Backups:          ' + (Join-Path $InstallRoot 'gameservers\backups')) -ForegroundColor Green
    Write-Host ('SteamCMD:         ' + (Join-Path $InstallRoot 'steamcmd'))      -ForegroundColor Green
    Write-Host ('Python:           ' + $venvPython)                              -ForegroundColor Green
    Write-Host ('Servicio:         ' + $ServiceName + ' (' + $service.Status + ')') -ForegroundColor Green
    Write-Host ('Puerto:           ' + $port)                                    -ForegroundColor Green
    Write-Host ('Panel local:      http://127.0.0.1:' + $port)                  -ForegroundColor Green
    Write-Host ('Panel red:        http://<IP_DEL_SERVIDOR>:' + $port)          -ForegroundColor Green
    Write-Host ('Health check:     ' + $health)                                  -ForegroundColor Green
    Write-Host ''
    Write-Host 'Logs:'                                                            -ForegroundColor Green
    Write-Host ('  ' + (Join-Path $InstallRoot ('logs\' + $ServiceName + '.out.log'))) -ForegroundColor Green
    Write-Host ('  ' + (Join-Path $InstallRoot ('logs\' + $ServiceName + '.err.log'))) -ForegroundColor Green
    Write-Host ''
    Write-Host 'Comandos utiles:'                                                 -ForegroundColor Green
    Write-Host ('  Get-Service '     + $ServiceName)                             -ForegroundColor Green
    Write-Host ('  Restart-Service ' + $ServiceName)                             -ForegroundColor Green
    Write-Host ('  Stop-Service '    + $ServiceName)                             -ForegroundColor Green
    Write-Host ''
    Write-Host 'Notas:'                                                           -ForegroundColor Green
    Write-Host '  El puerto se lee de config.yaml. Si estaba ocupado, se ha usado el siguiente libre.' -ForegroundColor Green
    Write-Host ('  Cambia secret_key y default_admin_password en ' + $AppDir + '\config.yaml antes de exponer el panel.') -ForegroundColor Green
    if ($appCompatRestartNeeded) {
        Write-Host '  Reinicia Windows para completar Server Core App Compatibility FOD antes de arrancar Windrose.' -ForegroundColor Yellow
    }
    if ($mediaFoundationRestartNeeded) {
        Write-Host '  Reinicia Windows para completar Media Foundation antes de arrancar Windrose.' -ForegroundColor Yellow
    }
    Write-Host ''
}

# Dot-sourced (e.g. by Pester tests): define the functions above, run nothing.
if ($MyInvocation.InvocationName -eq '.') { return }

Invoke-ServerSetup
