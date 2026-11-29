# End-to-end check of setup\setup-server.ps1 on a real Windows machine (design D9, task 7.3).
# It installs the panel as a real Windows service, so run it ONLY on a disposable machine: the CI
# runner (installer-e2e job) or a test VM, as Administrator. Never on a production server.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File tests\e2e\Test-InstallerE2E.ps1 -Root C:\gamehub-e2e
#
# Steps: fresh install -> panel answers /login, venv is Python 3.14, no development files ->
# change secret_key and add a leftover folder -> second run (update) -> secret_key kept, leftover
# removed, panel answers again. Remove-InstallerE2E cleans up the service and firewall rule.

[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSReviewUnusedParameter', '',
    Justification = 'The parameters are read by the functions below; the rule only checks the declaring scope')]
param(
    [Parameter(Mandatory = $true)][string]$Root,
    [string]$ServiceName = "gamehub_e2e",
    [int]$Port = 9191,
    [switch]$CleanupOnly
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$setup = Join-Path $repoRoot "setup\setup-server.ps1"
$app = Join-Path $Root "app"
$venvPython = Join-Path $app ".venv\Scripts\python.exe"
$configPath = Join-Path $app "config.yaml"

function Write-Check([string]$Message) { Write-Host "[e2e] $Message" -ForegroundColor Cyan }

function Assert-True([bool]$Condition, [string]$Message) {
    if (-not $Condition) { throw "E2E check failed: $Message" }
    Write-Host "[ok] $Message" -ForegroundColor Green
}

function Invoke-Installer {
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $setup -InstallRoot $Root -AppDir $app `
        -ServiceName $ServiceName -StartPort $Port `
        -SkipServerCoreAppCompatInstall -SkipMediaFoundationInstall -SkipDirectXInstall
    if ($LASTEXITCODE -ne 0) { throw "setup-server.ps1 exited with code $LASTEXITCODE" }
}

function Wait-Login([int]$TimeoutSeconds = 90) {
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    $lastError = ""
    while ((Get-Date) -lt $deadline) {
        try {
            $response = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$Port/login" -TimeoutSec 5
            if ($response.StatusCode -eq 200) { return }
        } catch { $lastError = $_.Exception.Message }
        Start-Sleep -Seconds 2
    }
    $log = Join-Path $Root "logs\$ServiceName.err.log"
    if (Test-Path -LiteralPath $log) { Get-Content -LiteralPath $log -Tail 40 | Write-Host }
    throw "The panel did not answer http://127.0.0.1:$Port/login within $TimeoutSeconds s: $lastError"
}

function Get-SecretKey {
    $value = & $venvPython -c "import sys, yaml; print(yaml.safe_load(open(sys.argv[1], encoding='utf-8'))['app']['secret_key'])" $configPath
    if ($LASTEXITCODE -ne 0) { throw "could not read $configPath" }
    return "$value".Trim()
}

function Remove-InstallerE2E {
    $wrapper = Join-Path $Root "tools\$ServiceName.exe"
    if (Get-Service -Name $ServiceName -ErrorAction SilentlyContinue) {
        if (Test-Path -LiteralPath $wrapper) {
            & $wrapper stop 2>$null | Out-Null
            & $wrapper uninstall 2>$null | Out-Null
        }
    }
    Get-NetFirewallRule -DisplayName "Game Central Hub ($ServiceName)" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    # Games are detached from the service: a failed run may leave the mock game behind.
    Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like "*mock_server.py*" } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Write-Check "cleaned up service $ServiceName and its firewall rule"
}

if ($CleanupOnly) { Remove-InstallerE2E; return }

Write-Check "1/2 fresh installation into $Root"
Invoke-Installer
Wait-Login
Assert-True ((Get-Service -Name $ServiceName).Status -eq "Running") "service $ServiceName is running"
$minor = (& $venvPython -c "import sys; print('%d.%d' % sys.version_info[:2])").Trim()
Assert-True ($minor -eq "3.14") "the venv runs Python 3.14 (got $minor)"
& $venvPython -m pip check | Write-Host
Assert-True ($LASTEXITCODE -eq 0) "pip check reports no broken requirements"
foreach ($name in "tests", "openspec", "analysis", "docs", "tools", "setup", ".github", "pyproject.toml") {
    Assert-True (-not (Test-Path -LiteralPath (Join-Path $app $name))) "$name was not installed"
}

Write-Check "2/2 update keeps config.yaml and removes development leftovers"
& $venvPython -c "import sys, yaml; p = sys.argv[1]; d = yaml.safe_load(open(p, encoding='utf-8')); d['app']['secret_key'] = 'e2e-installed-secret'; yaml.safe_dump(d, open(p, 'w', encoding='utf-8'), sort_keys=False)" $configPath
if ($LASTEXITCODE -ne 0) { throw "could not edit $configPath" }
New-Item -ItemType Directory -Force -Path (Join-Path $app "openspec") | Out-Null
Set-Content -LiteralPath (Join-Path $app "openspec\left-over.md") -Value "from an older installer"
Invoke-Installer
Wait-Login
Assert-True ((Get-SecretKey) -eq "e2e-installed-secret") "the update kept the installed secret_key"
Assert-True (-not (Test-Path -LiteralPath (Join-Path $app "openspec"))) "the update removed the openspec leftover"

Write-Check "3/3 a running game survives a restart of the service and is re-attached"
$mock = Join-Path $repoRoot "tools\mock_server.py"   # tools\ is not installed: use the checkout's copy
# First login with the default password: the panel asks for a new one before anything else.
$login = @{ username = "admin"; password = "admin" }
$first = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$Port/login" -Method Post -Body $login -SessionVariable web
Assert-True ($first.Content -like '*action="/account/password"*') "the first login with admin/admin asks for a new password"
$newPassword = "e2e-" + [guid]::NewGuid().ToString("N")
Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$Port/account/password" -Method Post -WebSession $web `
    -Body @{ new = $newPassword; again = $newPassword } | Out-Null
$login = @{ username = "admin"; password = $newPassword }
$gameDir = Join-Path $Root "gameservers\e2e-mock"
New-Item -ItemType Directory -Force -Path $gameDir | Out-Null
Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$Port/servers" -Method Post -WebSession $web `
    -Body @{ name = "E2E Mock"; driver_name = "generic"; install_path = $gameDir } | Out-Null
$serverId = (& $venvPython (Join-Path $app "manage.py") servers | Select-String -Pattern '^(\d+)\|E2E Mock\|' |
    ForEach-Object { $_.Matches[0].Groups[1].Value } | Select-Object -First 1)
Assert-True ([bool]$serverId) "a generic server was created through the panel (id $serverId)"
Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$Port/servers/$serverId/config" -Method Post -WebSession $web `
    -Body @{ executable = $venvPython; arguments = $mock } | Out-Null
Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$Port/servers/$serverId/start" -Method Post -WebSession $web | Out-Null

function Get-ServerState([object]$Session) {
    $html = (Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$Port/servers/$serverId/controls" -WebSession $Session).Content
    if ($html -match 'data-state="(\w+)"') { return $Matches[1] }
    return ""
}
function Get-MockProcess {
    Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like "*mock_server.py*" }
}
$deadline = (Get-Date).AddSeconds(30)
while ((Get-ServerState $web) -ne "running" -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 500 }
Assert-True ((Get-ServerState $web) -eq "running") "the game started from the panel is running"
$before = @(Get-MockProcess | ForEach-Object { $_.ProcessId })
Assert-True ($before.Count -ge 1) "the game process exists (pid $($before -join ','))"

Restart-Service -Name $ServiceName
Wait-Login
Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$Port/login" -Method Post -Body $login -SessionVariable web2 | Out-Null
$after = @(Get-MockProcess | ForEach-Object { $_.ProcessId })
Assert-True (($after -join ',') -eq ($before -join ',')) "the game kept the same process after the service restart ($($after -join ','))"
Assert-True ((Get-ServerState $web2) -eq "running") "the restarted panel re-attached and shows the server running"
$serviceLog = Join-Path $Root "logs\$ServiceName.out.log"
if (Test-Path -LiteralPath $serviceLog) {
    Select-String -Path $serviceLog -Pattern "Reconciled:" | Select-Object -Last 1 | ForEach-Object { Write-Check $_.Line.Trim() }
}

Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$Port/servers/$serverId/stop" -Method Post -WebSession $web2 | Out-Null
$deadline = (Get-Date).AddSeconds(30)
while ((Get-ServerState $web2) -ne "stopped" -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 500 }
Assert-True ((Get-ServerState $web2) -eq "stopped") "stopping from the panel after the re-attach works"
Assert-True (@(Get-MockProcess).Count -eq 0) "no game process is left"
Write-Check "installer end-to-end check passed"
