# Game Central Hub - deploy & setup tool (Windows Server / Server Core)
#
# Double-click deploy.bat (or: powershell -ExecutionPolicy Bypass -File .\setup\deploy.ps1)
#
# Two modes, chosen at start (or with -Local / -ComputerName):
#   - THIS machine : run it on the server itself (e.g. on the Server Core console).
#   - REMOTE       : run it on any Windows 10/11 PC; it drives the server over WinRM
#                    asking for IP, user and password.
#
# Everything a first setup needs, in one menu:
#   install/update the panel (auto-detected; update keeps config, DB, games, saves),
#   secure it (admin password + secret_key), install SteamCMD and a game server,
#   restore an old save copy, start the game, status/logs/restart/rollback and,
#   in local mode, enable remote management for later updates from another PC.
#
# Server-side work is done by app\manage.py, which reuses the panel's own code.
# Kept ASCII-only on purpose: Windows PowerShell 5.1 misreads UTF-8 without BOM.

param(
    [string]$ComputerName = "",
    [string]$UserName = "",
    [switch]$Local,
    [switch]$UseSSL,
    [int]$Port = 0,
    [string]$InstallRoot = "C:\gamehub",
    [string]$ServiceName = "gamehub_service",
    [int]$KeepAppBackups = 5,
    [switch]$Elevated
)

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$StateFile = Join-Path $env:APPDATA "GameCentralHub\deploy.json"

# Target paths are joined as strings: Join-Path validates the drive on THIS PC,
# which fails for e.g. D:\gamehub when the client has no D: drive.
function Join-RemotePath([string]$Base, [string]$Child) { return $Base.TrimEnd('\') + '\' + $Child.TrimStart('\') }
$RemoteDeployDir = Join-RemotePath $InstallRoot "deploy"

function Write-Step([string]$m) { Write-Host "`n[*] $m" -ForegroundColor Cyan }
function Write-OK([string]$m)   { Write-Host "[OK] $m" -ForegroundColor Green }
function Write-Warn([string]$m) { Write-Host "[!] $m" -ForegroundColor Yellow }
function Write-Err([string]$m)  { Write-Host "[X] $m" -ForegroundColor Red }

function Read-Default([string]$Prompt, [string]$Default) {
    $suffix = if ($Default) { " [$Default]" } else { "" }
    $value = Read-Host "$Prompt$suffix"
    if ([string]::IsNullOrWhiteSpace($value)) { return $Default }
    return $value.Trim()
}

function Confirm-Action([string]$Prompt, [bool]$DefaultYes = $false) {
    $hint = if ($DefaultYes) { "(S/n)" } else { "(s/N)" }
    $answer = Read-Host "$Prompt $hint"
    if ([string]::IsNullOrWhiteSpace($answer)) { return $DefaultYes }
    return ($answer -match '^(s|si|y|yes)$')
}

function Test-IsLocalAdmin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    return ([Security.Principal.WindowsPrincipal]::new($id)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function ConvertTo-PlainText([Security.SecureString]$Secure) {
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Secure)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
}

# ------------------------------------------------------------ bootstrap --

function Invoke-SelfElevate([hashtable]$BoundParams) {
    # Admin is needed locally for the installer and, in remote mode, to add the
    # server to TrustedHosts. Relaunch elevated with the same parameters.
    if (Test-IsLocalAdmin) { return }
    Write-Host "Pidiendo permisos de administrador..." -ForegroundColor Yellow
    $argList = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$PSCommandPath`"", "-Elevated")
    foreach ($key in $BoundParams.Keys) {
        $value = $BoundParams[$key]
        if ($value -is [System.Management.Automation.SwitchParameter]) {
            if ($value.IsPresent) { $argList += "-$key" }
        } else {
            $argList += "-$key"; $argList += "`"$value`""
        }
    }
    try {
        Start-Process -FilePath "powershell.exe" -Verb RunAs -ArgumentList $argList | Out-Null
    } catch {
        Write-Err "No se pudo elevar. Abre PowerShell como Administrador y ejecuta deploy.bat de nuevo."
        exit 1
    }
    exit 0
}

function Unblock-Project {
    # Files extracted from a downloaded ZIP carry Mark-of-the-Web; unblock them
    # so setup-server.ps1 and the rest run without prompts.
    try {
        Get-ChildItem -LiteralPath $ProjectRoot -Recurse -File -ErrorAction SilentlyContinue |
            Unblock-File -ErrorAction SilentlyContinue
    } catch { Write-Verbose "Unblock-Project skipped: $($_.Exception.Message)" }
}

# ---------------------------------------------------------------- state --

function Get-SavedState {
    try {
        if (Test-Path -LiteralPath $StateFile) {
            return Get-Content -LiteralPath $StateFile -Raw | ConvertFrom-Json
        }
    } catch { Write-Verbose "Saved state not read: $($_.Exception.Message)" }
    return $null
}

function Save-State([string]$Computer, [string]$User, [bool]$Ssl) {
    # Only host, user and transport are remembered - never the password.
    try {
        New-Item -ItemType Directory -Path (Split-Path $StateFile) -Force | Out-Null
        @{ ComputerName = $Computer; UserName = $User; UseSSL = $Ssl } |
            ConvertTo-Json | Set-Content -LiteralPath $StateFile -Encoding UTF8
    } catch { Write-Verbose "State not saved: $($_.Exception.Message)" }
}

# ----------------------------------------------------------- connection --

function Select-Mode {
    if ($Local) { return "local" }
    if ($ComputerName) { return "remote" }
    $isServer = $false
    try { $isServer = (Get-CimInstance Win32_OperatingSystem).ProductType -ne 1 } catch { Write-Verbose "OS product type not detected: $($_.Exception.Message)" }
    Write-Host ""
    Write-Host "Donde quieres instalar / gestionar Game Central Hub?" -ForegroundColor White
    Write-Host "  1. En ESTE equipo$(if ($isServer) { '   <- este equipo es un Windows Server' })"
    Write-Host "  2. En un servidor remoto por red (WinRM: IP + usuario + password)"
    $default = if ($isServer) { "1" } else { "2" }
    $choice = Read-Default "Opcion" $default
    if ($choice -eq "1") { return "local" }
    return "remote"
}

function Add-TrustedHost {
    # -Concatenate is a dynamic parameter of the WSMan provider (about_WSMan_Provider, 5.1);
    # the compatibility profile only knows static cmdlet parameters.
    [Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSUseCompatibleCommands', '',
        Justification = 'Set-Item -Concatenate is a WSMan provider dynamic parameter available in 5.1')]
    param([string]$Computer)
    # The registry copy is readable without the local WinRM service running.
    $current = $null
    try {
        $current = (Get-ItemProperty -LiteralPath "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WSMAN\Client" -Name trusted_hosts -ErrorAction Stop).trusted_hosts
    } catch { Write-Verbose "TrustedHosts not readable from the registry: $($_.Exception.Message)" }
    if ($current -eq "*") { return }
    if ($current) {
        $entries = $current -split ',' | ForEach-Object { $_.Trim() }
        if ($entries -contains $Computer) { return }
    }
    Write-Warn "$Computer no esta en TrustedHosts de este PC (necesario para WinRM por HTTP fuera de dominio)."
    if (-not (Confirm-Action "Anadir $Computer a TrustedHosts?" $true)) {
        Write-Warn "Sin TrustedHosts la conexion HTTP fallara. Alternativa: -UseSSL."
        return
    }
    $winrm = Get-Service WinRM
    if ($winrm.Status -ne "Running") { Start-Service WinRM }
    Set-Item WSMan:\localhost\Client\TrustedHosts -Value $Computer -Concatenate -Force
    Write-OK "$Computer anadido a TrustedHosts"
}

function Connect-Local {
    Write-OK "Modo local: se trabajara sobre este equipo ($env:COMPUTERNAME)"
    return @{ Local = $true; Session = $null; Computer = $env:COMPUTERNAME }
}

function Connect-Remote {
    $saved = Get-SavedState
    $computer = $ComputerName
    $user = $UserName
    $ssl = [bool]$UseSSL

    if (-not $computer) {
        $default = if ($saved) { $saved.ComputerName } else { "" }
        $computer = Read-Default "IP o nombre del servidor" $default
    }
    if (-not $computer) { throw "Se necesita la IP del servidor." }
    if (-not $UseSSL -and $saved -and $saved.ComputerName -eq $computer -and $saved.UseSSL) { $ssl = $true }

    $baseParams = @{ ComputerName = $computer; ErrorAction = "Stop" }
    if ($Port -gt 0) { $baseParams.Port = $Port }
    if ($ssl) {
        $baseParams.UseSSL = $true
        $baseParams.SessionOption = New-PSSessionOption -SkipCACheck -SkipCNCheck -SkipRevocationCheck
    } else {
        Add-TrustedHost $computer
    }

    for ($attempt = 1; $attempt -le 3; $attempt++) {
        if (-not $user) {
            $default = if ($saved -and $saved.UserName) { $saved.UserName } else { "Administrador" }
            Write-Host "Cuenta de administrador del servidor. En Windows en espanol suele ser 'Administrador'; en ingles 'Administrator'."
            $user = Read-Default "Usuario" $default
        }
        $password = Read-Host "Password de $user" -AsSecureString

        Write-Step "Conectando a $computer ($(if ($ssl) { 'HTTPS 5986' } else { 'HTTP 5985' }))..."
        $session = $null
        $usedName = $null
        foreach ($candidate in (Get-UserCandidate $computer $user)) {
            try {
                $cred = [System.Management.Automation.PSCredential]::new($candidate, $password)
                $session = New-PSSession @baseParams -Credential $cred
                $usedName = $candidate
                break
            } catch {
                $msg = $_.Exception.Message
                if ($msg -notmatch 'denied|denegado|logon failure|user name or password') {
                    # Not a credentials problem: network, WinRM off, TrustedHosts...
                    Write-Err $msg
                    Show-RemoteHelp
                    throw
                }
                Write-Host "    '$candidate': acceso denegado" -ForegroundColor DarkGray
            }
        }

        if ($session) {
            $isAdmin = Invoke-Command -Session $session -ScriptBlock {
                $id = [Security.Principal.WindowsIdentity]::GetCurrent()
                ([Security.Principal.WindowsPrincipal]::new($id)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
            }
            if (-not $isAdmin) {
                Remove-PSSession $session
                Write-Err "Conectado como $usedName, pero sin permisos de administrador."
                Show-RemoteHelp
                throw "La cuenta no es administradora en la sesion remota."
            }
            Save-State -Computer $computer -User ($usedName.Split('\')[-1]) -Ssl $ssl
            Write-OK "Conectado a $computer como $usedName"
            return @{ Local = $false; Session = $session; Computer = $computer }
        }

        Write-Err "Acceso denegado para '$user'."
        Show-RemoteHelp
        Write-Warn "Cada intento fallido cuenta para el bloqueo de cuenta de Windows (unos 10 en 10 min)."
        Write-Warn "Si no estas seguro de la password, comprueba antes en el servidor (ver arriba)."
        if ($attempt -lt 3 -and (Confirm-Action "Probar con otro usuario o password?")) {
            $user = ""
            continue
        }
        break
    }
    throw "No se pudo iniciar sesion en $computer."
}

function Get-UserCandidate([string]$Computer, [string]$User) {
    # At most TWO forms per password entry: every failed form is a failed logon,
    # and Windows Server 2025 / Windows 11 lock accounts (including the built-in
    # Administrator for network logons) after ~10 failures in 10 minutes.
    if ($User -match '[\\@]') { return @($User) }
    return @(".\$User", "$Computer\$User")
}

function Show-RemoteHelp {
    Write-Host ""
    Write-Host "Comprueba en la consola del servidor:" -ForegroundColor Yellow
    Write-Host "  whoami                         -> nombre real de la cuenta (p. ej. win-abc\administrator)" -ForegroundColor Yellow
    Write-Host "  Motivo exacto del rechazo (0xC000006A = password, 0xC0000064 = usuario, 0xC0000234 = bloqueada):" -ForegroundColor Yellow
    Write-Host '  Get-WinEvent -FilterHashtable @{LogName="Security";Id=4625} -MaxEvents 3 | % { $_.Properties[5].Value + " " + $_.Properties[7].Value + " " + $_.Properties[9].Value }' -ForegroundColor Yellow
    Write-Host "  Enable-PSRemoting -Force       -> activa WinRM y permite admins locales por red" -ForegroundColor Yellow
    Write-Host "Si la cuenta es administradora pero NO la integrada (Administrador), ademas:" -ForegroundColor Yellow
    Write-Host '  New-ItemProperty HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System -Name LocalAccountTokenFilterPolicy -Value 1 -PropertyType DWord -Force' -ForegroundColor Yellow
    Write-Host "O ejecuta alli deploy.bat en modo 'ESTE equipo' y usa la opcion R: hace todo lo anterior." -ForegroundColor Yellow
    Write-Host ""
}

# ------------------------------------------------- run code on the target --

function Invoke-OnTarget($Conn, [scriptblock]$Script, [object[]]$ArgumentList = @()) {
    if ($Conn.Local) {
        # Match remote semantics: native stderr must not become terminating errors.
        $ErrorActionPreference = "Continue"
        & $Script @ArgumentList
    } else {
        Invoke-Command -Session $Conn.Session -ScriptBlock $Script -ArgumentList $ArgumentList
    }
}

function Send-File($Conn, [string]$LocalPath, [string]$TargetDir) {
    $dest = Join-RemotePath $TargetDir (Split-Path $LocalPath -Leaf)
    $sizeMB = [math]::Round((Get-Item -LiteralPath $LocalPath).Length / 1MB, 1)
    if ($Conn.Local) {
        New-Item -ItemType Directory -Path $TargetDir -Force | Out-Null
        Copy-Item -LiteralPath $LocalPath -Destination $dest -Force
    } else {
        Invoke-Command -Session $Conn.Session -ArgumentList $TargetDir -ScriptBlock {
            param($d) New-Item -ItemType Directory -Path $d -Force | Out-Null
        }
        Write-Host "    Subiendo $sizeMB MB (puede tardar por WinRM)..."
        Copy-Item -LiteralPath $LocalPath -Destination $TargetDir -ToSession $Conn.Session -Force
    }
    return $dest
}

function Invoke-Manage($Conn, [string[]]$Arguments, [hashtable]$EnvVars = @{}, [switch]$Quiet) {
    # Runs app\manage.py on the target with the app's venv. Returns Code + Lines.
    $lines = New-Object System.Collections.Generic.List[string]
    $result = @{ Code = 1 }  # a hashtable: ForEach-Object below updates it while output streams
    Invoke-OnTarget -Conn $Conn -Script {
        param($root, $cliArgs, $envVars)
        $app = Join-Path $root "app"
        $py = Join-Path $app ".venv\Scripts\python.exe"
        $manage = Join-Path $app "manage.py"
        if (-not (Test-Path -LiteralPath $py) -or -not (Test-Path -LiteralPath $manage)) {
            "ERROR: el panel no esta instalado (o es anterior a manage.py). Usa la opcion 1."
            return 1
        }
        foreach ($k in $envVars.Keys) { Set-Item -Path "env:$k" -Value $envVars[$k] }
        Push-Location $app
        try {
            & $py $manage @cliArgs 2>&1 | ForEach-Object { "$_" }
            $exit = $LASTEXITCODE
        } finally {
            Pop-Location
            foreach ($k in $envVars.Keys) { Remove-Item -Path "env:$k" -ErrorAction SilentlyContinue }
        }
        return [int]$exit
    } -ArgumentList @($InstallRoot, $Arguments, $EnvVars) | ForEach-Object {
        if ($_ -is [int]) { $result.Code = $_ }
        else {
            $lines.Add("$_")
            if (-not $Quiet) {
                if ("$_" -like "ERROR:*") { Write-Err "$_" } else { Write-Host "    $_" }
            }
        }
    }
    return [pscustomobject]@{ Code = $result.Code; Lines = $lines }
}

# --------------------------------------------------------- target info --

function Get-TargetState($Conn) {
    Invoke-OnTarget -Conn $Conn -Script {
        param($root, $svcName)
        $app = Join-Path $root "app"
        $cfgPath = Join-Path $app "config.yaml"
        $svc = Get-Service -Name $svcName -ErrorAction SilentlyContinue
        $port = $null; $adminUser = "admin"
        $backups = Join-Path $root "gameservers\backups"
        if (Test-Path -LiteralPath $cfgPath) {
            $cfg = Get-Content -LiteralPath $cfgPath -Raw
            if ($cfg -match '(?m)^\s*port:\s*(\d+)') { $port = [int]$Matches[1] }
            if ($cfg -match '(?m)^\s*backups:\s*(.+?)\s*$') { $backups = $Matches[1].Trim("'`"") }
            if ($cfg -match '(?m)^\s*default_admin_username:\s*(.+?)\s*$') { $adminUser = $Matches[1].Trim("'`"") }
        }
        $version = $null
        $versionFile = Join-Path $app "DEPLOYED_VERSION.txt"
        if (Test-Path -LiteralPath $versionFile) { $version = (Get-Content -LiteralPath $versionFile -Raw).Trim() }
        $drive = (Get-Item -LiteralPath ([IO.Path]::GetPathRoot($root))).PSDrive
        $ips = @()
        try {
            $ips = @(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction Stop | Where-Object {
                $_.IPAddress -ne "127.0.0.1" -and $_.IPAddress -notlike "169.254.*" } |
                Select-Object -ExpandProperty IPAddress)
        } catch { Write-Verbose "IPv4 addresses not listed: $($_.Exception.Message)" }
        $nt = Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion"
        [pscustomobject]@{
            Installed     = (Test-Path -LiteralPath (Join-Path $app "main.py"))
            HasConfig     = (Test-Path -LiteralPath $cfgPath)
            ServiceStatus = if ($svc) { [string]$svc.Status } else { "NoInstalado" }
            Port          = $port
            AdminUser     = $adminUser
            BackupsDir    = $backups
            Version       = $version
            FreeGB        = if ($drive) { [math]::Round($drive.Free / 1GB, 1) } else { $null }
            IPs           = $ips
            GameProcesses = @(Get-Process -ErrorAction SilentlyContinue | Where-Object {
                                $_.Path -and $_.Path -like (Join-Path $root "gameservers\*") } |
                              Select-Object -ExpandProperty Name -Unique)
            OS            = $nt.ProductName
            InstallType   = $nt.InstallationType
        }
    } -ArgumentList @($InstallRoot, $ServiceName)
}

function Get-PanelUrl($Conn, $State) {
    if (-not $State.Port) { return @() }
    if ($Conn.Local) { return @($State.IPs | ForEach-Object { "http://${_}:$($State.Port)" }) }
    return @("http://$($Conn.Computer):$($State.Port)")
}

function Show-State($Conn) {
    $state = Get-TargetState $Conn
    Write-Host ""
    Write-Host "Equipo:       $($Conn.Computer)  ($($state.OS), $($state.InstallType))"
    Write-Host "Panel:        $(if ($state.Installed) { 'instalado' } else { 'no instalado' })   version: $(if ($state.Version) { $state.Version } else { '-' })"
    Write-Host "Servicio:     $($state.ServiceStatus)"
    foreach ($u in (Get-PanelUrl $Conn $state)) { Write-Host "URL:          $u" }
    Write-Host "Disco libre:  $($state.FreeGB) GB"
    if ($state.GameProcesses.Count) { Write-Host "Juegos activos: $($state.GameProcesses -join ', ')" -ForegroundColor Yellow }
    if ($state.Installed) {
        $servers = Get-GameServer $Conn
        if ($servers.Count) {
            Write-Host "Servidores de juego:"
            foreach ($s in $servers) { Write-Host "  [$($s.Id)] $($s.Name)  ($($s.Driver))  $($s.Path)" }
        }
    }
    return $state
}

function Get-GameServer($Conn) {
    $r = Invoke-Manage $Conn @("servers") -Quiet
    $list = @()
    foreach ($line in $r.Lines) {
        $p = $line -split '\|'
        if ($p.Count -ge 4 -and $p[0] -match '^\d+$') {
            $list += [pscustomobject]@{ Id = [int]$p[0]; Name = $p[1]; Driver = $p[2]; Path = $p[3] }
        }
    }
    return ,$list
}

function Select-GameServer($Conn) {
    $servers = Get-GameServer $Conn
    if (-not $servers.Count) { Write-Warn "No hay servidores de juego. Usa la opcion 3."; return $null }
    for ($i = 0; $i -lt $servers.Count; $i++) {
        Write-Host "  [$($i + 1)] $($servers[$i].Name)  ($($servers[$i].Driver))"
    }
    $pick = Read-Default "Servidor (numero)" "1"
    $idx = 0
    if (-not [int]::TryParse($pick, [ref]$idx) -or $idx -lt 1 -or $idx -gt $servers.Count) { Write-Err "Opcion no valida"; return $null }
    return $servers[$idx - 1]
}

# -------------------------------------------------------------- package --

function Get-LocalVersion {
    $stamp = Get-Date -Format "yyyy-MM-dd HH:mm"
    try {
        $sha = (& git -C $ProjectRoot rev-parse --short HEAD 2>$null)
        if ($LASTEXITCODE -eq 0 -and $sha) { return "$stamp ($sha)" }
    } catch { Write-Verbose "git not available for the version stamp: $($_.Exception.Message)" }
    return $stamp
}

function Read-RuntimeExclusion([string]$Path) {
    # Same list and format the installer reads (setup\runtime-exclude.txt, design D8).
    if (-not (Test-Path -LiteralPath $Path)) {
        throw "Falta $Path (lista de lo que no se envia al servidor). Descarga el proyecto completo."
    }
    return @(Get-Content -LiteralPath $Path | ForEach-Object { $_.Trim() } | Where-Object { $_ -and -not $_.StartsWith("#") })
}

function New-DeployPackage([bool]$IncludeRedist, [bool]$IncludeConfig, [string]$Version, [string]$OutputDir = $env:TEMP) {
    # The installer needs setup\, so unlike the installation the package keeps it; everything the
    # shared list names stays out of both.
    $exclusions = Read-RuntimeExclusion (Join-Path $ProjectRoot "setup\runtime-exclude.txt")
    $isExcluded = { param($name) foreach ($pattern in $exclusions) { if ($name -like $pattern) { return $true } }; return $false }
    $zipPath = Join-Path $OutputDir "gamehub_deploy_$PID.zip"
    if (Test-Path -LiteralPath $zipPath) { Remove-Item -LiteralPath $zipPath -Force }

    $rootLen = $ProjectRoot.TrimEnd('\').Length + 1
    $zip = [System.IO.Compression.ZipFile]::Open($zipPath, [System.IO.Compression.ZipArchiveMode]::Create)
    $count = 0
    try {
        $stack = New-Object System.Collections.Stack
        $stack.Push((Get-Item -LiteralPath $ProjectRoot))
        while ($stack.Count -gt 0) {
            $dir = $stack.Pop()
            foreach ($item in Get-ChildItem -LiteralPath $dir.FullName -Force) {
                $rel = $item.FullName.Substring($rootLen)
                if (& $isExcluded $item.Name) { continue }
                if ($item.PSIsContainer) {
                    if (-not $IncludeRedist -and $rel -ieq "setup\redist") { continue }
                    $stack.Push($item)
                    continue
                }
                if ($item.Extension -ieq ".zip") { continue }
                if (-not $IncludeConfig -and $rel -ieq "config.yaml") { continue }
                [void][System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
                    $zip, $item.FullName, ($rel -replace '\\', '/'), [System.IO.Compression.CompressionLevel]::Optimal)
                $count++
            }
        }
        $entry = $zip.CreateEntry("DEPLOYED_VERSION.txt")
        $writer = New-Object System.IO.StreamWriter($entry.Open())
        $writer.Write($Version)
        $writer.Dispose()
    } finally {
        $zip.Dispose()
    }
    $sizeMB = [math]::Round((Get-Item -LiteralPath $zipPath).Length / 1MB, 1)
    Write-OK "Paquete: $count archivos, $sizeMB MB"
    return $zipPath
}

function New-SaveCopyPackage {
    # Build a ZIP from a local save copy: a folder (kept as top-level dir, e.g.
    # savegame_backup/...) or a ZIP, plus optional extra files at the root
    # (e.g. enshrouded_server.json). The server-side restore maps it.
    Write-Host ""
    Write-Host "Copia de partida a restaurar (en ESTE equipo):"
    Write-Host "  - una carpeta (p. ej. ...\savegame_backup) o un .zip"
    Write-Host "  - una sola partida: no la carpeta que contiene todas tus copias"
    $source = (Read-Default "Ruta de la carpeta o ZIP" "").Trim('"')
    if (-not $source -or -not (Test-Path -LiteralPath $source)) { Write-Err "No existe: $source"; return $null }
    $item = Get-Item -LiteralPath $source
    $extras = @()
    Write-Host "Archivos extra para la raiz (p. ej. enshrouded_server.json). Solo si restauras una CARPETA"
    Write-Host "y el archivo esta fuera de ella; un ZIP preparado ya lo incluye -> pulsa Enter."
    $extraInput = Read-Default "Archivos extra, separados por ; (vacio = ninguno)" ""
    if ($extraInput) {
        # Relative names are looked up next to the source folder/ZIP.
        $baseDir = if ($item.PSIsContainer) { $item.Parent.FullName } else { $item.DirectoryName }
        foreach ($e in ($extraInput -split ';')) {
            $p = $e.Trim().Trim('"')
            if (-not $p) { continue }
            if (-not [IO.Path]::IsPathRooted($p)) { $p = Join-Path $baseDir $p }
            if (-not (Test-Path -LiteralPath $p -PathType Leaf)) {
                Write-Warn "No existe: $p (se ignora)"
                continue
            }
            $extras += $p
        }
    }
    $name = ($item.BaseName -replace '[^A-Za-z0-9_-]', '_')
    $zipPath = Join-Path $env:TEMP "gamehub_restore_${name}_$PID.zip"
    if (Test-Path -LiteralPath $zipPath) { Remove-Item -LiteralPath $zipPath -Force }

    if (-not $item.PSIsContainer -and $item.Extension -ieq ".zip" -and -not $extras) {
        Copy-Item -LiteralPath $source -Destination $zipPath
    } else {
        $zip = [System.IO.Compression.ZipFile]::Open($zipPath, "Create")
        try {
            if ($item.PSIsContainer) {
                $len = $item.Parent.FullName.TrimEnd('\').Length + 1
                Get-ChildItem -LiteralPath $item.FullName -Recurse -File -Force | ForEach-Object {
                    [void][System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
                        $zip, $_.FullName, ($_.FullName.Substring($len) -replace '\\', '/'))
                }
            } else {
                [void][System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $item.FullName, $item.Name)
            }
            foreach ($e in $extras) {
                [void][System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $e, (Split-Path $e -Leaf))
            }
        } finally { $zip.Dispose() }
    }
    Write-OK "Copia empaquetada: $([math]::Round((Get-Item -LiteralPath $zipPath).Length / 1MB, 1)) MB"
    return $zipPath
}

# ------------------------------------------------------------ actions --

function Invoke-InstallOrUpdate($Conn) {
    $state = Show-State $Conn
    $isUpdate = $state.Installed
    Write-Host ""
    if ($isUpdate) {
        Write-Host "Instalacion existente detectada -> ACTUALIZAR." -ForegroundColor White
        Write-Host "Se conservan: config.yaml, data\ (BD y usuarios), gameservers\ (juegos, partidas, backups), steamcmd\ y .venv." -ForegroundColor White
        if ($state.GameProcesses.Count) {
            Write-Warn "Hay servidores de juego corriendo ($($state.GameProcesses -join ', '))."
            Write-Warn "Al reiniciar el panel se detendran. Paralos desde el panel (y haz backup) antes de seguir."
        }
    } else {
        Write-Host "No hay instalacion en $InstallRoot -> INSTALAR desde cero." -ForegroundColor White
        Write-Host "Incluye prerequisitos (Python, VC++, DirectX, WinSW). Puede tardar 10-20 minutos." -ForegroundColor White
    }
    if (-not (Confirm-Action "Continuar?" $true)) { return }

    $version = Get-LocalVersion
    Write-Step "Empaquetando proyecto..."
    $includeRedist = (-not $isUpdate) -or (Confirm-Action "Incluir setup\redist (solo hace falta si faltan prerequisitos)?")
    $zipPath = New-DeployPackage -IncludeRedist $includeRedist -IncludeConfig (-not $state.HasConfig) -Version $version

    try {
        $staging = Join-RemotePath $RemoteDeployDir "staging"
        Invoke-OnTarget -Conn $Conn -Script {
            param($s)
            if (Test-Path -LiteralPath $s) { Remove-Item -LiteralPath $s -Recurse -Force }
            New-Item -ItemType Directory -Path $s -Force | Out-Null
        } -ArgumentList @($staging)
        $targetZip = Send-File -Conn $Conn -LocalPath $zipPath -TargetDir $RemoteDeployDir
        Write-OK "Paquete en $targetZip"

        if ($isUpdate) {
            Write-Step "Copia de seguridad de la version actual del panel..."
            $backupFile = Invoke-OnTarget -Conn $Conn -Script {
                param($root, $keep)
                Add-Type -AssemblyName System.IO.Compression.FileSystem
                $app = Join-Path $root "app"
                $data = Join-Path $root "data"
                $dir = Join-Path $root "deploy\backups"
                New-Item -ItemType Directory -Path $dir -Force | Out-Null
                $file = Join-Path $dir ("app-" + (Get-Date -Format "yyyyMMdd_HHmmss") + ".zip")
                $zip = [System.IO.Compression.ZipFile]::Open($file, "Create")
                try {
                    foreach ($pair in @(@($app, "app"), @($data, "data"))) {
                        $base = $pair[0]
                        if (-not (Test-Path -LiteralPath $base)) { continue }
                        $len = $base.TrimEnd('\').Length + 1
                        Get-ChildItem -LiteralPath $base -Recurse -File -Force | Where-Object {
                            $_.FullName -notmatch '\\(\.venv|__pycache__)\\'
                        } | ForEach-Object {
                            $rel = $pair[1] + "/" + ($_.FullName.Substring($len) -replace '\\', '/')
                            try {
                                [void][System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $_.FullName, $rel)
                            } catch { Write-Verbose "Skipped locked file ${rel}: $($_.Exception.Message)" }  # skip files locked by the running service
                        }
                    }
                } finally { $zip.Dispose() }
                Get-ChildItem -LiteralPath $dir -Filter "app-*.zip" | Sort-Object Name -Descending |
                    Select-Object -Skip $keep | Remove-Item -Force
                return $file
            } -ArgumentList @($InstallRoot, $KeepAppBackups)
            Write-OK "Backup: $backupFile"
        }

        Write-Step "Ejecutando setup-server.ps1 (la salida aparece abajo)..."
        $setupRun = @{ Code = 1 }  # a hashtable: ForEach-Object below updates it while output streams
        Invoke-OnTarget -Conn $Conn -Script {
            param($zipFile, $stagingDir, $root, $svcName)
            Expand-Archive -LiteralPath $zipFile -DestinationPath $stagingDir -Force
            $setup = Join-Path $stagingDir "setup\setup-server.ps1"
            & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $setup `
                -InstallRoot $root -AppDir (Join-Path $root "app") -ServiceName $svcName 2>&1 |
                ForEach-Object { "$_" }
            $code = $LASTEXITCODE
            if ($code -eq 0) {
                Copy-Item -LiteralPath (Join-Path $stagingDir "DEPLOYED_VERSION.txt") -Destination (Join-Path $root "app") -Force
            }
            Remove-Item -LiteralPath $zipFile -Force -ErrorAction SilentlyContinue
            Remove-Item -LiteralPath $stagingDir -Recurse -Force -ErrorAction SilentlyContinue
            return [int]$code
        } -ArgumentList @($targetZip, $staging, $InstallRoot, $ServiceName) | ForEach-Object {
            if ($_ -is [int]) { $setupRun.Code = $_ } else { Write-Host "    $_" }
        }

        if ($setupRun.Code -ne 0) {
            Write-Err "setup-server.ps1 termino con codigo $($setupRun.Code). Revisa la salida de arriba."
            if ($isUpdate) {
                if (Confirm-Action "Volver ahora a la version anterior (rollback a la copia recien hecha)?" $true) {
                    Invoke-Rollback $Conn -Latest
                } else {
                    Write-Warn "Puedes hacerlo despues con la opcion 9 (rollback)."
                }
            }
            return
        }

        $after = Get-TargetState $Conn
        Write-Host ""
        Write-OK "$(if ($isUpdate) { 'Actualizacion' } else { 'Instalacion' }) completada: version $version"
        Write-OK "Servicio: $($after.ServiceStatus)"
        foreach ($u in (Get-PanelUrl $Conn $after)) { Write-OK "Panel: $u" }
    } finally {
        Remove-Item -LiteralPath $zipPath -Force -ErrorAction SilentlyContinue
    }

    if (-not $isUpdate) {
        Write-Host ""
        Write-Host "Primera instalacion: el login es admin / admin y el panel pide una contrasena nueva al entrar." -ForegroundColor Yellow
        if (Confirm-Action "Asegurar el panel ahora (contrasena nueva + secret_key)?" $true) { Invoke-Secure $Conn }
        if ($Conn.Local -and (Confirm-Action "Permitir actualizar este servidor desde otro PC por red (WinRM)?" $true)) { Invoke-EnableRemote $Conn }
        if (Confirm-Action "Instalar un juego ahora (SteamCMD + servidor + copia de partida)?" $true) { Invoke-GameSetup $Conn }
    }
}

function Invoke-Secure($Conn) {
    Write-Host ""
    Write-Host "Nueva contrasena para el usuario del panel (minimo 8 caracteres)."
    while ($true) {
        $p1 = ConvertTo-PlainText (Read-Host "Contrasena nueva" -AsSecureString)
        $p2 = ConvertTo-PlainText (Read-Host "Repite la contrasena" -AsSecureString)
        if ($p1 -ne $p2) { Write-Err "No coinciden."; continue }
        if ($p1.Length -lt 8) { Write-Err "Demasiado corta."; continue }
        break
    }
    # Passed as a base64 environment variable: never on a command line.
    $b64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($p1))
    $p1 = $null; $p2 = $null
    $r = Invoke-Manage -Conn $Conn -Arguments @("secure") -EnvVars @{ GAMEHUB_NEW_PASSWORD_B64 = $b64 }
    if ($r.Code -ne 0) { Write-Err "No se pudo asegurar el panel."; return }
    Invoke-Restart $Conn
    Write-OK "Panel asegurado. Vuelve a iniciar sesion con la contrasena nueva."
}

function Invoke-GameSetup($Conn) {
    $state = Get-TargetState $Conn
    if (-not $state.Installed) { Write-Warn "Instala el panel primero (opcion 1)."; return }

    Write-Step "SteamCMD..."
    $r = Invoke-Manage $Conn @("steamcmd")
    if ($r.Code -ne 0) { Write-Err "SteamCMD no esta disponible."; return }

    $drivers = @()
    foreach ($line in (Invoke-Manage $Conn @("drivers") -Quiet).Lines) {
        $p = $line -split '\|'
        if ($p.Count -ge 3 -and $p[0] -ne "generic" -and $p[2]) {
            $drivers += [pscustomobject]@{ Name = $p[0]; Display = $p[1]; AppId = $p[2] }
        }
    }
    if (-not $drivers.Count) { Write-Err "No hay drivers de juegos Steam."; return }
    Write-Host ""
    Write-Host "Juegos disponibles:"
    $defaultIdx = 1
    for ($i = 0; $i -lt $drivers.Count; $i++) {
        Write-Host "  [$($i + 1)] $($drivers[$i].Display)  (app $($drivers[$i].AppId))"
        if ($drivers[$i].Name -eq "enshrouded") { $defaultIdx = $i + 1 }
    }
    $idx = 0
    $pick = Read-Default "Juego (numero)" "$defaultIdx"
    if (-not [int]::TryParse($pick, [ref]$idx) -or $idx -lt 1 -or $idx -gt $drivers.Count) { Write-Err "Opcion no valida"; return }
    $driver = $drivers[$idx - 1]

    $name = Read-Default "Nombre del servidor en el panel" $driver.Display
    $path = Read-Default "Carpeta de instalacion (vacio = $InstallRoot\gameservers\<nombre>)" ""
    $cliArgs = @("create-server", "--driver", $driver.Name, "--name", $name)
    if ($path) { $cliArgs += @("--path", $path) }
    $r = Invoke-Manage $Conn $cliArgs
    if ($r.Code -ne 0) { return }
    $idLine = $r.Lines | Where-Object { $_ -match '^ID=(\d+)$' } | Select-Object -Last 1
    $serverId = [int]($idLine -replace '^ID=', '')

    if (Confirm-Action "Descargar / actualizar el juego con SteamCMD ahora?" $true) {
        Write-Step "Instalando $($driver.Display) (la salida de SteamCMD aparece abajo)..."
        $r = Invoke-Manage $Conn @("install-game", "--id", "$serverId")
        if ($r.Code -ne 0) { Write-Err "La instalacion del juego fallo. Puedes repetirla desde el panel (Install / Update)."; return }
    }

    if (Confirm-Action "Restaurar una copia de partida antigua en este servidor?") {
        Invoke-RestoreCopy $Conn $serverId
    }

    Show-GamePort $Conn $serverId
    if (Confirm-Action "Arrancar el servidor de juego ahora?" $true) {
        Invoke-StartGame $Conn $serverId
    }
}

function Show-GamePort($Conn, [int]$ServerId) {
    $ports = @((Invoke-Manage $Conn @("ports", "--id", "$ServerId") -Quiet).Lines | Where-Object { $_ -match '^(UDP|TCP) \d+' })
    if (-not $ports.Count) { return }
    $state = Get-TargetState $Conn
    $ip = if ($Conn.Local) { ($state.IPs | Select-Object -First 1) } else { $Conn.Computer }
    Write-Host ""
    Write-Host "Para que entren jugadores desde Internet, redirige en el router:" -ForegroundColor White
    foreach ($p in $ports) { Write-Host "  $p  ->  $ip" -ForegroundColor White }
    Write-Host "(El firewall de Windows lo abre el driver al arrancar.)"
}

function Invoke-RestoreCopy($Conn, [int]$ServerId = 0) {
    $state = Get-TargetState $Conn
    if (-not $state.Installed) { Write-Warn "Instala el panel primero (opcion 1)."; return }
    if (-not $ServerId) {
        $server = Select-GameServer $Conn
        if (-not $server) { return }
        $ServerId = $server.Id
    }
    $zipPath = New-SaveCopyPackage
    if (-not $zipPath) { return }
    try {
        $uploads = Join-RemotePath $RemoteDeployDir "uploads"
        $targetZip = Send-File -Conn $Conn -LocalPath $zipPath -TargetDir $uploads
        Write-Step "Restaurando en el servidor (la partida actual se aparta antes)..."
        $r = Invoke-Manage $Conn @("restore", "--id", "$ServerId", "--zip", $targetZip)
        Invoke-OnTarget -Conn $Conn -Script { param($f) Remove-Item -LiteralPath $f -Force -ErrorAction SilentlyContinue } -ArgumentList @($targetZip)
        if ($r.Code -eq 0) { Write-OK "Copia restaurada. Tambien queda como backup en la pestana Backups del panel." }
    } finally {
        Remove-Item -LiteralPath $zipPath -Force -ErrorAction SilentlyContinue
    }
}

function Invoke-StartGame($Conn, [int]$ServerId = 0) {
    $state = Get-TargetState $Conn
    if ($state.ServiceStatus -ne "Running") { Write-Err "El panel no esta arrancado (opcion 7)."; return }
    if (-not $ServerId) {
        $server = Select-GameServer $Conn
        if (-not $server) { return }
        $ServerId = $server.Id
    }
    # Game processes belong to the panel service, so start it through the panel.
    $password = ConvertTo-PlainText (Read-Host "Contrasena del panel para '$($state.AdminUser)'" -AsSecureString)
    $result = Invoke-OnTarget -Conn $Conn -Script {
        param($port, $user, $pass, $id)
        $base = "http://127.0.0.1:$port"
        try {
            # Successful login = 303 + session cookie (followed to "/"); wrong password = 401.
            $null = Invoke-WebRequest -Uri "$base/login" -Method Post -UseBasicParsing -SessionVariable web `
                -Body @{ username = $user; password = $pass }
        } catch {
            if ("$($_.Exception.Message)" -match '401') { return "ERROR: contrasena del panel incorrecta" }
            return "ERROR: no se pudo iniciar sesion en el panel: " + $_.Exception.Message
        }
        if (-not ($web.Cookies.GetCookies([Uri]$base) | Where-Object { $_.Name -eq "session" })) {
            return "ERROR: contrasena del panel incorrecta"
        }
        try {
            $resp = Invoke-WebRequest -Uri "$base/servers/$id/start" -Method Post -UseBasicParsing -WebSession $web
            if ($resp.Content -match 'text-red-400[^>]*>([^<]+)') { return "ERROR: " + $Matches[1] }
            return "OK"
        } catch {
            # The panel explains the refusal in the response body (e.g. game not installed).
            # PS 7 gives it as plain text, PS 5.1 as the raw HTML fragment.
            $detail = "$($_.ErrorDetails.Message)".Trim()
            if ($detail -match '>([^<]+)<') { $detail = $Matches[1] }
            if ($detail -and $detail -notmatch '<') { return "ERROR: " + [System.Net.WebUtility]::HtmlDecode($detail) }
            return "ERROR: el panel rechazo el arranque (" + $_.Exception.Message + ")."
        }
    } -ArgumentList @($state.Port, $state.AdminUser, $password, $ServerId)
    $password = $null
    if ("$result" -eq "OK") { Write-OK "Servidor de juego arrancado. Consola y estado en el panel." }
    else { Write-Err "$result" }
}

function Invoke-Restart($Conn) {
    Write-Step "Reiniciando $ServiceName..."
    $status = Invoke-OnTarget -Conn $Conn -Script {
        param($n) Restart-Service -Name $n -Force; Start-Sleep -Seconds 3; [string](Get-Service -Name $n).Status
    } -ArgumentList @($ServiceName)
    Write-OK "Estado: $status"
}

function Show-Log($Conn) {
    $lines = [int](Read-Default "Lineas" "40")
    Invoke-OnTarget -Conn $Conn -Script {
        param($root, $n)
        $logs = Join-Path $root "logs"
        if (-not (Test-Path -LiteralPath $logs)) { "No existe $logs"; return }
        Get-ChildItem -LiteralPath $logs -Filter "*.log" | Sort-Object LastWriteTime -Descending |
            Select-Object -First 2 | ForEach-Object {
                "==== $($_.FullName)  ($($_.LastWriteTime))"
                Get-Content -LiteralPath $_.FullName -Tail $n
            }
    } -ArgumentList @($InstallRoot, $lines) | ForEach-Object { Write-Host $_ }
}

function Invoke-EnableRemote($Conn) {
    if (-not $Conn.Local) { Write-Warn "Solo en modo local (ejecutando la herramienta en el propio servidor)."; return }
    Write-Host ""
    Write-Host "Habilita WinRM para gestionar este servidor desde otro PC con deploy.bat."
    Write-Host "  LocalSubnet   = solo equipos de esta red (casa).  Recomendado."
    Write-Host "  Una IP publica = ademas, ese equipo desde Internet (requiere redirigir 5985 en el router)."
    $scope = Read-Default "Permitir desde" "LocalSubnet"
    try {
        Enable-PSRemoting -Force -SkipNetworkProfileCheck | Out-Null
        # Let local admin accounts other than the built-in one get a full token over
        # the network (otherwise WinRM answers "Access is denied").
        New-ItemProperty -Path "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System" `
            -Name LocalAccountTokenFilterPolicy -Value 1 -PropertyType DWord -Force | Out-Null
        # Home networks on Server Core are often classified "Public": that rule
        # decides who may connect. The LAN always stays allowed.
        $remote = if ($scope -ieq "LocalSubnet") { @("LocalSubnet") } else { @("LocalSubnet", $scope) }
        if (Get-NetFirewallRule -Name "WINRM-HTTP-In-TCP-PUBLIC" -ErrorAction SilentlyContinue) {
            Set-NetFirewallRule -Name "WINRM-HTTP-In-TCP-PUBLIC" -RemoteAddress $remote -Enabled True
        }
        Write-OK "Administracion remota habilitada (WinRM 5985, desde: $scope)."
        $state = Get-TargetState $Conn
        Write-Host "Desde otro PC: deploy.bat -> 'servidor remoto' -> IP: $($state.IPs -join ' o ')  usuario: Administrator"
    } catch {
        Write-Err ("No se pudo habilitar: " + $_.Exception.Message)
    }
}

function Invoke-Rollback($Conn, [switch]$Latest) {
    $list = Invoke-OnTarget -Conn $Conn -Script {
        param($root)
        $dir = Join-Path $root "deploy\backups"
        if (Test-Path -LiteralPath $dir) {
            Get-ChildItem -LiteralPath $dir -Filter "app-*.zip" | Sort-Object Name -Descending |
                ForEach-Object { $_.Name }
        }
    } -ArgumentList @($InstallRoot)
    if (-not $list) { Write-Warn "No hay copias anteriores del panel."; return }
    $list = @($list)
    if ($Latest) {
        $chosen = $list[0]
        $restoreData = $false
    } else {
        for ($i = 0; $i -lt $list.Count; $i++) { Write-Host "  [$($i + 1)] $($list[$i])" }
        $pick = Read-Default "Version a restaurar (numero)" "1"
        $idx = 0
        if (-not [int]::TryParse($pick, [ref]$idx) -or $idx -lt 1 -or $idx -gt $list.Count) { Write-Err "Opcion no valida"; return }
        $chosen = $list[$idx - 1]
        $restoreData = Confirm-Action "Restaurar tambien data\ (BD) de esa copia? (normalmente NO)"
        if (-not (Confirm-Action "Se detendra el panel y se restaurara $chosen. Continuar?")) { return }
    }

    Invoke-OnTarget -Conn $Conn -Script {
        param($root, $svcName, $file, $withData)
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $zipPath = Join-Path $root "deploy\backups\$file"
        Stop-Service -Name $svcName -Force -ErrorAction SilentlyContinue
        try {
            $zip = [System.IO.Compression.ZipFile]::OpenRead($zipPath)
            try {
                foreach ($entry in $zip.Entries) {
                    if (-not $entry.Name) { continue }
                    if (-not $withData -and $entry.FullName -like "data/*") { continue }
                    $dest = Join-Path $root ($entry.FullName -replace '/', '\')
                    New-Item -ItemType Directory -Path (Split-Path $dest) -Force | Out-Null
                    [System.IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $dest, $true)
                }
            } finally { $zip.Dispose() }
            "Restaurado $file."
        } finally {
            # Never leave the panel down, even if extraction failed halfway.
            Start-Service -Name $svcName -ErrorAction SilentlyContinue
            "Servicio: $((Get-Service -Name $svcName).Status)"
        }
    } -ArgumentList @($InstallRoot, $ServiceName, $chosen, $restoreData) | ForEach-Object { Write-OK $_ }
    Write-Warn "Si la version restaurada usa otras dependencias, ejecuta la opcion 1 desde esa version del codigo."
}

# ---------------------------------------------------------------- main --

# Dot-sourced (e.g. by Pester tests): define the functions above, run nothing.
if ($MyInvocation.InvocationName -eq '.') { return }

Invoke-SelfElevate $PSBoundParameters
Unblock-Project

Write-Host "`n=== Game Central Hub - Deploy ===" -ForegroundColor White
Write-Host "Proyecto: $ProjectRoot"

$conn = $null
$exitCode = 0
try {
    $mode = Select-Mode
    $conn = if ($mode -eq "local") { Connect-Local } else { Connect-Remote }
    $null = Show-State $conn
    while ($true) {
        Write-Host ""
        Write-Host "  1. Instalar / Actualizar el panel (auto-detecta)" -ForegroundColor White
        Write-Host "  2. Asegurar el panel (contrasena admin + secret_key)"
        Write-Host "  3. Instalar un juego (SteamCMD + servidor + copia de partida opcional)"
        Write-Host "  4. Restaurar una copia de partida en un servidor existente"
        Write-Host "  5. Arrancar un servidor de juego"
        Write-Host "  6. Estado"
        Write-Host "  7. Reiniciar panel"
        Write-Host "  8. Ver logs del panel"
        Write-Host "  9. Rollback del panel a una version anterior"
        if ($conn.Local) { Write-Host "  R. Habilitar administracion remota de este servidor (WinRM)" }
        Write-Host "  0. Salir"
        $choice = Read-Host "Opcion"
        try {
            switch ($choice) {
                "1" { Invoke-InstallOrUpdate $conn }
                "2" { Invoke-Secure $conn }
                "3" { Invoke-GameSetup $conn }
                "4" { Invoke-RestoreCopy $conn }
                "5" { Invoke-StartGame $conn }
                "6" { $null = Show-State $conn }
                "7" { Invoke-Restart $conn }
                "8" { Show-Log $conn }
                "9" { Invoke-Rollback $conn }
                { $_ -in "r", "R" } { Invoke-EnableRemote $conn }
                "0" { return }
                default { Write-Warn "Opcion no valida" }
            }
        } catch {
            Write-Err $_.Exception.Message
        }
    }
} catch {
    Write-Err $_.Exception.Message
    $exitCode = 1
} finally {
    if ($conn -and $conn.Session) { Remove-PSSession $conn.Session -ErrorAction SilentlyContinue }
    if ($Elevated) { Read-Host "Pulsa Enter para cerrar" | Out-Null }
}
exit $exitCode
