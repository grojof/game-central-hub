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

# Write-Step/OK/Warn, the manifest, verified downloads, the cache and the wheelhouse (shared with
# setup-server.ps1, so the PC and the server obtain and verify files the same way).
. (Join-Path $PSScriptRoot "prerequisites.ps1")
function Write-Err([string]$m)  { Write-Host "[X] $m" -ForegroundColor Red }

function Read-Default([string]$Prompt, [string]$Default) {
    $suffix = if ($Default) { " [$Default]" } else { "" }
    $value = Read-Host "$Prompt$suffix"
    if ([string]::IsNullOrWhiteSpace($value)) { return $Default }
    return $value.Trim()
}

function Confirm-Action([string]$Prompt, [bool]$DefaultYes = $false) {
    $hint = if ($DefaultYes) { "(Y/n)" } else { "(y/N)" }
    $answer = Read-Host "$Prompt $hint"
    if ([string]::IsNullOrWhiteSpace($answer)) { return $DefaultYes }
    return ($answer -match '^(y|yes|s|si)$')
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
    Write-Host "Asking for administrator rights..." -ForegroundColor Yellow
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
        Write-Err "Could not get administrator rights. Open PowerShell as Administrator and run deploy.bat again."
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
    Write-Host "Where do you want to install or manage Game Central Hub?" -ForegroundColor White
    Write-Host "  1. On THIS computer$(if ($isServer) { '   <- this computer is a Windows Server' })"
    Write-Host "  2. On a remote server over the network (WinRM: IP + user + password)"
    $default = if ($isServer) { "1" } else { "2" }
    $choice = Read-Default "Option" $default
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
    Write-Warn "$Computer is not in the TrustedHosts of this PC (needed for WinRM over HTTP outside a domain)."
    if (-not (Confirm-Action "Add $Computer to TrustedHosts?" $true)) {
        Write-Warn "Without TrustedHosts the HTTP connection will fail. Alternative: -UseSSL."
        return
    }
    $winrm = Get-Service WinRM
    if ($winrm.Status -ne "Running") { Start-Service WinRM }
    Set-Item WSMan:\localhost\Client\TrustedHosts -Value $Computer -Concatenate -Force
    Write-OK "$Computer added to TrustedHosts"
}

function Connect-Local {
    Write-OK "Local mode: working on this computer ($env:COMPUTERNAME)"
    return @{ Local = $true; Session = $null; Computer = $env:COMPUTERNAME }
}

function Connect-Remote {
    $saved = Get-SavedState
    $computer = $ComputerName
    $user = $UserName
    $ssl = [bool]$UseSSL

    if (-not $computer) {
        $default = if ($saved) { $saved.ComputerName } else { "" }
        $computer = Read-Default "Server IP or name" $default
    }
    if (-not $computer) { throw "The server IP is needed." }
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
            Write-Host "An administrator account of the server: usually 'Administrator' on an English Windows, 'Administrador' on a Spanish one."
            $user = Read-Default "User" $default
        }
        $password = Read-Host "Password of $user" -AsSecureString

        Write-Step "Connecting to $computer ($(if ($ssl) { 'HTTPS 5986' } else { 'HTTP 5985' }))..."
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
                Write-Host "    '$candidate': access denied" -ForegroundColor DarkGray
            }
        }

        if ($session) {
            $isAdmin = Invoke-Command -Session $session -ScriptBlock {
                $id = [Security.Principal.WindowsIdentity]::GetCurrent()
                ([Security.Principal.WindowsPrincipal]::new($id)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
            }
            if (-not $isAdmin) {
                Remove-PSSession $session
                Write-Err "Connected as $usedName, but without administrator rights."
                Show-RemoteHelp
                throw "The account is not an administrator in the remote session."
            }
            Save-State -Computer $computer -User ($usedName.Split('\')[-1]) -Ssl $ssl
            Write-OK "Connected to $computer as $usedName"
            return @{ Local = $false; Session = $session; Computer = $computer }
        }

        Write-Err "Access denied for '$user'."
        Show-RemoteHelp
        Write-Warn "Every failed attempt counts towards the Windows account lockout (about 10 in 10 minutes)."
        Write-Warn "If you are not sure of the password, check it on the server first (see above)."
        if ($attempt -lt 3 -and (Confirm-Action "Try another user or password?")) {
            $user = ""
            continue
        }
        break
    }
    throw "Could not log on to $computer."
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
    Write-Host "Check on the server console:" -ForegroundColor Yellow
    Write-Host "  whoami                         -> the real account name (e.g. win-abc\administrator)" -ForegroundColor Yellow
    Write-Host "  The exact reason for the refusal (0xC000006A = password, 0xC0000064 = user, 0xC0000234 = locked):" -ForegroundColor Yellow
    Write-Host '  Get-WinEvent -FilterHashtable @{LogName="Security";Id=4625} -MaxEvents 3 | % { $_.Properties[5].Value + " " + $_.Properties[7].Value + " " + $_.Properties[9].Value }' -ForegroundColor Yellow
    Write-Host "  Enable-PSRemoting -Force       -> turns WinRM on and lets local admins in over the network" -ForegroundColor Yellow
    Write-Host "If the account is an administrator but NOT the built-in one (Administrator), also:" -ForegroundColor Yellow
    Write-Host '  New-ItemProperty HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System -Name LocalAccountTokenFilterPolicy -Value 1 -PropertyType DWord -Force' -ForegroundColor Yellow
    Write-Host "Or run deploy.bat there in 'THIS computer' mode and use option R: it does all of the above." -ForegroundColor Yellow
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
        Write-Host "    Uploading $sizeMB MB (WinRM can be slow)..."
        Copy-Item -LiteralPath $LocalPath -Destination $TargetDir -ToSession $Conn.Session -Force
    }
    return $dest
}

function Invoke-Manage($Conn, [string[]]$Arguments, [hashtable]$EnvVars = @{}, [switch]$Quiet) {
    # Runs app\manage.py on the target with the panel's private runtime (<root>\python), or with
    # app\.venv on a server not yet updated to it (spec deploy-tool "Administration commands use the
    # panel's runtime"). Returns Code + Lines.
    $lines = New-Object System.Collections.Generic.List[string]
    $result = @{ Code = 1 }  # a hashtable: ForEach-Object below updates it while output streams
    Invoke-OnTarget -Conn $Conn -Script {
        param($root, $cliArgs, $envVars)
        $app = Join-Path $root "app"
        $py = Join-Path $root "python\python.exe"
        if (-not (Test-Path -LiteralPath $py)) { $py = Join-Path $app ".venv\Scripts\python.exe" }
        $manage = Join-Path $app "manage.py"
        if (-not (Test-Path -LiteralPath $py) -or -not (Test-Path -LiteralPath $manage)) {
            "ERROR: the panel is not installed on this server (or is older than manage.py). Use option 1 to install it."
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
            ServiceStatus = if ($svc) { [string]$svc.Status } else { "NotInstalled" }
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
    Write-Host "Computer:     $($Conn.Computer)  ($($state.OS), $($state.InstallType))"
    Write-Host "Panel:        $(if ($state.Installed) { 'installed' } else { 'not installed' })   version: $(if ($state.Version) { $state.Version } else { '-' })"
    Write-Host "Service:      $($state.ServiceStatus)"
    foreach ($u in (Get-PanelUrl $Conn $state)) { Write-Host "URL:          $u" }
    Write-Host "Free disk:    $($state.FreeGB) GB"
    if ($state.GameProcesses.Count) { Write-Host "Games running: $($state.GameProcesses -join ', ')" -ForegroundColor Yellow }
    if ($state.Installed) {
        $servers = Get-GameServer $Conn
        if ($servers.Count) {
            Write-Host "Game servers:"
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
    if (-not $servers.Count) { Write-Warn "There are no game servers. Use option 3."; return $null }
    for ($i = 0; $i -lt $servers.Count; $i++) {
        Write-Host "  [$($i + 1)] $($servers[$i].Name)  ($($servers[$i].Driver))"
    }
    $pick = Read-Default "Server (number)" "1"
    $idx = 0
    if (-not [int]::TryParse($pick, [ref]$idx) -or $idx -lt 1 -or $idx -gt $servers.Count) { Write-Err "Not a valid option"; return $null }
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
        throw "$Path is missing (the list of what is not sent to the server). Download the whole project."
    }
    return @(Get-Content -LiteralPath $Path | ForEach-Object { $_.Trim() } | Where-Object { $_ -and -not $_.StartsWith("#") })
}

# ------------------------------------------------------- prerequisites from the PC (design D10) --

function Update-LocalCache($Manifest, [string]$CacheRoot, [string]$Requirements) {
    # Downloads and verifies every prerequisite into the project's cache\ on this PC, and the locked
    # Python packages for the server into cache\wheels; what is already there and still matches is
    # not downloaded again (spec prerequisites-cache "The deploy tool brings the prerequisites from
    # the PC").
    Write-Step "Preparing the prerequisites on this PC ($CacheRoot)..."
    $files = @{}
    foreach ($entry in $Manifest.downloads) {
        try { $files[$entry.id] = Get-Prerequisite -Entry $entry -CacheRoot $CacheRoot }
        catch { throw "The prerequisites could not be prepared on this PC, so no package is sent. $($_.Exception.Message)" }
    }
    $tool = Join-Path $env:TEMP "gamehub_tool_python_$PID"
    try {
        $python = New-ToolPython -Zip $files["python"] -Folder $tool
        Get-Wheelhouse -Python $python -PipWheel $files["pip"] -Requirements $Requirements -WheelDir (Join-Path $CacheRoot "wheels") -ForServer
    } catch {
        throw "The Python packages could not be prepared on this PC, so no package is sent. $($_.Exception.Message)"
    } finally { Remove-ToolPython -Folder $tool }
    Write-OK "Prerequisites ready on this PC"
}

function Get-ServerCacheInventory($Conn, $Manifest) {
    # What the server's cache already holds, verified there: "file:<id>\<version>\<file>" for
    # pinned files whose hash matches and "wheel:<name>" for each wheel.
    $items = @($Manifest.downloads | ForEach-Object { [pscustomobject]@{ Path = (Get-PrerequisiteRelativePath $_); Sha = $_.sha256 } })
    return @(Invoke-OnTarget -Conn $Conn -Script {
        param($root, $pinned)
        $cache = Join-Path $root "cache"
        $sha = [System.Security.Cryptography.SHA256]::Create()   # not Get-FileHash: see Get-Sha256
        foreach ($item in $pinned) {
            $file = Join-Path $cache $item.Path
            if (-not (Test-Path -LiteralPath $file)) { continue }
            $stream = [System.IO.File]::OpenRead($file)
            try { $hash = ($sha.ComputeHash($stream) | ForEach-Object { $_.ToString("x2") }) -join "" } finally { $stream.Dispose() }
            if ($hash -eq $item.Sha) { "file:" + $item.Path }
        }
        $sha.Dispose()
        $wheels = Join-Path $cache "wheels"
        if (Test-Path -LiteralPath $wheels) {
            Get-ChildItem -LiteralPath $wheels -Filter "*.whl" -File | ForEach-Object { "wheel:" + $_.Name }
        }
    } -ArgumentList @($InstallRoot, $items))
}

function Get-PrerequisitePackageFile($Manifest, [string]$CacheRoot, [string]$Requirements, [string[]]$ServerHas = @()) {
    # The files of the PC cache to put in the package: every pinned file and every locked wheel the
    # server's cache does not already hold (spec scenario "Server already has part of them").
    $list = @()
    foreach ($entry in $Manifest.downloads) {
        $relative = Get-PrerequisiteRelativePath $entry
        if ($ServerHas -contains "file:$relative") { continue }
        $list += [pscustomobject]@{ Source = (Join-Path $CacheRoot $relative); Entry = "prerequisites\$relative" }
    }
    $locked = @{}
    foreach ($package in Get-LockedPackage $Requirements) { $locked["$(Get-WheelKey $package.Name)==$($package.Version)"] = $true }
    $wheels = Join-Path $CacheRoot "wheels"
    if (Test-Path -LiteralPath $wheels) {
        foreach ($wheel in Get-ChildItem -LiteralPath $wheels -Filter "*.whl" -File | Sort-Object Name) {
            $key = Get-WheelFileKey $wheel.Name
            if (-not $key -or -not $locked.ContainsKey($key) -or $ServerHas -contains "wheel:$($wheel.Name)") { continue }
            $list += [pscustomobject]@{ Source = $wheel.FullName; Entry = "prerequisites\wheels\$($wheel.Name)" }
        }
    }
    return $list
}

function New-DeployPackage([bool]$IncludeConfig, [string]$Version, [string]$OutputDir = $env:TEMP, [object[]]$Prerequisites = @()) {
    # The installer needs setup\, so unlike the installation the package keeps it; everything the
    # shared list names stays out of both. Prerequisites go in only when given (design D10), and the
    # old setup\redist folder never does.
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
                    if ($rel -ieq "setup\redist") { continue }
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
        foreach ($file in $Prerequisites) {
            [void][System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
                $zip, $file.Source, ($file.Entry -replace '\\', '/'), [System.IO.Compression.CompressionLevel]::Optimal)
            $count++
        }
        $entry = $zip.CreateEntry("DEPLOYED_VERSION.txt")
        $writer = New-Object System.IO.StreamWriter($entry.Open())
        $writer.Write($Version)
        $writer.Dispose()
    } finally {
        $zip.Dispose()
    }
    $sizeMB = [math]::Round((Get-Item -LiteralPath $zipPath).Length / 1MB, 1)
    Write-OK "Package: $count files, $sizeMB MB"
    return $zipPath
}

function New-SaveCopyPackage {
    # Build a ZIP from a local save copy: a folder (kept as top-level dir, e.g.
    # savegame_backup/...) or a ZIP, plus optional extra files at the root
    # (e.g. enshrouded_server.json). The server-side restore maps it.
    Write-Host ""
    Write-Host "Save copy to restore (on THIS computer):"
    Write-Host "  - a folder (e.g. ...\savegame_backup) or a .zip"
    Write-Host "  - one single save: not the folder that holds all your copies"
    $source = (Read-Default "Path of the folder or ZIP" "").Trim('"')
    if (-not $source -or -not (Test-Path -LiteralPath $source)) { Write-Err "Does not exist: $source"; return $null }
    $item = Get-Item -LiteralPath $source
    $extras = @()
    Write-Host "Extra files for the root (e.g. enshrouded_server.json). Only if you restore a FOLDER"
    Write-Host "and the file is outside it; a prepared ZIP already has it -> press Enter."
    $extraInput = Read-Default "Extra files, separated by ; (empty = none)" ""
    if ($extraInput) {
        # Relative names are looked up next to the source folder/ZIP.
        $baseDir = if ($item.PSIsContainer) { $item.Parent.FullName } else { $item.DirectoryName }
        foreach ($e in ($extraInput -split ';')) {
            $p = $e.Trim().Trim('"')
            if (-not $p) { continue }
            if (-not [IO.Path]::IsPathRooted($p)) { $p = Join-Path $baseDir $p }
            if (-not (Test-Path -LiteralPath $p -PathType Leaf)) {
                Write-Warn "Does not exist: $p (ignored)"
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
    Write-OK "Copy packaged: $([math]::Round((Get-Item -LiteralPath $zipPath).Length / 1MB, 1)) MB"
    return $zipPath
}

# ------------------------------------------------------------ actions --

function Invoke-InstallOrUpdate($Conn) {
    $state = Show-State $Conn
    $isUpdate = $state.Installed
    Write-Host ""
    if ($isUpdate) {
        Write-Host "Existing installation found -> UPDATE." -ForegroundColor White
        Write-Host "Kept: config.yaml, data\ (database and users), gameservers\ (games, saves, backups), steamcmd\ and the prerequisites cache." -ForegroundColor White
        if ($state.GameProcesses.Count) {
            Write-Warn "Game servers are running ($($state.GameProcesses -join ', '))."
            Write-Warn "They stop when the panel restarts. Stop them from the panel (and make a backup) before going on."
        }
    } else {
        Write-Host "No installation in $InstallRoot -> INSTALL from scratch." -ForegroundColor White
        Write-Host "Installs the panel and what it needs (its own Python, Visual C++, DirectX, WinSW). It can take 10-20 minutes." -ForegroundColor White
    }
    if (-not (Confirm-Action "Continue?" $true)) { return }

    $version = Get-LocalVersion
    $prerequisites = @()
    if (Confirm-Action "Include the prerequisites (only needed if the server has no internet access)?" (-not $isUpdate)) {
        $manifest = Read-PrerequisiteManifest -Path (Join-Path $ProjectRoot "prerequisites.json")
        $requirements = Join-Path $ProjectRoot "requirements.txt"
        $localCache = Join-Path $ProjectRoot "cache"
        Update-LocalCache -Manifest $manifest -CacheRoot $localCache -Requirements $requirements
        $serverHas = Get-ServerCacheInventory -Conn $Conn -Manifest $manifest
        $prerequisites = @(Get-PrerequisitePackageFile -Manifest $manifest -CacheRoot $localCache -Requirements $requirements -ServerHas $serverHas)
        Write-OK "$($prerequisites.Count) prerequisite files go in the package; the server's cache already holds the rest"
    }
    Write-Step "Packaging the project..."
    $zipPath = New-DeployPackage -IncludeConfig (-not $state.HasConfig) -Version $version -Prerequisites $prerequisites

    try {
        $staging = Join-RemotePath $RemoteDeployDir "staging"
        Invoke-OnTarget -Conn $Conn -Script {
            param($s)
            if (Test-Path -LiteralPath $s) { Remove-Item -LiteralPath $s -Recurse -Force }
            New-Item -ItemType Directory -Path $s -Force | Out-Null
        } -ArgumentList @($staging)
        $targetZip = Send-File -Conn $Conn -LocalPath $zipPath -TargetDir $RemoteDeployDir
        Write-OK "Package on the server: $targetZip"

        if ($isUpdate) {
            Write-Step "Backing up the current version of the panel..."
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

        Write-Step "Running setup-server.ps1 (its output follows)..."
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
            Write-Err "setup-server.ps1 ended with code $($setupRun.Code). See the output above."
            if ($isUpdate) {
                if (Confirm-Action "Go back to the previous version now (roll back to the copy just made)?" $true) {
                    Invoke-Rollback $Conn -Latest
                } else {
                    Write-Warn "You can do it later with option 9 (roll back)."
                }
            }
            return
        }

        $after = Get-TargetState $Conn
        Write-Host ""
        Write-OK "$(if ($isUpdate) { 'Update' } else { 'Installation' }) complete: version $version"
        Write-OK "Service: $($after.ServiceStatus)"
        foreach ($u in (Get-PanelUrl $Conn $after)) { Write-OK "Panel: $u" }
    } finally {
        Remove-Item -LiteralPath $zipPath -Force -ErrorAction SilentlyContinue
    }

    if (-not $isUpdate) {
        Write-Host ""
        Write-Host "First installation: log in with admin / admin; the panel then asks for a new password." -ForegroundColor Yellow
        if (Confirm-Action "Secure the panel now (new password + secret_key)?" $true) { Invoke-Secure $Conn }
        if ($Conn.Local -and (Confirm-Action "Allow updating this server from another PC over the network (WinRM)?" $true)) { Invoke-EnableRemote $Conn }
        if (Confirm-Action "Install a game now (SteamCMD + server + save copy)?" $true) { Invoke-GameSetup $Conn }
    }
}

function Invoke-Secure($Conn) {
    Write-Host ""
    Write-Host "New password for the panel user (at least 8 characters)."
    while ($true) {
        $p1 = ConvertTo-PlainText (Read-Host "New password" -AsSecureString)
        $p2 = ConvertTo-PlainText (Read-Host "Repeat the password" -AsSecureString)
        if ($p1 -ne $p2) { Write-Err "They do not match."; continue }
        if ($p1.Length -lt 8) { Write-Err "Too short."; continue }
        break
    }
    # Passed as a base64 environment variable: never on a command line.
    $b64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($p1))
    $p1 = $null; $p2 = $null
    $r = Invoke-Manage -Conn $Conn -Arguments @("secure") -EnvVars @{ GAMEHUB_NEW_PASSWORD_B64 = $b64 }
    if ($r.Code -ne 0) { Write-Err "Could not secure the panel."; return }
    Invoke-Restart $Conn
    Write-OK "Panel secured. Log in again with the new password."
}

function Invoke-GameSetup($Conn) {
    $state = Get-TargetState $Conn
    if (-not $state.Installed) { Write-Warn "Install the panel first (option 1)."; return }

    Write-Step "SteamCMD..."
    $r = Invoke-Manage $Conn @("steamcmd")
    if ($r.Code -ne 0) { Write-Err "SteamCMD is not available."; return }

    $drivers = @()
    foreach ($line in (Invoke-Manage $Conn @("drivers") -Quiet).Lines) {
        $p = $line -split '\|'
        if ($p.Count -ge 3 -and $p[0] -ne "generic" -and $p[2]) {
            $drivers += [pscustomobject]@{ Name = $p[0]; Display = $p[1]; AppId = $p[2] }
        }
    }
    if (-not $drivers.Count) { Write-Err "There are no Steam game drivers."; return }
    Write-Host ""
    Write-Host "Available games:"
    $defaultIdx = 1
    for ($i = 0; $i -lt $drivers.Count; $i++) {
        Write-Host "  [$($i + 1)] $($drivers[$i].Display)  (app $($drivers[$i].AppId))"
        if ($drivers[$i].Name -eq "enshrouded") { $defaultIdx = $i + 1 }
    }
    $idx = 0
    $pick = Read-Default "Game (number)" "$defaultIdx"
    if (-not [int]::TryParse($pick, [ref]$idx) -or $idx -lt 1 -or $idx -gt $drivers.Count) { Write-Err "Not a valid option"; return }
    $driver = $drivers[$idx - 1]

    $name = Read-Default "Server name in the panel" $driver.Display
    $path = Read-Default "Install folder (empty = $InstallRoot\gameservers\<name>)" ""
    $cliArgs = @("create-server", "--driver", $driver.Name, "--name", $name)
    if ($path) { $cliArgs += @("--path", $path) }
    $r = Invoke-Manage $Conn $cliArgs
    if ($r.Code -ne 0) { return }
    $idLine = $r.Lines | Where-Object { $_ -match '^ID=(\d+)$' } | Select-Object -Last 1
    $serverId = [int]($idLine -replace '^ID=', '')

    if (Confirm-Action "Download / update the game with SteamCMD now?" $true) {
        Write-Step "Installing $($driver.Display) (the SteamCMD output follows)..."
        $r = Invoke-Manage $Conn @("install-game", "--id", "$serverId")
        if ($r.Code -ne 0) { Write-Err "The game installation failed. You can repeat it from the panel (Install / Update)."; return }
    }

    if (Confirm-Action "Restore an old save copy on this server?") {
        Invoke-RestoreCopy $Conn $serverId
    }

    Show-GamePort $Conn $serverId
    if (Confirm-Action "Start the game server now?" $true) {
        Invoke-StartGame $Conn $serverId
    }
}

function Show-GamePort($Conn, [int]$ServerId) {
    $ports = @((Invoke-Manage $Conn @("ports", "--id", "$ServerId") -Quiet).Lines | Where-Object { $_ -match '^(UDP|TCP) \d+' })
    if (-not $ports.Count) { return }
    $state = Get-TargetState $Conn
    $ip = if ($Conn.Local) { ($state.IPs | Select-Object -First 1) } else { $Conn.Computer }
    Write-Host ""
    Write-Host "For players to join from the Internet, forward on the router:" -ForegroundColor White
    foreach ($p in $ports) { Write-Host "  $p  ->  $ip" -ForegroundColor White }
    Write-Host "(The panel opens these ports in Windows Firewall when the game starts; Settings > Network turns that off.)"
}

function Invoke-RestoreCopy($Conn, [int]$ServerId = 0) {
    $state = Get-TargetState $Conn
    if (-not $state.Installed) { Write-Warn "Install the panel first (option 1)."; return }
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
        Write-Step "Restoring on the server (the current save is set aside first)..."
        $r = Invoke-Manage $Conn @("restore", "--id", "$ServerId", "--zip", $targetZip)
        Invoke-OnTarget -Conn $Conn -Script { param($f) Remove-Item -LiteralPath $f -Force -ErrorAction SilentlyContinue } -ArgumentList @($targetZip)
        if ($r.Code -eq 0) { Write-OK "Copy restored. It is also kept as a backup in the Backups tab of the panel." }
    } finally {
        Remove-Item -LiteralPath $zipPath -Force -ErrorAction SilentlyContinue
    }
}

function Invoke-StartGame($Conn, [int]$ServerId = 0) {
    $state = Get-TargetState $Conn
    if ($state.ServiceStatus -ne "Running") { Write-Err "The panel is not running (option 7)."; return }
    if (-not $ServerId) {
        $server = Select-GameServer $Conn
        if (-not $server) { return }
        $ServerId = $server.Id
    }
    # Game processes belong to the panel service, so start it through the panel.
    $password = ConvertTo-PlainText (Read-Host "Panel password for '$($state.AdminUser)'" -AsSecureString)
    $result = Invoke-OnTarget -Conn $Conn -Script {
        param($port, $user, $pass, $id)
        $base = "http://127.0.0.1:$port"
        try {
            # Successful login = 303 + session cookie (followed to "/"); wrong password = 401.
            $null = Invoke-WebRequest -Uri "$base/login" -Method Post -UseBasicParsing -SessionVariable web `
                -Body @{ username = $user; password = $pass }
        } catch {
            if ("$($_.Exception.Message)" -match '401') { return "ERROR: wrong panel password" }
            return "ERROR: could not log in to the panel: " + $_.Exception.Message
        }
        if (-not ($web.Cookies.GetCookies([Uri]$base) | Where-Object { $_.Name -eq "session" })) {
            return "ERROR: wrong panel password"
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
            return "ERROR: the panel refused to start it (" + $_.Exception.Message + ")."
        }
    } -ArgumentList @($state.Port, $state.AdminUser, $password, $ServerId)
    $password = $null
    if ("$result" -eq "OK") { Write-OK "Game server started. Console and state are in the panel." }
    else { Write-Err "$result" }
}

function Invoke-Restart($Conn) {
    Write-Step "Restarting $ServiceName..."
    $status = Invoke-OnTarget -Conn $Conn -Script {
        param($n) Restart-Service -Name $n -Force; Start-Sleep -Seconds 3; [string](Get-Service -Name $n).Status
    } -ArgumentList @($ServiceName)
    Write-OK "State: $status"
}

function Show-Log($Conn) {
    $lines = [int](Read-Default "Lines" "40")
    Invoke-OnTarget -Conn $Conn -Script {
        param($root, $n)
        $logs = Join-Path $root "logs"
        if (-not (Test-Path -LiteralPath $logs)) { "$logs does not exist"; return }
        Get-ChildItem -LiteralPath $logs -Filter "*.log" | Sort-Object LastWriteTime -Descending |
            Select-Object -First 2 | ForEach-Object {
                "==== $($_.FullName)  ($($_.LastWriteTime))"
                Get-Content -LiteralPath $_.FullName -Tail $n
            }
    } -ArgumentList @($InstallRoot, $lines) | ForEach-Object { Write-Host $_ }
}

function Invoke-EnableRemote($Conn) {
    if (-not $Conn.Local) { Write-Warn "Only in local mode (running the tool on the server itself)."; return }
    Write-Host ""
    Write-Host "Turns on WinRM so another PC can manage this server with deploy.bat."
    Write-Host "  LocalSubnet  = only computers on this network (home). Recommended."
    Write-Host "  A public IP  = also that computer from the Internet (needs port 5985 forwarded on the router)."
    $scope = Read-Default "Allow from" "LocalSubnet"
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
        Write-OK "Remote management enabled (WinRM 5985, from: $scope)."
        $state = Get-TargetState $Conn
        Write-Host "From another PC: deploy.bat -> 'remote server' -> IP: $($state.IPs -join ' or ')  user: Administrator"
    } catch {
        Write-Err ("Could not enable it: " + $_.Exception.Message)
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
    if (-not $list) { Write-Warn "There are no earlier copies of the panel."; return }
    $list = @($list)
    if ($Latest) {
        $chosen = $list[0]
        $restoreData = $false
    } else {
        for ($i = 0; $i -lt $list.Count; $i++) { Write-Host "  [$($i + 1)] $($list[$i])" }
        $pick = Read-Default "Version to restore (number)" "1"
        $idx = 0
        if (-not [int]::TryParse($pick, [ref]$idx) -or $idx -lt 1 -or $idx -gt $list.Count) { Write-Err "Not a valid option"; return }
        $chosen = $list[$idx - 1]
        $restoreData = Confirm-Action "Also restore data\ (the database) from that copy? (usually NO)"
        if (-not (Confirm-Action "The panel will stop and $chosen will be restored. Continue?")) { return }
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
            "Restored $file."
        } finally {
            # Never leave the panel down, even if extraction failed halfway.
            Start-Service -Name $svcName -ErrorAction SilentlyContinue
            "Service: $((Get-Service -Name $svcName).Status)"
        }
    } -ArgumentList @($InstallRoot, $ServiceName, $chosen, $restoreData) | ForEach-Object { Write-OK $_ }
    Write-Warn "If the restored version uses other dependencies, run option 1 from that version of the code."
}

# ---------------------------------------------------------------- main --

# Dot-sourced (e.g. by Pester tests): define the functions above, run nothing.
if ($MyInvocation.InvocationName -eq '.') { return }

Invoke-SelfElevate $PSBoundParameters
Unblock-Project

Write-Host "`n=== Game Central Hub - Deploy ===" -ForegroundColor White
Write-Host "Project: $ProjectRoot"

$conn = $null
$exitCode = 0
try {
    $mode = Select-Mode
    $conn = if ($mode -eq "local") { Connect-Local } else { Connect-Remote }
    $null = Show-State $conn
    while ($true) {
        Write-Host ""
        Write-Host "  1. Install / update the panel (detected automatically)" -ForegroundColor White
        Write-Host "  2. Secure the panel (admin password + secret_key)"
        Write-Host "  3. Install a game (SteamCMD + server + optional save copy)"
        Write-Host "  4. Restore a save copy on an existing server"
        Write-Host "  5. Start a game server"
        Write-Host "  6. State"
        Write-Host "  7. Restart the panel"
        Write-Host "  8. Show the panel logs"
        Write-Host "  9. Roll the panel back to an earlier version"
        if ($conn.Local) { Write-Host "  R. Enable remote management of this server (WinRM)" }
        Write-Host "  0. Exit"
        $choice = Read-Host "Option"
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
                default { Write-Warn "Not a valid option" }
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
    if ($Elevated) { Read-Host "Press Enter to close" | Out-Null }
}
exit $exitCode
