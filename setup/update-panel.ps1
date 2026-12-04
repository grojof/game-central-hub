# Game Central Hub - the updater the panel starts when the operator presses Update
# (change panel-updates D6).
#
# The panel has already downloaded the new version, checked it against GitHub's digest, unpacked it
# into -Package and copied app and data into -Backup (the layout deploy.ps1 uses). It starts this
# script from the new package, outside its own service, so stopping the service does not end it:
#   1. run the new version's setup-server.ps1 (it stops the panel, replaces it and starts it);
#   2. if that fails, put the previous app files back from -Backup and start the panel again;
#   3. record the outcome in -ResultFile, which the panel shows on its System page.
# Data, config.yaml, games and saves are never touched by the restore. Kept ASCII-only: Windows
# PowerShell 5.1 misreads UTF-8 without BOM.

param(
    [string]$Package = "",
    [string]$Backup = "",
    [string]$InstallRoot = "C:\gamehub",
    [string]$AppDir = "C:\gamehub\app",
    [string]$ServiceName = "gamehub_service",
    [string]$ResultFile = "",
    [string]$From = "",
    [int]$DelaySeconds = 3,
    # The port the panel answers on (0: read it from the app's config.yaml, as when a panel older than
    # this parameter starts the updater), and how long a new or restored panel gets to answer.
    [int]$Port = 0,
    [int]$AnswerSeconds = 120,
    # Extra arguments for setup-server.ps1. The panel passes none; the end-to-end test passes the
    # -Skip... switches it installed with.
    [string[]]$InstallerArgument = @()
)

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

function Write-UpdateLog([string]$Message) {
    # The launcher sends the console to the update log (<root>\logs\update-<stamp>.log). Write-Host,
    # not Write-Output: a log line must never become part of what a function returns.
    Write-Host ("{0} {1}" -f (Get-Date -Format "yyyy-MM-ddTHH:mm:ssK"), $Message)
}

function Get-UpdateTimestamp { return (Get-Date -Format "yyyy-MM-ddTHH:mm:ssK") }

function Set-UpdateResult([string]$Path, [hashtable]$Fields) {
    # Merge the fields into the result the panel wrote, and write it back atomically as UTF-8
    # without BOM (the panel reads it with Python).
    $current = @{}
    if (Test-Path -LiteralPath $Path) {
        $parsed = Get-Content -LiteralPath $Path -Raw | ConvertFrom-Json
        foreach ($property in $parsed.PSObject.Properties) { $current[$property.Name] = $property.Value }
    }
    foreach ($key in $Fields.Keys) { $current[$key] = $Fields[$key] }
    $json = New-Object PSObject -Property $current | ConvertTo-Json -Depth 5
    $part = "$Path.part"
    [IO.File]::WriteAllText($part, $json, (New-Object System.Text.UTF8Encoding($false)))
    Move-Item -LiteralPath $part -Destination $Path -Force
}

function Invoke-Installer([string]$Package, [string]$InstallRoot, [string]$AppDir, [string]$ServiceName,
                          [string[]]$InstallerArgument = @()) {
    # The new version's installer, with every line in the log; the code and its last line.
    $setup = Join-Path $Package "setup\setup-server.ps1"
    $lines = New-Object System.Collections.Generic.List[string]
    # The installer's stderr lines arrive as error records; with Stop they would end this function
    # instead of being logged (installer-e2e on PR 29). Its exit code says whether it worked.
    $ErrorActionPreference = "Continue"
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $setup -InstallRoot $InstallRoot -AppDir $AppDir `
        -ServiceName $ServiceName @InstallerArgument 2>&1 | ForEach-Object {
            Write-UpdateLog "    $_"
            $lines.Add("$_")
        }
    $code = [int]$LASTEXITCODE
    $last = @($lines | Where-Object { $_.Trim() } | Select-Object -Last 1)
    return [pscustomobject]@{ Code = $code; LastError = $(if ($last.Count) { $last[0].Trim() } else { $null }) }
}

function Restore-AppFromBackup([string]$Backup, [string]$InstallRoot) {
    # The app/ entries of the copy over the installation, as deploy.ps1's rollback does; data/ is
    # left as it is. An entry that would land outside the install root stops the restore.
    $rootFull = [IO.Path]::GetFullPath($InstallRoot).TrimEnd('\') + '\'
    $zip = [System.IO.Compression.ZipFile]::OpenRead($Backup)
    try {
        foreach ($entry in $zip.Entries) {
            if (-not $entry.Name -or $entry.FullName -notlike "app/*") { continue }
            $dest = [IO.Path]::GetFullPath((Join-Path $InstallRoot ($entry.FullName -replace '/', '\')))
            if (-not $dest.StartsWith($rootFull, [StringComparison]::OrdinalIgnoreCase)) {
                throw "The backup holds an entry outside the installation: $($entry.FullName)"
            }
            New-Item -ItemType Directory -Path (Split-Path $dest) -Force | Out-Null
            [System.IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $dest, $true)
        }
    } finally { $zip.Dispose() }
}

function Get-PanelPort([string]$AppDir) {
    # The panel's port from config.yaml ("port: N" under app:, the only port key it has); 0 if unknown.
    $config = Join-Path $AppDir "config.yaml"
    if (-not (Test-Path -LiteralPath $config)) { return 0 }
    foreach ($line in (Get-Content -LiteralPath $config -Encoding UTF8)) {
        if ($line -match '^\s+port:\s*(\d+)\s*$') { return [int]$Matches[1] }
    }
    return 0
}

function Wait-PanelAnswer([int]$Port, [int]$Seconds) {
    # True once the panel answers on its port (any HTTP status: it is up), every 3 s, for $Seconds.
    $tries = [Math]::Max(1, [int][Math]::Ceiling($Seconds / 3))
    for ($i = 0; $i -lt $tries; $i++) {
        try {
            Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$Port/login" -TimeoutSec 5 | Out-Null
            return $true
        } catch [System.Net.WebException] {
            if ($_.Exception.Status -eq [System.Net.WebExceptionStatus]::ProtocolError) { return $true }
        } catch {
            Write-Verbose "No answer yet: $($_.Exception.Message)"
        }
        Start-Sleep -Seconds 3
    }
    return $false
}

function Restore-DatabaseFromBackup([string]$Backup, [string]$InstallRoot) {
    # data\hub.db from the copy; the database the new version left is kept aside, not deleted.
    $data = Join-Path $InstallRoot "data"
    foreach ($suffix in "", "-wal", "-shm") {
        $current = Join-Path $data "hub.db$suffix"
        if (Test-Path -LiteralPath $current) {
            Move-Item -LiteralPath $current -Destination (Join-Path $data "hub.db.failed-update$suffix") -Force
        }
    }
    $zip = [System.IO.Compression.ZipFile]::OpenRead($Backup)
    try {
        $entry = $zip.Entries | Where-Object { $_.FullName -eq "data/hub.db" } | Select-Object -First 1
        if (-not $entry) { throw "The backup has no data/hub.db" }
        [System.IO.Compression.ZipFileExtensions]::ExtractToFile($entry, (Join-Path $data "hub.db"), $true)
    } finally { $zip.Dispose() }
}

function Invoke-PanelUpdate {
    param([string]$Package, [string]$Backup, [string]$InstallRoot, [string]$AppDir, [string]$ServiceName,
          [string]$ResultFile, [string]$From, [int]$DelaySeconds = 3, [string[]]$InstallerArgument = @(),
          [int]$Port = 0, [int]$AnswerSeconds = 120)
    if ($DelaySeconds -gt 0) { Start-Sleep -Seconds $DelaySeconds }   # the panel's answer leaves first
    Set-Location -LiteralPath $InstallRoot
    if ($Port -le 0) { $Port = Get-PanelPort -AppDir $AppDir }
    Write-UpdateLog "Updating the panel from $From with the package in $Package (port $Port)"
    $problems = @()
    $run = $null
    try {
        Write-UpdateLog "Running the new version's installer..."
        $run = Invoke-Installer -Package $Package -InstallRoot $InstallRoot -AppDir $AppDir -ServiceName $ServiceName `
            -InstallerArgument $InstallerArgument
    } catch {
        $problems += "the installer could not be run: $($_.Exception.Message)"
    }
    $answers = { param($what) if ($Port -le 0) { Write-UpdateLog "The panel's port is unknown: $what not checked."; return $true }
                 Write-UpdateLog "Waiting up to $AnswerSeconds s for $what to answer on port $Port..."
                 return (Wait-PanelAnswer -Port $Port -Seconds $AnswerSeconds) }
    $installed = $run -and $run.Code -eq 0
    if ($run -and -not $installed) { $problems += "the installer ended with code $($run.Code): $($run.LastError)" }
    if ($installed -and -not (& $answers "the new version")) {
        $problems += "the new version did not answer on port $Port within $AnswerSeconds s"
        $installed = $false
    }
    if ($installed) {
        Write-UpdateLog "The new version is installed and answers."
        Set-UpdateResult -Path $ResultFile -Fields @{ status = "succeeded"; finished_at = (Get-UpdateTimestamp); reason = $null }
    } else {
        Write-UpdateLog "The update failed ($($problems -join '; ')). Putting the previous version back..."
        $restores = @(
            @{ What = "the previous version"; Run = { Restore-AppFromBackup -Backup $Backup -InstallRoot $InstallRoot } },
            @{ What = "the previous version with its database"; Run = { Restore-DatabaseFromBackup -Backup $Backup -InstallRoot $InstallRoot } })
        $answered = $false
        foreach ($restore in $restores) {
            try {
                $service = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
                if ($service -and $service.Status -ne "Stopped") { Stop-Service -Name $ServiceName -Force }
            } catch { $problems += "the service could not be stopped: $($_.Exception.Message)" }
            try {
                & $restore.Run
                if ($restore.What -like "*database*") {
                    $problems += "the database was restored from the copy made before the update (the one the new version left is data\hub.db.failed-update)"
                }
                Write-UpdateLog "Restored $($restore.What) from $Backup."
            } catch {
                $problems += "$($restore.What) could not be restored: $($_.Exception.Message)"
            } finally {
                # Never leave the panel down.
                try {
                    Start-Service -Name $ServiceName
                    Write-UpdateLog "The panel was started again."
                } catch { $problems += "the panel could not be started again: $($_.Exception.Message)" }
            }
            if (& $answers $restore.What) { $answered = $true; break }
        }
        if (-not $answered) { $problems += "the panel still does not answer: use deploy.bat option 9" }
        Set-UpdateResult -Path $ResultFile -Fields @{ status = "failed"; finished_at = (Get-UpdateTimestamp); reason = ($problems -join "; ") }
    }
    try {
        Remove-Item -LiteralPath $Package -Recurse -Force
        $zipFile = (Join-Path (Split-Path $Package) ("game-central-hub-" + ((Split-Path $Package -Leaf) -replace '^staging-', '') + ".zip"))
        if (Test-Path -LiteralPath $zipFile) { Remove-Item -LiteralPath $zipFile -Force }
    } catch { Write-UpdateLog "The package could not be removed: $($_.Exception.Message)" }
    Write-UpdateLog "Done."
}

# Dot-sourced (e.g. by Pester tests): define the functions above, run nothing.
if ($MyInvocation.InvocationName -eq '.') { return }

Invoke-PanelUpdate -Package $Package -Backup $Backup -InstallRoot $InstallRoot -AppDir $AppDir -ServiceName $ServiceName `
    -ResultFile $ResultFile -From $From -DelaySeconds $DelaySeconds -InstallerArgument $InstallerArgument `
    -Port $Port -AnswerSeconds $AnswerSeconds
