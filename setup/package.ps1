# Game Central Hub - the package rules: what goes from a project folder to a server.
#
# Dot-sourced by deploy.ps1 (the deploy package) and build-release.ps1 (the published release), so
# both leave out exactly what the installer leaves out (setup\runtime-exclude.txt). The functions
# read $ProjectRoot from the caller's scope. Kept ASCII-only: Windows PowerShell 5.1 misreads UTF-8
# without BOM.

Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

function Read-RuntimeExclusion([string]$Path) {
    # Same list and format the installer reads (setup\runtime-exclude.txt, design D8).
    if (-not (Test-Path -LiteralPath $Path)) {
        throw "$Path is missing (the list of what is not sent to the server). Download the whole project."
    }
    return @(Get-Content -LiteralPath $Path | ForEach-Object { $_.Trim() } | Where-Object { $_ -and -not $_.StartsWith("#") })
}

function New-DeployPackage([bool]$IncludeConfig, [string]$Version, [string]$OutputDir = $env:TEMP, [object[]]$Prerequisites = @(),
                           [switch]$Release) {
    # The installer needs setup\, so unlike the installation the package keeps it; everything the
    # shared list names stays out of both. Prerequisites go in only when given (design D10), and the
    # old setup\redist folder never does. -Release builds a published version (change panel-updates
    # D2): game-central-hub-<Version>.zip with VERSION, never config.yaml; otherwise the deploy
    # package with the DEPLOYED_VERSION.txt stamp.
    $exclusions = Read-RuntimeExclusion (Join-Path $ProjectRoot "setup\runtime-exclude.txt")
    $isExcluded = { param($name) foreach ($pattern in $exclusions) { if ($name -like $pattern) { return $true } }; return $false }
    if ($Release) { $IncludeConfig = $false }
    $versionEntry = if ($Release) { "VERSION" } else { "DEPLOYED_VERSION.txt" }
    $zipName = if ($Release) { "game-central-hub-$Version.zip" } else { "gamehub_deploy_$PID.zip" }
    $zipPath = Join-Path $OutputDir $zipName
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
                # A version file left in the project folder never goes in: the package writes its own.
                if ($rel -ieq "VERSION" -or $rel -ieq "DEPLOYED_VERSION.txt") { continue }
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
        $entry = $zip.CreateEntry($versionEntry)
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
