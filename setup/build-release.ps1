# Game Central Hub - build the package of a published version (change panel-updates D2).
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File setup\build-release.ps1 -Version 1.2.0 [-OutputDir dist]
#
# Writes <OutputDir>\game-central-hub-<Version>.zip (the deploy package rules, with VERSION) and
# <OutputDir>\notes.md (the CHANGELOG section of that version). Fails, writing nothing, when the
# version is not X.Y.Z, the CHANGELOG has no text for it, or a third-party binary would go in.
# .github\workflows\release.yml runs it for a tag vX.Y.Z. Kept ASCII-only: Windows PowerShell 5.1
# misreads UTF-8 without BOM.

param(
    [string]$Version = "",
    [string]$OutputDir = ""
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
. (Join-Path $PSScriptRoot "prerequisites.ps1")
. (Join-Path $PSScriptRoot "package.ps1")

# No third-party binaries in a published package (AGENTS.md; the repository itself has none).
$script:ForbiddenInRelease = @("*.exe", "*.dll", "*.msi", "*.cab", "*.whl", "*.zip")

function Assert-ReleaseVersion([string]$Version) {
    if ($Version -notmatch '^\d+\.\d+\.\d+$') {
        throw "The version must be X.Y.Z (for example 1.2.0), not '$Version'."
    }
}

function Get-ChangelogSection([string]$Path, [string]$Version) {
    # The lines under "## [X.Y.Z]" up to the next "## [" heading or the link references. The
    # CHANGELOG is UTF-8 without BOM, which Windows PowerShell 5.1 reads as ANSI unless told.
    $lines = @(Get-Content -LiteralPath $Path -Encoding UTF8)
    $start = -1
    for ($i = 0; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -match ('^## \[' + [regex]::Escape($Version) + '\]')) { $start = $i + 1; break }
    }
    if ($start -lt 0) { throw "CHANGELOG.md has no section for $Version (a line starting with '## [$Version]')." }
    $section = New-Object System.Collections.Generic.List[string]
    for ($i = $start; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -match '^## \[' -or $lines[$i] -match '^\[[^\]]+\]:\s*\S') { break }
        $section.Add($lines[$i])
    }
    $text = ($section -join "`n").Trim()
    if (-not $text) { throw "The CHANGELOG section for $Version is empty." }
    return $text
}

function Assert-ReleasePackage([string]$ZipPath) {
    $zip = [System.IO.Compression.ZipFile]::OpenRead($ZipPath)
    try {
        $bad = @($zip.Entries | Where-Object {
            $name = $_.Name
            $name -and @($script:ForbiddenInRelease | Where-Object { $name -like $_ }).Count
        } | ForEach-Object { $_.FullName })
    } finally { $zip.Dispose() }
    if ($bad.Count) {
        throw ("A published package carries no third-party binaries, but these would go in: " + ($bad -join ", "))
    }
}

function Invoke-ReleaseBuild([string]$Version, [string]$OutputDir) {
    Assert-ReleaseVersion $Version
    $notes = Get-ChangelogSection -Path (Join-Path $ProjectRoot "CHANGELOG.md") -Version $Version
    if (-not $OutputDir) { $OutputDir = Join-Path $ProjectRoot "dist" }
    New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null
    $zipPath = New-DeployPackage -IncludeConfig $false -Version $Version -OutputDir $OutputDir -Release
    try {
        Assert-ReleasePackage $zipPath
    } catch {
        Remove-Item -LiteralPath $zipPath -Force -ErrorAction SilentlyContinue
        throw
    }
    $notesPath = Join-Path $OutputDir "notes.md"
    [IO.File]::WriteAllText($notesPath, $notes + "`n", (New-Object System.Text.UTF8Encoding($false)))
    return [pscustomobject]@{ Zip = $zipPath; Notes = $notesPath }
}

# Dot-sourced (e.g. by Pester tests): define the functions above, run nothing.
if ($MyInvocation.InvocationName -eq '.') { return }

try {
    $build = Invoke-ReleaseBuild -Version $Version -OutputDir $OutputDir
    Write-OK "Release package: $($build.Zip)"
    Write-OK "Release notes:   $($build.Notes)"
} catch {
    Write-Host "[X] $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
