# Pester 5 tests for setup\prerequisites.ps1, the module setup-server.ps1 and deploy.ps1 share
# (spec prerequisites-cache; design D2, D3). Downloads go through Invoke-Download, which every test
# mocks; files live under $TestDrive.

[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSUseCompatibleCommands', '',
    Justification = 'Pester 5 syntax; the 5.1 profile only knows the inbox Pester 3.4')]
[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSUseDeclaredVarsMoreThanAssignments', '',
    Justification = 'Variables are set in BeforeEach and read by the tests through Pester scoping')]
param()

BeforeAll {
    $script:RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
    . (Join-Path $PSScriptRoot 'TestHelpers.ps1')
    Register-SideEffectBarrier
    . (Join-Path $script:RepoRoot 'setup\prerequisites.ps1')

    function Get-TextSha256([string]$Text) {
        $sha = [System.Security.Cryptography.SHA256]::Create()
        try {
            $bytes = [System.Text.Encoding]::ASCII.GetBytes($Text)
            return (($sha.ComputeHash($bytes) | ForEach-Object { $_.ToString('x2') }) -join '')
        } finally { $sha.Dispose() }
    }

    function New-Entry([string]$Content = 'the real file', [string]$Id = 'winsw') {
        [pscustomobject]@{
            id = $Id; name = 'WinSW (Windows service wrapper)'; version = '2.12.0'
            url = "https://github.com/winsw/winsw/releases/download/v2.12.0/WinSW-x64.exe"
            file = 'WinSW-x64.exe'; sha256 = (Get-TextSha256 $Content)
        }
    }

    function Set-AsciiFile([string]$Path, [string]$Text) {
        New-Item -ItemType Directory -Force -Path (Split-Path $Path) | Out-Null
        [System.IO.File]::WriteAllBytes($Path, [System.Text.Encoding]::ASCII.GetBytes($Text))
    }
}

Describe 'Read-PrerequisiteManifest and Get-ManifestEntry' {
    BeforeEach { Mock Write-Host { } }

    It 'reads the repository manifest' {
        $manifest = Read-PrerequisiteManifest -Path (Join-Path $script:RepoRoot 'prerequisites.json')
        (Get-ManifestEntry -Manifest $manifest -Id 'python').version | Should -BeExactly '3.14.10'
    }

    It 'explains that the package is incomplete when the manifest is missing' {
        { Read-PrerequisiteManifest -Path (Join-Path $TestDrive 'missing.json') } | Should -Throw '*missing.json*incomplete*'
    }

    It 'refuses an id the manifest does not list (Unlisted file)' {
        $manifest = Read-PrerequisiteManifest -Path (Join-Path $script:RepoRoot 'prerequisites.json')
        { Get-ManifestEntry -Manifest $manifest -Id 'dsound-copy' } | Should -Throw "*dsound-copy*not in the prerequisites manifest*"
    }
}

Describe 'Get-Prerequisite' {
    BeforeEach {
        Mock Write-Host { }
        $root = Join-Path $TestDrive ([guid]::NewGuid().ToString('n'))
        $cache = Join-Path $root 'cache'
        $package = Join-Path $root 'package\prerequisites'
        $entry = New-Entry
        $cached = Join-Path $cache 'winsw\2.12.0\WinSW-x64.exe'
        Mock Invoke-Download { Set-AsciiFile -Path $Destination -Text 'the real file' }
    }

    It 'uses a verified cached copy without downloading (Second installation)' {
        Set-AsciiFile -Path $cached -Text 'the real file'
        Get-Prerequisite -Entry $entry -CacheRoot $cache | Should -BeExactly $cached
        Should -Invoke Invoke-Download -Times 0 -Exactly
    }

    It 'downloads into the cache when there is no copy, verifying it' {
        Get-Prerequisite -Entry $entry -CacheRoot $cache | Should -BeExactly $cached
        Should -Invoke Invoke-Download -Times 1 -Exactly -ParameterFilter {
            $Url -eq $entry.url -and $Destination -eq "$cached.part" }
        Get-Content -LiteralPath $cached -Raw | Should -BeExactly 'the real file'
        "$cached.part" | Should -Not -Exist
    }

    It 'replaces a cached copy that no longer matches (Cached file was altered)' {
        Set-AsciiFile -Path $cached -Text 'tampered'
        Get-Prerequisite -Entry $entry -CacheRoot $cache | Should -BeExactly $cached
        Should -Invoke Invoke-Download -Times 1 -Exactly
        Get-Content -LiteralPath $cached -Raw | Should -BeExactly 'the real file'
    }

    It 'deletes a download that does not match and names it (Downloaded file does not match)' {
        Mock Invoke-Download { Set-AsciiFile -Path $Destination -Text 'something else' }
        { Get-Prerequisite -Entry $entry -CacheRoot $cache } | Should -Throw '*WinSW-x64.exe*does not match*report it*'
        $cached | Should -Not -Exist
        "$cached.part" | Should -Not -Exist
    }

    It 'never uses a partial download left by an interrupted run (Interrupted download)' {
        Set-AsciiFile -Path "$cached.part" -Text 'the real'
        Get-Prerequisite -Entry $entry -CacheRoot $cache | Should -BeExactly $cached
        Should -Invoke Invoke-Download -Times 1 -Exactly
        Get-Content -LiteralPath $cached -Raw | Should -BeExactly 'the real file'
    }

    It 'verifies a file brought in the package and copies it into the cache (Package with prerequisites)' {
        Set-AsciiFile -Path (Join-Path $package 'winsw\2.12.0\WinSW-x64.exe') -Text 'the real file'
        Get-Prerequisite -Entry $entry -CacheRoot $cache -PackageRoot $package -Offline | Should -BeExactly $cached
        Should -Invoke Invoke-Download -Times 0 -Exactly
        Get-Content -LiteralPath $cached -Raw | Should -BeExactly 'the real file'
    }

    It 'ignores a wrong file in the package and downloads instead (Package with a wrong file)' {
        Set-AsciiFile -Path (Join-Path $package 'winsw\2.12.0\WinSW-x64.exe') -Text 'not winsw'
        Get-Prerequisite -Entry $entry -CacheRoot $cache -PackageRoot $package | Should -BeExactly $cached
        Should -Invoke Invoke-Download -Times 1 -Exactly
        Get-Content -LiteralPath $cached -Raw | Should -BeExactly 'the real file'
    }

    It 'reports a missing file offline instead of downloading it (Offline with files missing)' {
        Set-AsciiFile -Path (Join-Path $package 'winsw\2.12.0\WinSW-x64.exe') -Text 'not winsw'
        { Get-Prerequisite -Entry $entry -CacheRoot $cache -PackageRoot $package -Offline } |
            Should -Throw '*WinSW*2.12.0*WinSW-x64.exe*'
        Should -Invoke Invoke-Download -Times 0 -Exactly
    }

    It 'names the file and the address when the download fails' {
        Mock Invoke-Download { throw 'The remote name could not be resolved' }
        { Get-Prerequisite -Entry $entry -CacheRoot $cache } | Should -Throw '*WinSW-x64.exe*github.com*could not be resolved*'
        "$cached.part" | Should -Not -Exist
    }
}

Describe 'Invoke-Download' {
    It 'asks for TLS 1.2 and downloads with Invoke-WebRequest without the progress bar' {
        $script:progress = $null
        Mock Invoke-WebRequest { $script:progress = $ProgressPreference }
        $saved = [Net.ServicePointManager]::SecurityProtocol
        try {
            [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls
            Invoke-Download -Url 'https://www.python.org/x.zip' -Destination (Join-Path $TestDrive 'x.zip')
            ([Net.ServicePointManager]::SecurityProtocol -band [Net.SecurityProtocolType]::Tls12) | Should -Be ([Net.SecurityProtocolType]::Tls12)
        } finally { [Net.ServicePointManager]::SecurityProtocol = $saved }
        Should -Invoke Invoke-WebRequest -Times 1 -Exactly -ParameterFilter {
            $Uri -eq 'https://www.python.org/x.zip' -and $UseBasicParsing }
        $script:progress | Should -BeExactly 'SilentlyContinue'
    }
}

Describe 'Get-MissingWheel' {
    BeforeEach {
        $root = Join-Path $TestDrive ([guid]::NewGuid().ToString('n'))
        $wheels = Join-Path $root 'wheels'
        $req = Join-Path $root 'requirements.txt'
        Set-AsciiFile -Path $req -Text ("# locked`n" +
            "pyyaml==6.0.3 \`n    --hash=sha256:aaaa`n" +
            "typing-extensions==4.16.0 \`n    --hash=sha256:bbbb`n" +
            "python-multipart==0.0.34 \`n    --hash=sha256:cccc`n")
    }

    It 'names every locked package that has no wheel in the folders, matching normalized names' {
        Set-AsciiFile -Path (Join-Path $wheels 'PyYAML-6.0.3-cp314-cp314-win_amd64.whl') -Text 'w'
        Set-AsciiFile -Path (Join-Path $wheels 'typing_extensions-4.15.0-py3-none-any.whl') -Text 'old version'
        Get-MissingWheel -Requirements $req -Folders @($wheels) | Should -Be @('typing-extensions==4.16.0', 'python-multipart==0.0.34')
    }

    It 'finds wheels in any of the folders and ignores folders that do not exist' {
        $package = Join-Path $root 'package\wheels'
        Set-AsciiFile -Path (Join-Path $wheels 'pyyaml-6.0.3-cp314-cp314-win_amd64.whl') -Text 'w'
        Set-AsciiFile -Path (Join-Path $package 'typing_extensions-4.16.0-py3-none-any.whl') -Text 'w'
        Set-AsciiFile -Path (Join-Path $package 'python_multipart-0.0.34-py3-none-any.whl') -Text 'w'
        @(Get-MissingWheel -Requirements $req -Folders @($wheels, $package, (Join-Path $root 'nowhere'))).Count | Should -Be 0
    }
}

Describe 'Get-Wheelhouse' {
    BeforeEach {
        Mock Write-Host { }
        $root = Join-Path $TestDrive ([guid]::NewGuid().ToString('n'))
        $wheels = Join-Path $root 'cache\wheels'
        $package = Join-Path $root 'package\prerequisites\wheels'
        $req = Join-Path $root 'requirements.txt'
        Set-AsciiFile -Path $req -Text "idna==3.20 \`n    --hash=sha256:aaaa`n"
        $common = @{ Python = 'C:\rt\python.exe'; PipWheel = 'C:\cache\pip\26.2.2\pip-26.2.2-py3-none-any.whl'
                     Requirements = $req; WheelDir = $wheels }
        Mock Invoke-Python { [pscustomobject]@{ ExitCode = 0; Lines = @('Successfully downloaded idna') } }
    }

    It 'fills the cache from local wheels only when every locked package is there (Second installation)' {
        Set-AsciiFile -Path (Join-Path $package 'idna-3.20-py3-none-any.whl') -Text 'w'
        Get-Wheelhouse @common -PackageWheelDir $package
        Should -Invoke Invoke-Python -Times 1 -Exactly -ParameterFilter {
            $Exe -eq 'C:\rt\python.exe' -and
            $Arguments[0] -eq 'C:\cache\pip\26.2.2\pip-26.2.2-py3-none-any.whl\pip' -and $Arguments[1] -eq 'download' -and
            $Arguments -contains '--no-index' -and $Arguments -contains '--require-hashes' -and
            $Arguments -contains '--only-binary=:all:' -and
            ($Arguments -join ' ') -like "*--dest $wheels*" -and ($Arguments -join ' ') -like "*--find-links $package*" -and
            ($Arguments -join ' ') -like "*-r $req"
        }
    }

    It 'uses the package index only for what is missing when online' {
        Get-Wheelhouse @common
        Should -Invoke Invoke-Python -Times 1 -Exactly -ParameterFilter { $Arguments -notcontains '--no-index' }
    }

    It 'lists the missing packages offline without running pip (Offline with files missing)' {
        { Get-Wheelhouse @common -Offline } | Should -Throw '*idna==3.20*'
        Should -Invoke Invoke-Python -Times 0 -Exactly
    }

    It 'asks for the server platform when filling the cache on a PC' {
        Get-Wheelhouse @common -ForServer
        Should -Invoke Invoke-Python -Times 1 -Exactly -ParameterFilter {
            ($Arguments -join ' ') -like '*--platform win_amd64 --python-version 3.14 --implementation cp --abi cp314*' }
    }

    It 'names the package when pip refuses a wheel (Hash mismatch)' {
        $lines = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'fixtures\pip-hash-mismatch.txt')
        Mock Invoke-Python { [pscustomobject]@{ ExitCode = 1; Lines = $lines } }
        { Get-Wheelhouse @common } | Should -Throw '*idna==3.20*hash*'
    }
}

Describe 'Remove-StaleCache' {
    BeforeEach {
        Mock Write-Host { }
        $root = Join-Path $TestDrive ([guid]::NewGuid().ToString('n'))
        $cache = Join-Path $root 'cache'
        $req = Join-Path $root 'requirements.txt'
        Set-AsciiFile -Path $req -Text "idna==3.20 \`n    --hash=sha256:aaaa`n"
        $manifest = [pscustomobject]@{ downloads = @(
            [pscustomobject]@{ id = 'winsw'; version = '2.12.0'; file = 'WinSW-x64.exe' },
            [pscustomobject]@{ id = 'python'; version = '3.14.10'; file = 'python-3.14.10-embed-amd64.zip' }) }
        foreach ($rel in 'winsw\2.12.0\WinSW-x64.exe', 'winsw\2.11.0\WinSW-x64.exe', 'python\3.14.10\python-3.14.10-embed-amd64.zip',
                         'dsound\1.0\dsound.dll', 'wheels\idna-3.20-py3-none-any.whl', 'wheels\idna-3.10-py3-none-any.whl',
                         'wheels\six-1.17.0-py2.py3-none-any.whl', 'winsw\2.12.0\WinSW-x64.exe.part') {
            Set-AsciiFile -Path (Join-Path $cache $rel) -Text 'x'
        }
    }

    It 'removes versions and files the manifest and the lock no longer name (New pinned version)' {
        Remove-StaleCache -Manifest $manifest -CacheRoot $cache -Requirements $req
        foreach ($rel in 'winsw\2.12.0\WinSW-x64.exe', 'python\3.14.10\python-3.14.10-embed-amd64.zip', 'wheels\idna-3.20-py3-none-any.whl') {
            Join-Path $cache $rel | Should -Exist
        }
        foreach ($rel in 'winsw\2.11.0', 'dsound', 'wheels\idna-3.10-py3-none-any.whl', 'wheels\six-1.17.0-py2.py3-none-any.whl',
                         'winsw\2.12.0\WinSW-x64.exe.part') {
            Join-Path $cache $rel | Should -Not -Exist -Because "$rel is not pinned any more"
        }
    }

    It 'does nothing when there is no cache yet' {
        { Remove-StaleCache -Manifest $manifest -CacheRoot (Join-Path $root 'none') -Requirements $req } | Should -Not -Throw
    }
}

Describe 'Get-PipFailureMessage' {
    # fixtures\pip-*.txt are real pip 26.3 output (Python 3.14.10), with the local path anonymized.
    It 'names the package whose hash does not match (Hash mismatch)' {
        $lines = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'fixtures\pip-hash-mismatch.txt')
        Get-PipFailureMessage -Lines $lines -ExitCode 1 | Should -BeLike '*idna==3.20*does not match its hash*report it*'
    }

    It 'names the package listed without a hash (Dependency file without hashes)' {
        $lines = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'fixtures\pip-hashes-missing.txt')
        Get-PipFailureMessage -Lines $lines -ExitCode 1 | Should -BeLike '*no hash for idna==3.20*Nothing was installed*'
    }

    It 'names the package that has no prebuilt package (Package that would need compiling)' {
        $lines = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'fixtures\pip-no-matching-distribution.txt')
        Get-PipFailureMessage -Lines $lines -ExitCode 1 | Should -BeLike '*pycparser==2.10*does not compile*'
    }

    It 'reports the pip exit code for any other failure' {
        Get-PipFailureMessage -Lines @('ERROR: something else') -ExitCode 2 | Should -BeLike '*code 2*'
    }
}
