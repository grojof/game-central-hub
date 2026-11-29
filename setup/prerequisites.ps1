# Game Central Hub - prerequisites: the manifest, verified downloads, the cache and the wheelhouse.
# Dot-sourced by setup-server.ps1 (on the server) and deploy.ps1 (on the PC), so both obtain and
# verify third-party files the same way (spec prerequisites-cache; design D2, D3).
#
# Every third-party file is listed in prerequisites.json with its version, official address and
# SHA256, and is hashed again every time it is used: after a download, from the cache and from a
# package. Kept ASCII-only: Windows PowerShell 5.1 misreads UTF-8 without BOM.

[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSAvoidUsingWriteHost', '',
    Justification = 'Console tool: the messages are for the operator watching the installation')]
param()

function Write-Step([string]$Message) { Write-Host "`n[*] $Message" -ForegroundColor Cyan }
function Write-OK([string]$Message) { Write-Host "[OK] $Message" -ForegroundColor Green }
function Write-Warn([string]$Message) { Write-Host "[!] $Message" -ForegroundColor Yellow }

function Read-PrerequisiteManifest([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) {
        throw ("The prerequisites manifest $Path is missing, so the installation package is incomplete. " +
            "Download the project again.")
    }
    return (Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json)
}

function Get-ManifestEntry($Manifest, [string]$Id) {
    # Only files the manifest lists can be obtained (spec "Unlisted file").
    $entry = @($Manifest.downloads | Where-Object { $_.id -eq $Id })
    if ($entry.Count -ne 1) {
        throw "'$Id' is not in the prerequisites manifest, so it is not downloaded. The installation package may be damaged."
    }
    return $entry[0]
}

function Get-Sha256([string]$Path) {
    # .NET directly, not Get-FileHash: Windows PowerShell 5.1 started from PowerShell 7 inherits a
    # PSModulePath that hides Get-FileHash, and the installer must still verify every file.
    $sha = [System.Security.Cryptography.SHA256]::Create()
    $stream = [System.IO.File]::OpenRead($Path)
    try {
        return (($sha.ComputeHash($stream) | ForEach-Object { $_.ToString("x2") }) -join "")
    } finally {
        $stream.Dispose()
        $sha.Dispose()
    }
}

function Test-PinnedFile([string]$Path, $Entry) {
    return ((Test-Path -LiteralPath $Path -PathType Leaf) -and ((Get-Sha256 $Path) -eq $Entry.sha256.ToLowerInvariant()))
}

function Get-PrerequisiteRelativePath($Entry) {
    return (Join-Path (Join-Path $Entry.id $Entry.version) $Entry.file)
}

function Invoke-Download([string]$Url, [string]$Destination) {
    # PowerShell 5.1 may default to TLS 1.0, which python.org and GitHub refuse; the progress bar
    # makes Invoke-WebRequest many times slower.
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    $ProgressPreference = 'SilentlyContinue'
    Invoke-WebRequest -Uri $Url -OutFile $Destination -UseBasicParsing
}

function Get-Prerequisite {
    # Returns the path of a verified copy of $Entry in the cache: the cached copy, else the package's
    # copy, else a download (never offline). Throws a message that names the file and what to do.
    param($Entry, [string]$CacheRoot, [string]$PackageRoot = "", [switch]$Offline)

    $relative = Get-PrerequisiteRelativePath $Entry
    $target = Join-Path $CacheRoot $relative
    $label = "$($Entry.name) $($Entry.version) ($($Entry.file))"

    if (Test-Path -LiteralPath $target) {
        if (Test-PinnedFile $target $Entry) { return $target }
        Write-Warn "The cached copy of $label does not match its pinned SHA256; it was removed."
        Remove-Item -LiteralPath $target -Force
    }
    $partial = "$target.part"
    if (Test-Path -LiteralPath $partial) { Remove-Item -LiteralPath $partial -Force }
    New-Item -ItemType Directory -Force -Path (Split-Path $target) | Out-Null

    if ($PackageRoot) {
        $brought = Join-Path $PackageRoot $relative
        if (Test-Path -LiteralPath $brought) {
            if (Test-PinnedFile $brought $Entry) {
                Copy-Item -LiteralPath $brought -Destination $partial -Force
                if (Test-PinnedFile $partial $Entry) {
                    Move-Item -LiteralPath $partial -Destination $target -Force
                    Write-OK "$label taken from the package and verified"
                    return $target
                }
                Remove-Item -LiteralPath $partial -Force
            }
            Write-Warn "The package's copy of $label does not match its pinned SHA256; it is not used."
        }
    }

    if ($Offline) {
        throw "$label is in neither the cache nor the package."
    }

    Write-Host "    Downloading $label from $($Entry.url)"
    try {
        Invoke-Download -Url $Entry.url -Destination $partial
    } catch {
        if (Test-Path -LiteralPath $partial) { Remove-Item -LiteralPath $partial -Force }
        throw "Could not download $label from $($Entry.url): $($_.Exception.Message)"
    }
    if (-not (Test-PinnedFile $partial $Entry)) {
        Remove-Item -LiteralPath $partial -Force
        throw ("The downloaded $label does not match its pinned SHA256 (a corrupted or tampered download); it " +
            "was deleted and not run. Try again; if it happens again, stop and report it at the project's repository.")
    }
    Move-Item -LiteralPath $partial -Destination $target -Force
    Write-OK "$label downloaded and verified"
    return $target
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

# ------------------------------------------------------------------------- embeddable Python --

function Expand-PythonRuntime([string]$Zip, [string]$Destination, [string]$AppDir = "") {
    # Extracts the embeddable Python and writes its module search path (design D4): the standard
    # library, the runtime folder, its packages and, for the panel's runtime, the application
    # folder. No "import site": no user site-packages and no .pth processing.
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    New-Item -ItemType Directory -Force -Path $Destination | Out-Null
    [System.IO.Compression.ZipFile]::ExtractToDirectory($Zip, $Destination)
    $pth = @(Get-ChildItem -LiteralPath $Destination -Filter "python3*._pth" -File)
    if ($pth.Count -ne 1) {
        throw "The embeddable Python in $Zip has no python3XX._pth file; the download is not the expected package."
    }
    $stdlib = $pth[0].BaseName + ".zip"
    $lines = @($stdlib, ".", "Lib\site-packages")
    if ($AppDir) { $lines += $AppDir }
    [System.IO.File]::WriteAllText($pth[0].FullName, (($lines -join "`r`n") + "`r`n"), [System.Text.Encoding]::ASCII)
}

function New-ToolPython([string]$Zip, [string]$Folder) {
    # A throwaway embeddable Python that runs pip from its wheel (pip download), on the server and
    # on the PC alike: neither needs a Python installed. Returns its python.exe.
    Remove-ToolPython -Folder $Folder
    Expand-PythonRuntime -Zip $Zip -Destination $Folder
    return (Join-Path $Folder "python.exe")
}

function Remove-ToolPython([string]$Folder) {
    if (Test-Path -LiteralPath $Folder) { Remove-Item -LiteralPath $Folder -Recurse -Force }
}

# ------------------------------------------------------------------ Python packages (wheelhouse) --

function Get-LockedPackage([string]$Requirements) {
    # The name==version pins of a hashed lock (requirements.txt), in file order.
    $packages = @()
    foreach ($line in Get-Content -LiteralPath $Requirements) {
        if ($line -match '^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s;\\]+)') {
            $packages += [pscustomobject]@{ Name = $Matches[1]; Version = $Matches[2] }
        }
    }
    return $packages
}

function Get-WheelKey([string]$Name) {
    # Wheel file names normalize the project name (PEP 427/503): case and runs of - _ . do not matter.
    return (($Name -replace '[-_.]+', '_').ToLowerInvariant())
}

function Get-WheelFileKey([string]$FileName) {
    # "PyYAML-6.0.3-cp314-cp314-win_amd64.whl" -> "pyyaml==6.0.3"; $null when it is not a wheel name.
    $parts = ([IO.Path]::GetFileNameWithoutExtension($FileName)) -split '-'
    if ($parts.Count -lt 2) { return $null }
    return "$(Get-WheelKey $parts[0])==$($parts[1])"
}

function Get-MissingWheel([string]$Requirements, [string[]]$Folders) {
    # The locked packages (name==version) that have no wheel in any of the folders.
    $present = @{}
    foreach ($folder in $Folders) {
        if (-not $folder -or -not (Test-Path -LiteralPath $folder)) { continue }
        foreach ($wheel in Get-ChildItem -LiteralPath $folder -Filter '*.whl' -File) {
            $key = Get-WheelFileKey $wheel.Name
            if ($key) { $present[$key] = $true }
        }
    }
    $missing = @()
    foreach ($package in Get-LockedPackage $Requirements) {
        if (-not $present.ContainsKey("$(Get-WheelKey $package.Name)==$($package.Version)")) {
            $missing += "$($package.Name)==$($package.Version)"
        }
    }
    return $missing
}

function Get-PipFailureMessage([string[]]$Lines, [int]$ExitCode) {
    # Turns pip's output into a message that names the package and what to do (spec scenarios
    # "Hash mismatch", "Dependency file without hashes" and "Package that would need compiling").
    $mismatched = @(); $unhashed = @(); $missing = @(); $block = ""
    foreach ($line in $Lines) {
        if ($line -match 'DO NOT MATCH THE HASHES') { $block = "mismatch"; continue }
        if ($line -match 'Hashes are required in --require-hashes mode') { $block = "unhashed"; continue }
        if ($block -eq "mismatch" -and $line -match '^\s+(\S+==\S+) from ') { $mismatched += $Matches[1]; continue }
        if ($block -eq "unhashed" -and $line -match '^\s+(\S+==\S+) --hash=') { $unhashed += $Matches[1]; continue }
        if ($line -match 'No matching distribution found for (\S+)') { $missing += $Matches[1] }
    }
    if ($unhashed) {
        return ("Dependencies not installed: requirements.txt has no hash for $($unhashed -join ', '), so it cannot be " +
            "verified. Nothing was installed. Use the project's requirements.txt, without editing it by hand.")
    }
    if ($mismatched) {
        return ("Dependencies not installed: $($mismatched -join ', ') does not match its hash in requirements.txt " +
            "(a corrupted or tampered download). Nothing of that package was installed. Try again; if it happens " +
            "again, stop and report it at the project's repository.")
    }
    if ($missing) {
        return ("Dependencies not installed: there is no prebuilt Windows package of $($missing -join ', ') and the " +
            "installer does not compile packages. Check the server's internet access and that requirements.txt is " +
            "the project's.")
    }
    return "Dependencies not installed: pip ended with code $ExitCode. See the output above."
}

function Get-Wheelhouse {
    # Fills $WheelDir with a verified wheel of every locked package (design D3): from the folder
    # itself and the package's wheels without any network request when all are there; otherwise
    # from the package index, never offline. pip checks every wheel against the lock's hashes.
    param(
        [string]$Python, [string]$PipWheel, [string]$Requirements, [string]$WheelDir,
        [string]$PackageWheelDir = "", [switch]$Offline, [switch]$ForServer
    )
    $folders = @($WheelDir)
    if ($PackageWheelDir -and (Test-Path -LiteralPath $PackageWheelDir)) { $folders += $PackageWheelDir }
    $missing = @(Get-MissingWheel -Requirements $Requirements -Folders $folders)
    if ($missing -and $Offline) {
        throw "Python packages in neither the cache nor the package: $($missing -join ', ')."
    }
    New-Item -ItemType Directory -Force -Path $WheelDir | Out-Null
    $arguments = @((Join-Path $PipWheel "pip"), "download", "--require-hashes", "--only-binary=:all:",
        "--disable-pip-version-check", "--no-input", "--dest", $WheelDir)
    foreach ($folder in $folders) { $arguments += @("--find-links", $folder) }
    if (-not $missing) { $arguments += "--no-index" }
    if ($ForServer) {
        # The PC may not be the server's platform (an ARM64 PC runs the amd64 Python emulated).
        $arguments += @("--platform", "win_amd64", "--python-version", "3.14", "--implementation", "cp", "--abi", "cp314")
    }
    $arguments += @("-r", $Requirements)
    $run = Invoke-Python -Exe $Python -Arguments $arguments
    if ($run.ExitCode -ne 0) {
        throw (Get-PipFailureMessage -Lines $run.Lines -ExitCode $run.ExitCode)
    }
}

function Remove-StaleCache($Manifest, [string]$CacheRoot, [string]$Requirements) {
    # After a successful installation only: drop versions the manifest no longer pins, wheels the
    # lock no longer names and leftover partial downloads (spec "New pinned version").
    if (-not (Test-Path -LiteralPath $CacheRoot)) { return }
    $pinned = @{}
    foreach ($entry in $Manifest.downloads) { $pinned[$entry.id] = $entry.version }
    foreach ($dir in Get-ChildItem -LiteralPath $CacheRoot -Directory) {
        if ($dir.Name -eq "wheels") { continue }
        if (-not $pinned.ContainsKey($dir.Name)) {
            Remove-Item -LiteralPath $dir.FullName -Recurse -Force
            continue
        }
        foreach ($version in Get-ChildItem -LiteralPath $dir.FullName -Directory) {
            if ($version.Name -ne $pinned[$dir.Name]) { Remove-Item -LiteralPath $version.FullName -Recurse -Force }
        }
    }
    Get-ChildItem -LiteralPath $CacheRoot -Recurse -File -Filter "*.part" | Remove-Item -Force
    $wheels = Join-Path $CacheRoot "wheels"
    if (Test-Path -LiteralPath $wheels) {
        $locked = @{}
        foreach ($package in Get-LockedPackage $Requirements) { $locked["$(Get-WheelKey $package.Name)==$($package.Version)"] = $true }
        foreach ($wheel in Get-ChildItem -LiteralPath $wheels -Filter "*.whl" -File) {
            $key = Get-WheelFileKey $wheel.Name
            if (-not $key -or -not $locked.ContainsKey($key)) { Remove-Item -LiteralPath $wheel.FullName -Force }
        }
    }
}
