# Pester 5 tests for setup\setup-server.ps1 (spec panel-installer, tasks 5.1-5.6).
# The script is dot-sourced (its guard keeps the main program from running). External effects go
# through mockable functions: Invoke-Python (python/pip), Invoke-Download, Start-Process and the
# service cmdlets. Everything on disk happens under $TestDrive.
# fixtures\pip-*.txt are real pip 26.3 output (Python 3.14.10), with the local path anonymized.

[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSUseCompatibleCommands', '',
    Justification = 'Pester 5 syntax; the 5.1 profile only knows the inbox Pester 3.4')]
[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSUseDeclaredVarsMoreThanAssignments', '',
    Justification = 'Script parameters are overridden per test and read through dynamic scoping')]
param()

BeforeAll {
    $script:RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
    $script:Fixtures = Join-Path $PSScriptRoot 'fixtures'
    . (Join-Path $PSScriptRoot 'TestHelpers.ps1')
    Register-SideEffectBarrier
    . (Join-Path $script:RepoRoot 'setup\setup-server.ps1')

    function New-FakeVenv([string]$Dir, [string]$Version, [string]$BaseHome, [switch]$NoPython) {
        New-Item -ItemType Directory -Force -Path (Join-Path $Dir 'Scripts') | Out-Null
        if (-not $NoPython) { Set-Content -LiteralPath (Join-Path $Dir 'Scripts\python.exe') -Value 'fake' }
        Set-Content -LiteralPath (Join-Path $Dir 'pyvenv.cfg') -Encoding ASCII -Value @(
            "home = $BaseHome", 'include-system-site-packages = false', "version = $Version",
            "executable = $BaseHome\python.exe")
    }

    function Get-TreeHash([string]$Path) {
        Get-ChildItem -LiteralPath $Path -Recurse -File | Sort-Object FullName |
            ForEach-Object { $_.FullName.Substring($Path.Length) + '=' + (Get-FileHash -LiteralPath $_.FullName).Hash }
    }
}

Describe 'Side-effect barrier' {
    It 'blocks <Name> unless a test mocks it' -ForEach @(
        @{ Name = 'winget'; Call = { winget install --id Python.Python.3.14 } }
        @{ Name = 'Start-Process'; Call = { Start-Process -FilePath 'notepad.exe' } }
        @{ Name = 'Invoke-WebRequest'; Call = { Invoke-WebRequest -Uri 'https://example.invalid' } }
        @{ Name = 'Stop-Service'; Call = { Stop-Service -Name 'gamehub_service' } }
    ) {
        $Call | Should -Throw '*side-effect barrier*'
    }
}

Describe 'Installer defaults' {
    It 'installs Python 3.14.10 by default and only accepts 3.14' {
        $PythonInstallerVersion | Should -BeExactly '3.14.10'
        $PythonVersion | Should -BeExactly '3.14'
    }
}

Describe 'Get-PythonExe' {
    BeforeEach {
        $savedPath = $env:Path
        $bin = Join-Path $TestDrive 'bin'
        New-Item -ItemType Directory -Force -Path $bin | Out-Null
        $env:Path = "$bin;$env:SystemRoot\System32"
        Mock Get-Command { $null } -ParameterFilter { $Name -eq 'py' }
    }
    AfterEach { $env:Path = $savedPath }

    It 'rejects a python on PATH with another minor version' {
        Set-Content -LiteralPath (Join-Path $bin 'python.cmd') -Encoding ASCII -Value '@echo 3.12'
        Get-PythonExe | Should -BeNullOrEmpty
    }

    It 'accepts a python 3.14 on PATH' {
        Set-Content -LiteralPath (Join-Path $bin 'python.cmd') -Encoding ASCII -Value '@echo 3.14'
        Get-PythonExe | Should -BeExactly (Join-Path $bin 'python.cmd')
    }
}

Describe 'Install-PythonIfNeeded' {
    BeforeEach {
        Mock Write-Host { }
        Mock Invoke-Download { }
        Mock Start-Process { [pscustomobject]@{ ExitCode = 0 } }
    }

    It 'uses an installed Python 3.14 without installing another (Python 3.14 already installed)' {
        Mock Get-PythonExe { 'C:\Python314\python.exe' }
        Install-PythonIfNeeded | Should -BeExactly 'C:\Python314\python.exe'
        Should -Invoke Invoke-Download -Times 0 -Exactly
        Should -Invoke Start-Process -Times 0 -Exactly
    }

    It 'installs 3.14.10 from python.org when only another version is present (Only another Python version present)' {
        $script:lookups = 0
        Mock Get-PythonExe { $script:lookups++; if ($script:lookups -eq 1) { $null } else { 'C:\Program Files\Python314\python.exe' } }
        Install-PythonIfNeeded | Should -BeExactly 'C:\Program Files\Python314\python.exe'
        Should -Invoke Invoke-Download -Times 1 -Exactly -ParameterFilter {
            $Url -eq 'https://www.python.org/ftp/python/3.14.10/python-3.14.10-amd64.exe' }
        Should -Invoke Start-Process -Times 1 -Exactly -ParameterFilter {
            $FilePath -like '*python-3.14.10-amd64.exe' -and "$ArgumentList" -like '*InstallAllUsers=1*' }
    }

    It 'refuses an installer version of another minor before downloading anything' {
        Mock Get-PythonExe { $null }
        $PythonInstallerVersion = '3.13.5'
        { Install-PythonIfNeeded } | Should -Throw '*3.13.5*3.14*'
        Should -Invoke Invoke-Download -Times 0 -Exactly
    }

    It 'fails naming the exit code when the Python installer fails' {
        Mock Get-PythonExe { $null }
        Mock Start-Process { [pscustomobject]@{ ExitCode = 1603 } }
        { Install-PythonIfNeeded } | Should -Throw '*1603*'
    }

    It 'fails explaining how to install Python when installing it is disabled (No Python 3.14 and Python installation disabled)' {
        Mock Get-PythonExe { $null }
        $SkipPythonInstall = $true
        { Install-PythonIfNeeded } | Should -Throw '*3.14*python.org*'
        Should -Invoke Invoke-Download -Times 0 -Exactly
        Should -Invoke Start-Process -Times 0 -Exactly
    }
}

Describe 'Install-DirectXIfNeeded' {
    It 'does nothing with -SkipDirectXInstall even when DLLs are missing' {
        Mock Write-Host { }
        Mock Test-Path { $false } -ParameterFilter { "$Path" -like '*System32*' }
        Mock Invoke-Download { }
        $SkipDirectXInstall = $true
        Install-DirectXIfNeeded
        Should -Invoke Invoke-Download -Times 0 -Exactly
        Should -Invoke Start-Process -Times 0 -Exactly
    }
}

Describe 'Initialize-AppVenv' {
    BeforeEach {
        Mock Write-Host { }
        # TestDrive is shared by the tests of a Describe: give each test its own folder.
        $root = Join-Path $TestDrive ([guid]::NewGuid().ToString('n'))
        $base = Join-Path $root 'Python314'
        New-Item -ItemType Directory -Force -Path $base | Out-Null
        Set-Content -LiteralPath (Join-Path $base 'python.exe') -Value 'fake'
        $InstallRoot = Join-Path $root 'gamehub'
        $app = Join-Path $InstallRoot 'app'
        $venv = Join-Path $app '.venv'
        foreach ($d in $app, (Join-Path $InstallRoot 'data'), (Join-Path $InstallRoot 'gameservers\game1')) {
            New-Item -ItemType Directory -Force -Path $d | Out-Null
        }
        Set-Content -LiteralPath (Join-Path $app 'config.yaml') -Value 'app: {secret_key: keep-me}'
        Set-Content -LiteralPath (Join-Path $InstallRoot 'data\hub.db') -Value 'db'
        Set-Content -LiteralPath (Join-Path $InstallRoot 'gameservers\game1\save.bin') -Value 'save'
        $script:Base = $base
        Mock Invoke-Python {
            New-FakeVenv -Dir $Arguments[2] -Version '3.14.10' -BaseHome $script:Base
            [pscustomobject]@{ ExitCode = 0; Lines = @() }
        } -ParameterFilter { $Arguments[0] -eq '-m' -and $Arguments[1] -eq 'venv' }
    }

    It 'recreates a venv built with another Python version and leaves config, data and games alone (Virtual environment from another version)' {
        # The 3.12 base still exists, so only the version can trigger the recreation.
        $base312 = Join-Path $root 'Python312'
        New-Item -ItemType Directory -Force -Path $base312 | Out-Null
        Set-Content -LiteralPath (Join-Path $base312 'python.exe') -Value 'fake'
        New-FakeVenv -Dir $venv -Version '3.12.8' -BaseHome $base312
        Set-Content -LiteralPath (Join-Path $venv 'old-marker.txt') -Value 'old'
        $before = Get-TreeHash $InstallRoot | Where-Object { $_ -notlike '\app\.venv\*' }
        Initialize-AppVenv -PythonExe 'C:\Python314\python.exe' -AppDir $app | Should -BeExactly (Join-Path $venv 'Scripts\python.exe')
        Should -Invoke Invoke-Python -Times 1 -Exactly -ParameterFilter { $Exe -eq 'C:\Python314\python.exe' -and $Arguments[2] -eq $venv }
        Join-Path $venv 'old-marker.txt' | Should -Not -Exist
        (Get-Content -LiteralPath (Join-Path $venv 'pyvenv.cfg')) | Should -Contain 'version = 3.14.10'
        $after = Get-TreeHash $InstallRoot | Where-Object { $_ -notlike '\app\.venv\*' }
        $after | Should -Be $before
    }

    It 'reuses a venv built with Python 3.14 (Correct virtual environment)' {
        New-FakeVenv -Dir $venv -Version '3.14.4' -BaseHome $base
        Set-Content -LiteralPath (Join-Path $venv 'marker.txt') -Value 'kept'
        Initialize-AppVenv -PythonExe 'C:\Python314\python.exe' -AppDir $app | Should -BeExactly (Join-Path $venv 'Scripts\python.exe')
        Should -Invoke Invoke-Python -Times 0 -Exactly
        Join-Path $venv 'marker.txt' | Should -Exist
    }

    It 'recreates a venv whose python.exe is missing (Damaged virtual environment)' {
        New-FakeVenv -Dir $venv -Version '3.14.10' -BaseHome $base -NoPython
        Initialize-AppVenv -PythonExe 'C:\Python314\python.exe' -AppDir $app | Out-Null
        Should -Invoke Invoke-Python -Times 1 -Exactly
        Join-Path $venv 'Scripts\python.exe' | Should -Exist
    }

    It 'recreates a venv whose pyvenv.cfg is missing' {
        New-FakeVenv -Dir $venv -Version '3.14.10' -BaseHome $base
        Remove-Item -LiteralPath (Join-Path $venv 'pyvenv.cfg')
        Initialize-AppVenv -PythonExe 'C:\Python314\python.exe' -AppDir $app | Out-Null
        Should -Invoke Invoke-Python -Times 1 -Exactly
    }

    It 'recreates a venv whose base Python no longer exists' {
        New-FakeVenv -Dir $venv -Version '3.14.4' -BaseHome (Join-Path $root 'removed-python')
        Initialize-AppVenv -PythonExe 'C:\Python314\python.exe' -AppDir $app | Out-Null
        Should -Invoke Invoke-Python -Times 1 -Exactly
    }

    It 'creates the venv when there is none' {
        Initialize-AppVenv -PythonExe 'C:\Python314\python.exe' -AppDir $app | Out-Null
        Should -Invoke Invoke-Python -Times 1 -Exactly
    }

    It 'fails when Python cannot create the venv' {
        # Same filter as the BeforeEach mock: Pester prefers filtered mocks, newest first.
        Mock Invoke-Python { [pscustomobject]@{ ExitCode = 1; Lines = @('Error: boom') } } -ParameterFilter { $Arguments[1] -eq 'venv' }
        { Initialize-AppVenv -PythonExe 'C:\Python314\python.exe' -AppDir $app } | Should -Throw "*$venv*"
    }
}

Describe 'Install-AppDependency' {
    BeforeEach { Mock Write-Host { } }

    It 'installs exactly the hashed lock, binaries only, without upgrading pip, setuptools or wheel' {
        Mock Invoke-Python { [pscustomobject]@{ ExitCode = 0; Lines = @('Successfully installed x') } }
        Install-AppDependency -VenvPython 'C:\gamehub\app\.venv\Scripts\python.exe' -Requirements 'C:\gamehub\app\requirements.txt'
        Should -Invoke Invoke-Python -Times 1 -Exactly -ParameterFilter {
            $Exe -eq 'C:\gamehub\app\.venv\Scripts\python.exe' -and
            ($Arguments -join ' ') -eq '-m pip install --require-hashes --only-binary=:all: --disable-pip-version-check --no-input -r C:\gamehub\app\requirements.txt'
        }
        Should -Invoke Invoke-Python -Times 0 -Exactly -ParameterFilter { $Arguments -contains '--upgrade' -or $Arguments -contains '-U' }
    }

    It 'names the package whose hash does not match (Hash mismatch)' {
        $lines = Get-Content -LiteralPath (Join-Path $script:Fixtures 'pip-hash-mismatch.txt')
        Mock Invoke-Python { [pscustomobject]@{ ExitCode = 1; Lines = $lines } }
        { Install-AppDependency -VenvPython 'py.exe' -Requirements 'r.txt' } | Should -Throw '*idna==3.20*hash*'
    }

    It 'names the package listed without a hash (Dependency file without hashes)' {
        $lines = Get-Content -LiteralPath (Join-Path $script:Fixtures 'pip-hashes-missing.txt')
        Mock Invoke-Python { [pscustomobject]@{ ExitCode = 1; Lines = $lines } }
        { Install-AppDependency -VenvPython 'py.exe' -Requirements 'r.txt' } | Should -Throw '*hash de idna==3.20*'
    }

    It 'names the package that has no prebuilt package (Package that would need compiling)' {
        $lines = Get-Content -LiteralPath (Join-Path $script:Fixtures 'pip-no-matching-distribution.txt')
        Mock Invoke-Python { [pscustomobject]@{ ExitCode = 1; Lines = $lines } }
        { Install-AppDependency -VenvPython 'py.exe' -Requirements 'r.txt' } | Should -Throw '*pycparser==2.10*'
    }

    It 'reports the pip exit code for any other failure' {
        Mock Invoke-Python { [pscustomobject]@{ ExitCode = 2; Lines = @('ERROR: something else') } }
        { Install-AppDependency -VenvPython 'py.exe' -Requirements 'r.txt' } | Should -Throw '*2*'
    }
}

Describe 'Invoke-ServerSetup (main program)' {
    BeforeEach {
        $InstallRoot = Join-Path $TestDrive ([guid]::NewGuid().ToString('n'))
        $AppDir = Join-Path $InstallRoot 'app'
        $ServiceName = 'gamehub_pester'
        $SkipServiceStart = $true
        Mock Write-Host { }
        Mock Assert-Admin { }
        Mock Install-PythonIfNeeded { 'C:\Python314\python.exe' }
        Mock Install-VcRuntimeIfNeeded { }
        Mock Install-ServerCoreAppCompatibilityIfNeeded { $false }
        Mock Install-MediaFoundationIfNeeded { $false }
        Mock Install-DirectXIfNeeded { }
        Mock Copy-Application { }
        Mock Initialize-AppVenv { 'C:\gamehub\app\.venv\Scripts\python.exe' }
        Mock Install-AppDependency { }
        Mock Initialize-AppConfig { 9090 }
        Mock Add-PanelFirewallRule { }
        Mock Install-WinSW { 'C:\gamehub\tools\WinSW.exe' }
        Mock Install-Service { }
        Mock Get-Service { [pscustomobject]@{ Name = 'gamehub_pester'; Status = 'Running' } }
        Mock Stop-Service { }
        Mock Start-Service { }
        Mock Test-Panel { 'OK' }
        Push-Location $TestDrive
    }
    AfterEach { Pop-Location }

    It 'builds the venv with the chosen Python and installs the lock of the installed app' {
        Invoke-ServerSetup
        Should -Invoke Initialize-AppVenv -Times 1 -Exactly -ParameterFilter { $PythonExe -eq 'C:\Python314\python.exe' -and $AppDir -eq $AppDir }
        Should -Invoke Install-AppDependency -Times 1 -Exactly -ParameterFilter {
            $VenvPython -eq 'C:\gamehub\app\.venv\Scripts\python.exe' -and $Requirements -eq (Join-Path $AppDir 'requirements.txt') }
    }

    It 'starts the service again when installing the dependencies fails (Failure after stopping the service)' {
        Mock Install-AppDependency { throw 'idna==3.20 does not match its hash' }
        { Invoke-ServerSetup } | Should -Throw '*idna==3.20*'
        Should -Invoke Stop-Service -Times 1 -Exactly
        Should -Invoke Start-Service -Times 1 -Exactly
        Should -Invoke Initialize-AppConfig -Times 0 -Exactly
        Should -Invoke Install-Service -Times 0 -Exactly
    }

    It 'does not touch the installed application when Python 3.14 is missing (No Python 3.14 and Python installation disabled)' {
        Mock Install-PythonIfNeeded { throw 'Falta Python 3.14' }
        { Invoke-ServerSetup } | Should -Throw '*Python 3.14*'
        Should -Invoke Copy-Application -Times 0 -Exactly
        Should -Invoke Initialize-AppVenv -Times 0 -Exactly
        Should -Invoke Install-AppDependency -Times 0 -Exactly
    }
}

Describe 'Copy-Application' {
    BeforeEach {
        Mock Write-Host { }
        $root = Join-Path $TestDrive ([guid]::NewGuid().ToString('n'))
        $src = Join-Path $root 'src'
        $app = Join-Path $root 'gamehub\app'
        $files = @{
            'main.py' = 'x'; 'manage.py' = 'x'; 'run.py' = 'x'; 'requirements.txt' = 'x'; 'LICENSE' = 'x'
            'config.yaml' = 'app: {secret_key: from-source}'
            'templates\base.html' = 'x'; 'static\js\app.js' = 'x'; 'core\config.py' = 'x'
            'core\__pycache__\config.cpython-314.pyc' = 'x'
            'tests\test_x.py' = 'x'; 'openspec\config.yaml' = 'x'; '.agents\skills\s.md' = 'x'
            '.claude\skills\s.md' = 'x'; 'analysis\a.md' = 'x'; 'docs\d.md' = 'x'; 'tools\mock_server.py' = 'x'
            'setup\setup-server.ps1' = 'x'; '.venv\Scripts\python.exe' = 'x'; '.git\HEAD' = 'x'
            'README.md' = 'x'; 'pyproject.toml' = 'x'; 'requirements-dev.txt' = 'x'; 'DEPLOYED_VERSION.txt' = 'x'
        }
        foreach ($rel in $files.Keys) {
            $path = Join-Path $src $rel
            New-Item -ItemType Directory -Force -Path (Split-Path $path) | Out-Null
            Set-Content -LiteralPath $path -Value $files[$rel]
        }
        Copy-Item -LiteralPath (Join-Path $script:RepoRoot 'setup\runtime-exclude.txt') -Destination (Join-Path $src 'setup\runtime-exclude.txt')
        $script:ConfigPreserved = $false
    }

    It 'copies only runtime files (Development folders excluded)' {
        Copy-Application -SourceRoot $src -TargetDir $app
        foreach ($rel in 'main.py', 'manage.py', 'run.py', 'requirements.txt', 'LICENSE', 'config.yaml',
                         'templates\base.html', 'static\js\app.js', 'core\config.py') {
            Join-Path $app $rel | Should -Exist
        }
        foreach ($rel in 'tests', 'openspec', '.agents', '.claude', 'analysis', 'docs', 'tools', 'setup',
                         '.venv', '.git', 'core\__pycache__', 'README.md', 'pyproject.toml',
                         'requirements-dev.txt', 'DEPLOYED_VERSION.txt') {
            Join-Path $app $rel | Should -Not -Exist -Because "$rel is not needed to run the panel"
        }
    }

    It 'keeps an existing config.yaml (Update with existing configuration)' {
        New-Item -ItemType Directory -Force -Path $app | Out-Null
        Set-Content -LiteralPath (Join-Path $app 'config.yaml') -Value 'app: {secret_key: installed}'
        Copy-Application -SourceRoot $src -TargetDir $app
        Get-Content -LiteralPath (Join-Path $app 'config.yaml') | Should -BeExactly 'app: {secret_key: installed}'
        $script:ConfigPreserved | Should -BeTrue
    }

    It 'copies the source config.yaml on a fresh installation (Fresh installation)' {
        Copy-Application -SourceRoot $src -TargetDir $app
        Get-Content -LiteralPath (Join-Path $app 'config.yaml') | Should -BeExactly 'app: {secret_key: from-source}'
        $script:ConfigPreserved | Should -BeFalse
    }

    It 'removes development leftovers of earlier installations but keeps the venv (Development leftovers removed)' {
        foreach ($rel in 'openspec\old.md', 'tests\old.py', 'analysis\old.md', '.venv\Scripts\python.exe', 'DEPLOYED_VERSION.txt') {
            $path = Join-Path $app $rel
            New-Item -ItemType Directory -Force -Path (Split-Path $path) | Out-Null
            Set-Content -LiteralPath $path -Value 'old'
        }
        Copy-Application -SourceRoot $src -TargetDir $app
        foreach ($rel in 'openspec', 'tests', 'analysis') { Join-Path $app $rel | Should -Not -Exist }
        Join-Path $app '.venv\Scripts\python.exe' | Should -Exist
        Get-Content -LiteralPath (Join-Path $app 'DEPLOYED_VERSION.txt') | Should -BeExactly 'old' -Because 'the deploy tool writes it after a successful install'
    }

    It 'fails clearly when the exclusion list is missing' {
        { Get-RuntimeExclusion -Path (Join-Path $TestDrive 'missing.txt') } | Should -Throw '*missing.txt*'
    }
}
