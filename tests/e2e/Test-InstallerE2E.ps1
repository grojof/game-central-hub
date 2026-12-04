# End-to-end check of setup\setup-server.ps1 on a real Windows machine (design D9 of change
# server-runtime-and-jobs; design D12 of change prerequisites-cache).
# It installs the panel as a real Windows service, so run it ONLY on a disposable machine: the CI
# runner (installer-e2e job) or a test VM, as Administrator. Never on a production server.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File tests\e2e\Test-InstallerE2E.ps1 -Root C:\gamehub-e2e
#
# Steps: every pinned prerequisite still downloads and matches -> fresh install -> panel answers
# /login from the private Python runtime, no venv, no development files, only Administrators and
# SYSTEM in the folder -> change secret_key and add a leftover folder -> update -> secret_key kept,
# leftover removed -> offline update that rebuilds the runtime from the cache alone -> a running
# game survives a service restart -> an update from a release package (9.9.9) through the panel's
# updater, and a failing one that is put back. Remove-InstallerE2E cleans up the service and
# firewall rule.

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
$python = Join-Path $Root "python\python.exe"
$configPath = Join-Path $app "config.yaml"

function Write-Check([string]$Message) { Write-Host "[e2e] $Message" -ForegroundColor Cyan }

function Assert-True([bool]$Condition, [string]$Message) {
    if (-not $Condition) { throw "E2E check failed: $Message" }
    Write-Host "[ok] $Message" -ForegroundColor Green
}

function Invoke-Installer([switch]$Offline) {
    # Returns the installer's output lines, also shown as they arrive.
    $extra = @()
    if ($Offline) { $extra += "-Offline" }
    $lines = @(& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $setup -InstallRoot $Root -AppDir $app `
        -ServiceName $ServiceName -StartPort $Port `
        -SkipServerCoreAppCompatInstall -SkipMediaFoundationInstall -SkipDirectXInstall @extra 2>&1 |
        ForEach-Object { $text = "$_"; Write-Host $text; $text })
    if ($LASTEXITCODE -ne 0) { throw "setup-server.ps1 exited with code $LASTEXITCODE" }
    return $lines
}

function Assert-PrivateRuntime {
    # The service runs the panel with <Root>\python\python.exe (-u run.py), whose module path is
    # exactly the embeddable standard library, the runtime, its packages and the application.
    [xml]$definition = Get-Content -LiteralPath (Join-Path $Root "tools\$ServiceName.xml") -Raw
    Assert-True ($definition.service.executable -eq $python) "the service runs $python (got $($definition.service.executable))"
    Assert-True ($definition.service.arguments -eq "-u run.py") "the service runs -u run.py"
    $pth = [IO.File]::ReadAllText((Join-Path $Root "python\python314._pth"))
    Assert-True ($pth -eq "python314.zip`r`n.`r`nLib\site-packages`r`n$app`r`n") "python314._pth lists exactly the stdlib, the runtime, its packages and $app"
    $version = (& $python -c "import sys; print('%d.%d.%d' % sys.version_info[:3])").Trim()
    Assert-True ($version -eq "3.14.10") "the private runtime is Python 3.14.10 (got $version)"
    Assert-True (-not (Test-Path -LiteralPath (Join-Path $app ".venv"))) "there is no app\.venv"
    $running = @(Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.ExecutablePath -eq $python })
    Assert-True ($running.Count -ge 1) "the panel process runs from the private runtime"
}

function Assert-InstallRootAccess {
    $acl = Get-Acl -LiteralPath $Root
    $rules = @($acl.GetAccessRules($true, $true, [System.Security.Principal.SecurityIdentifier]))
    $sids = @($rules | ForEach-Object { $_.IdentityReference.Value } | Sort-Object)
    Assert-True $acl.AreAccessRulesProtected "$Root inherits nothing from its parent"
    Assert-True (($sids -join ",") -eq "S-1-5-18,S-1-5-32-544") "only SYSTEM and Administrators have access to $Root (got $($sids -join ','))"
    $full = [System.Security.AccessControl.FileSystemRights]::FullControl
    Assert-True (@($rules | Where-Object { ($_.FileSystemRights -band $full) -ne $full }).Count -eq 0) "both have full control"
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
    $value = & $python -c "import sys, yaml; print(yaml.safe_load(open(sys.argv[1], encoding='utf-8'))['app']['secret_key'])" $configPath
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
    # A failed run may leave the e2e game server's own rule (the panel removes it when it deletes the server).
    Get-NetFirewallRule -DisplayName "Game Central Hub - server *" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    # Games are detached from the service: a failed run may leave the mock game behind.
    Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like "*mock_server.py*" } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Write-Check "cleaned up service $ServiceName and its firewall rule"
}

if ($CleanupOnly) { Remove-InstallerE2E; return }

Write-Check "1/6 every pinned prerequisite still downloads from its official address and matches"
. (Join-Path $repoRoot "setup\prerequisites.ps1")
$manifest = Read-PrerequisiteManifest -Path (Join-Path $repoRoot "prerequisites.json")
$checkCache = Join-Path $env:TEMP "gamehub-e2e-manifest-$PID"
try {
    foreach ($entry in $manifest.downloads) {
        Get-Prerequisite -Entry $entry -CacheRoot $checkCache | Out-Null
        Assert-True $true "$($entry.name) $($entry.version) downloads and matches its SHA256"
    }
} finally { Remove-Item -LiteralPath $checkCache -Recurse -Force -ErrorAction SilentlyContinue }

Write-Check "2/6 fresh installation into $Root"
Invoke-Installer | Out-Null
Wait-Login
Assert-True ((Get-Service -Name $ServiceName).Status -eq "Running") "service $ServiceName is running"
Assert-PrivateRuntime
Assert-InstallRootAccess
foreach ($name in "tests", "openspec", "analysis", "docs", "tools", "setup", ".github", "pyproject.toml", "prerequisites", "cache") {
    Assert-True (-not (Test-Path -LiteralPath (Join-Path $app $name))) "$name was not installed"
}
Assert-True (Test-Path -LiteralPath (Join-Path $app "prerequisites.json")) "the prerequisites manifest was installed"
foreach ($id in "python", "pip", "winsw") {
    $entry = Get-ManifestEntry -Manifest $manifest -Id $id
    Assert-True (Test-PinnedFile (Join-Path $Root "cache\$(Get-PrerequisiteRelativePath $entry)") $entry) "the cache holds a verified $($entry.file)"
}
$missingWheels = @(Get-MissingWheel -Requirements (Join-Path $app "requirements.txt") -Folders @((Join-Path $Root "cache\wheels")))
Assert-True ($missingWheels.Count -eq 0) "the cache holds a wheel of every locked package"

Write-Check "3/6 update keeps config.yaml and removes development leftovers"
& $python -c "import sys, yaml; p = sys.argv[1]; d = yaml.safe_load(open(p, encoding='utf-8')); d['app']['secret_key'] = 'e2e-installed-secret'; yaml.safe_dump(d, open(p, 'w', encoding='utf-8'), sort_keys=False)" $configPath
if ($LASTEXITCODE -ne 0) { throw "could not edit $configPath" }
New-Item -ItemType Directory -Force -Path (Join-Path $app "openspec") | Out-Null
Set-Content -LiteralPath (Join-Path $app "openspec\left-over.md") -Value "from an older installer"
$update = Invoke-Installer
Wait-Login
Assert-True ((Get-SecretKey) -eq "e2e-installed-secret") "the update kept the installed secret_key"
Assert-True (-not (Test-Path -LiteralPath (Join-Path $app "openspec"))) "the update removed the openspec leftover"
Assert-True (@($update | Where-Object { $_ -like "*Downloading*" }).Count -eq 0) "the update downloaded nothing: everything came from the cache"

Write-Check "4/6 offline update rebuilds the runtime from the cache alone"
Remove-Item -LiteralPath (Join-Path $Root "python\runtime.json")    # forces a rebuild of the runtime
$offline = Invoke-Installer -Offline
Wait-Login
Assert-True (@($offline | Where-Object { $_ -like "*Building the Python runtime*" }).Count -eq 1) "the offline run built the runtime again"
Assert-True (@($offline | Where-Object { $_ -like "*Downloading*" }).Count -eq 0) "the offline run downloaded nothing"
Assert-PrivateRuntime
Assert-True ((Get-SecretKey) -eq "e2e-installed-secret") "the offline update kept the installed secret_key"

Write-Check "5/6 a running game survives a restart of the service and is re-attached"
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
$serverId = (& $python (Join-Path $app "manage.py") servers | Select-String -Pattern '^(\d+)\|E2E Mock\|' |
    ForEach-Object { $_.Matches[0].Groups[1].Value } | Select-Object -First 1)
Assert-True ([bool]$serverId) "a generic server was created through the panel (id $serverId)"
Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$Port/servers/$serverId/config" -Method Post -WebSession $web `
    -Body @{ executable = $python; arguments = $mock; ports = "udp 27999" } | Out-Null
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

Write-Check "the panel opened the game's port in Windows Firewall for its executable only, and removes it with the server"
$ruleName = "Game Central Hub - server $serverId (UDP)"
$rule = @(Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue)
Assert-True ($rule.Count -eq 1) "the rule '$ruleName' exists"
Assert-True ($rule[0].Direction -eq "Inbound" -and $rule[0].Action -eq "Allow" -and "$($rule[0].Enabled)" -eq "True") "it is an enabled inbound allow rule"
$program = ($rule[0] | Get-NetFirewallApplicationFilter).Program
Assert-True ($program -ieq $python) "it is limited to the game's executable (got $program)"
$filter = $rule[0] | Get-NetFirewallPortFilter
Assert-True ($filter.Protocol -eq "UDP" -and "$($filter.LocalPort)" -eq "27999") "it opens UDP 27999 (got $($filter.Protocol) $($filter.LocalPort))"
Assert-True (@(Get-NetFirewallRule -DisplayName "Game Central Hub - server $serverId (TCP)" -ErrorAction SilentlyContinue).Count -eq 0) "there is no TCP rule: the server declares no TCP port"
Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$Port/servers/$serverId" -Method Delete -WebSession $web2 `
    -Headers @{ "HX-Request" = "true" } | Out-Null
Assert-True (@(Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue).Count -eq 0) "deleting the server removed its rule"

Write-Check "6/6 an update from a release package, and a failing one that is put back (change panel-updates)"
# The installed runtime asks GitHub for the latest release over HTTPS verified by Windows
# (core.https with truststore, change update-safety).
$latest = (& $python -c "from core import updates; release = updates.fetch_latest(); print(release.version if release else 'none')" |
    Select-Object -Last 1)
Assert-True ($LASTEXITCODE -eq 0 -and $latest -match '^\d+\.\d+\.\d+$') "the installed panel reads the latest release from GitHub (got $latest)"
# The release package of this checkout as version 9.9.9, built by the release rules (the CHANGELOG
# section is not needed for the package itself).
. (Join-Path $repoRoot "setup\build-release.ps1")
$dist = Join-Path $Root "e2e-dist"
New-Item -ItemType Directory -Force -Path $dist | Out-Null
$release = New-DeployPackage -IncludeConfig $false -Version "9.9.9" -OutputDir $dist -Release
Assert-ReleasePackage $release
$resultFile = Join-Path $Root "data\update-result.json"

function Invoke-E2EUpdate([string]$Zip, [string]$Label) {
    # What the panel does after verifying a package: unpack it, back up app and data with its own
    # code, record the update as running and start the package's updater (here in the foreground).
    $staging = Join-Path $Root "deploy\updates\staging-$Label"
    if (Test-Path -LiteralPath $staging) { Remove-Item -LiteralPath $staging -Recurse -Force }
    Expand-Archive -LiteralPath $Zip -DestinationPath $staging
    $code = "import sys; from pathlib import Path; from core import updates; " +
            "print(updates.backup(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])))"
    $backupFile = (& $python -c $code $app (Join-Path $Root "data") $Root | Select-Object -Last 1).Trim()
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $backupFile)) { throw "the panel's backup failed ($backupFile)" }
    [IO.File]::WriteAllText($resultFile, '{"status": "running", "to": "' + $Label + '", "updater": null}',
        (New-Object System.Text.UTF8Encoding($false)))
    $updater = Join-Path $staging "setup\update-panel.ps1"
    $command = "& '$updater' -Package '$staging' -Backup '$backupFile' -InstallRoot '$Root' -AppDir '$app' " +
               "-ServiceName '$ServiceName' -ResultFile '$resultFile' -From e2e -DelaySeconds 0 -AnswerSeconds 60 " +
               "-InstallerArgument @('-SkipServerCoreAppCompatInstall', '-SkipMediaFoundationInstall', '-SkipDirectXInstall')"
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -Command $command 2>&1 | ForEach-Object { Write-Host "    $_" }
    return [pscustomobject]@{ Backup = $backupFile; Result = (Get-Content -LiteralPath $resultFile -Raw | ConvertFrom-Json) }
}

$secretBefore = Get-SecretKey
$good = Invoke-E2EUpdate -Zip $release -Label "9.9.9"
Wait-Login
Assert-True ($good.Result.status -eq "succeeded") "the update recorded success (got $($good.Result.status): $($good.Result.reason))"
Assert-True ((Get-Content -LiteralPath (Join-Path $app "VERSION") -Raw).Trim() -eq "9.9.9") "the panel is now version 9.9.9"
Assert-True ((Get-SecretKey) -eq $secretBefore) "the update kept config.yaml"
Assert-True (Test-Path -LiteralPath $good.Backup) "the copy made before the update is in deploy\backups"
Assert-True (-not (Test-Path -LiteralPath (Join-Path $Root "deploy\updates\staging-9.9.9"))) "the unpacked package was removed"
Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$Port/login" -Method Post -Body $login -SessionVariable web3 | Out-Null
$system = (Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$Port/system" -WebSession $web3).Content
Assert-True ($system -like '*data-installed-version*9.9.9*') "the users were kept and the System page shows version 9.9.9"

# A package whose installer fails in phase 5, after stopping the panel and breaking its files.
$broken = Join-Path $Root "e2e-broken"
if (Test-Path -LiteralPath $broken) { Remove-Item -LiteralPath $broken -Recurse -Force }
Expand-Archive -LiteralPath $release -DestinationPath $broken
Set-Content -LiteralPath (Join-Path $broken "setup\setup-server.ps1") -Encoding ASCII -Value @(
    'param($InstallRoot, $AppDir, $ServiceName, [switch]$SkipServerCoreAppCompatInstall, [switch]$SkipMediaFoundationInstall, [switch]$SkipDirectXInstall)',
    'Stop-Service -Name $ServiceName -Force',
    'Set-Content -LiteralPath (Join-Path $AppDir "VERSION") -Value "broken"',
    'Set-Content -LiteralPath (Join-Path $AppDir "main.py") -Value "raise SystemExit(1)"',
    'Write-Output "Copy-Application: simulated failure in phase 5"',
    'exit 1')
$brokenZip = Join-Path $dist "game-central-hub-9.9.10.zip"
Compress-Archive -Path (Join-Path $broken "*") -DestinationPath $brokenZip -Force
$bad = Invoke-E2EUpdate -Zip $brokenZip -Label "9.9.10"
Wait-Login
Assert-True ($bad.Result.status -eq "failed") "the failed update recorded failure"
Assert-True ($bad.Result.reason -like "*simulated failure in phase 5*") "with the installer's reason ($($bad.Result.reason))"
Assert-True ((Get-Content -LiteralPath (Join-Path $app "VERSION") -Raw).Trim() -eq "9.9.9") "the previous version's files are back (9.9.9)"
Assert-True ((Get-Content -LiteralPath (Join-Path $app "main.py") -Raw) -notlike "*SystemExit(1)*") "main.py is the previous one"
Assert-True ((Get-Service -Name $ServiceName).Status -eq "Running") "the panel runs again"

# A package whose installer succeeds but whose panel never answers: it starts and serves nothing,
# so the service runs (change update-safety). The updater, which finds the port in config.yaml
# since it is not given one, must notice and put the previous version back.
$noStart = Join-Path $Root "e2e-nostart"
if (Test-Path -LiteralPath $noStart) { Remove-Item -LiteralPath $noStart -Recurse -Force }
Expand-Archive -LiteralPath $release -DestinationPath $noStart
Set-Content -LiteralPath (Join-Path $noStart "VERSION") -Value "9.9.11" -NoNewline -Encoding ASCII
$runPy = Join-Path $noStart "run.py"
Set-Content -LiteralPath $runPy -Encoding ASCII -Value (@("import time  # e2e: this version never answers", "while True: time.sleep(60)") + @(Get-Content -LiteralPath $runPy))
$noStartZip = Join-Path $dist "game-central-hub-9.9.11.zip"
Compress-Archive -Path (Join-Path $noStart "*") -DestinationPath $noStartZip -Force
$silent = Invoke-E2EUpdate -Zip $noStartZip -Label "9.9.11"
Wait-Login
Assert-True ($silent.Result.status -eq "failed") "an update whose panel does not answer is recorded as failed"
Assert-True ($silent.Result.reason -like "*did not answer*") "with the reason ($($silent.Result.reason))"
Assert-True ((Get-Content -LiteralPath (Join-Path $app "VERSION") -Raw).Trim() -eq "9.9.9") "the previous version's files are back (9.9.9)"
Assert-True ((Get-Content -LiteralPath (Join-Path $app "run.py") -Raw) -notlike "*never answers*") "run.py is the previous one"
Assert-True ((Get-Service -Name $ServiceName).Status -eq "Running") "the panel answers again"
Write-Check "installer end-to-end check passed"
