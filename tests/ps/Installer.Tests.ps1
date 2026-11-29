# Pester 5 tests for setup\setup-server.ps1: the main program, the service and the application copy
# (spec panel-installer, prerequisites-cache; design D9).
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
        @{ Name = 'icacls'; Call = { icacls 'C:\gamehub' /inheritance:r } }
        @{ Name = 'Set-Acl'; Call = { Set-Acl -Path 'C:\gamehub' -AclObject (New-Object System.Security.AccessControl.DirectorySecurity) } }
    ) {
        $Call | Should -Throw '*side-effect barrier*'
    }
}

Describe 'No system Python' {
    It 'never looks for, runs or installs a Python of the machine (Server without Python, Python 3.14 already installed)' {
        foreach ($file in 'setup\setup-server.ps1', 'setup\prerequisites.ps1') {
            $text = Get-Content -LiteralPath (Join-Path $script:RepoRoot $file) -Raw
            $text | Should -Not -Match '(?m)^[^#]*&\s*py\b' -Because "$file must not use the py launcher"
            $text | Should -Not -Match 'Get-Command\s+(py|python)\b' -Because "$file must not look for a Python on the PATH"
            $text | Should -Not -Match 'python-[\d.$A-Za-z{}()]+-amd64\.exe' -Because "$file must not download the python.org installer"
            $text | Should -Not -Match 'InstallAllUsers' -Because "$file must not install Python for the machine"
        }
    }
}

Describe 'Invoke-ServerSetup (main program)' {
    BeforeEach {
        $InstallRoot = Join-Path $TestDrive ([guid]::NewGuid().ToString('n'))
        $AppDir = Join-Path $InstallRoot 'app'
        $ServiceName = 'gamehub_pester'
        $SkipServiceStart = $false
        $Offline = $false
        $script:calls = New-Object System.Collections.Generic.List[string]
        $script:summary = New-Object System.Collections.Generic.List[string]
        Mock Write-Host { $script:summary.Add("$Object") }
        Mock Assert-Admin { }
        Mock Assert-DedicatedInstallRoot { $script:calls.Add('guard') }
        Mock Set-InstallRootAccess { $script:calls.Add('access') }
        Mock Get-RuntimeState { [pscustomobject]@{ Ok = $false; Reason = 'there is none yet' } }
        Mock Test-VcRuntimeNeeded { $true }
        Mock Test-DirectXNeeded { $true }
        Mock Import-InstalledWinSW { }
        Mock Get-Prerequisite { $script:calls.Add("get:$($Entry.id)"); "C:\cache\$($Entry.id)\$($Entry.file)" }
        Mock New-ToolPython { 'C:\tool\python.exe' }
        Mock Remove-ToolPython { }
        Mock Get-Wheelhouse { $script:calls.Add('wheels') }
        Mock New-PythonRuntime { $script:calls.Add('build'); Join-Path $InstallRoot 'python.new' }
        Mock Install-VcRuntime { $script:calls.Add('vc'); [pscustomobject]@{ RestartNeeded = $false; Failed = $false } }
        Mock Install-ServerCoreAppCompatibilityIfNeeded { $false }
        Mock Install-MediaFoundationIfNeeded { $false }
        Mock Install-DirectX { $script:calls.Add('dx') }
        Mock Get-Service { [pscustomobject]@{ Name = 'gamehub_pester'; Status = 'Running' } }
        Mock Stop-Service { $script:calls.Add('stop') }
        Mock Start-Service { $script:calls.Add('start') }
        Mock Copy-Application { $script:calls.Add('copy') }
        Mock Switch-PythonRuntime { $script:calls.Add('swap') }
        Mock Restore-PythonRuntime { $script:calls.Add('restore') }
        Mock Initialize-AppConfig { $script:calls.Add('config'); 9090 }
        Mock Add-PanelFirewallRule { }
        Mock Remove-LegacyGameFirewallRule { $script:calls.Add('legacy') }
        Mock Install-Service { $script:calls.Add('service') }
        Mock Test-Panel { 'OK HTTP 200' }
        Mock Complete-PythonRuntime { $script:calls.Add('complete') }
        Mock Remove-StaleCache { $script:calls.Add('prune') }
        Mock Write-GamePrerequisiteReport { $script:calls.Add('report'); @('[missing] DirectSound (dsound.dll): Needed by: Windrose.') }
        Push-Location $TestDrive
    }
    AfterEach { Pop-Location }

    It 'obtains everything and builds the runtime before it stops the service, then switches and finishes' {
        Invoke-ServerSetup
        $order = @($script:calls)
        foreach ($early in 'access', 'get:winsw', 'get:python', 'get:pip', 'get:vc_redist', 'get:directx', 'wheels', 'build', 'vc', 'dx') {
            [array]::IndexOf($order, $early) | Should -BeLessThan ([array]::IndexOf($order, 'stop')) -Because "$early happens while the panel still runs"
        }
        [array]::IndexOf($order, 'guard') | Should -Be 0
        ($order | Where-Object { $_ -in 'stop', 'copy', 'swap', 'config', 'legacy', 'service', 'start', 'complete', 'prune', 'report' }) |
            Should -Be @('stop', 'copy', 'swap', 'config', 'legacy', 'service', 'start', 'complete', 'prune', 'report')
        Should -Invoke Initialize-AppConfig -Times 1 -Exactly -ParameterFilter { $Python -eq (Join-Path $InstallRoot 'python\python.exe') }
        Should -Invoke Install-Service -Times 1 -Exactly -ParameterFilter { $WinSWExe -eq 'C:\cache\winsw\WinSW-x64.exe' }
    }

    It 'reuses a runtime that matches and then needs neither Python, pip nor the wheels' {
        Mock Get-RuntimeState { [pscustomobject]@{ Ok = $true; Reason = '' } }
        Mock Test-VcRuntimeNeeded { $false }
        Mock Test-DirectXNeeded { $false }
        Invoke-ServerSetup
        @($script:calls | Where-Object { $_ -like 'get:*' }) | Should -Be @('get:winsw')
        Should -Invoke Get-Wheelhouse -Times 0 -Exactly
        Should -Invoke New-PythonRuntime -Times 0 -Exactly
        Should -Invoke Install-VcRuntime -Times 0 -Exactly
        Should -Invoke Install-DirectX -Times 0 -Exactly
    }

    It 'lists every file it could not obtain and changes nothing (Download fails during an update)' {
        Mock Get-Prerequisite { throw "Could not download $($Entry.name) from $($Entry.url): no route" } -ParameterFilter { $Entry.id -in 'vc_redist', 'directx' }
        { Invoke-ServerSetup } | Should -Throw '*Visual C++*DirectX*internet access*deploy*'
        Should -Invoke Stop-Service -Times 0 -Exactly
        Should -Invoke Copy-Application -Times 0 -Exactly
        Should -Invoke New-PythonRuntime -Times 0 -Exactly
        Should -Invoke Remove-StaleCache -Times 0 -Exactly -Because 'nothing is removed from the cache after a failure (Installation fails)'
    }

    It 'leaves the service alone when building the runtime fails (Building the new runtime fails)' {
        Mock New-PythonRuntime { throw 'Dependencies not installed: idna==3.20 does not match its hash' }
        { Invoke-ServerSetup } | Should -Throw '*idna==3.20*'
        Should -Invoke Stop-Service -Times 0 -Exactly
        Should -Invoke Copy-Application -Times 0 -Exactly
    }

    It 'never downloads offline and says how to bring what is missing (Offline with files missing)' {
        $Offline = $true
        Mock Get-Prerequisite { throw "$($Entry.name) $($Entry.version) ($($Entry.file)) is in neither the cache nor the package." } -ParameterFilter { $Entry.id -eq 'vc_redist' }
        Mock Get-Wheelhouse { throw 'Python packages in neither the cache nor the package: idna==3.20, pyyaml==6.0.3.' }
        { Invoke-ServerSetup } | Should -Throw '*VC_redist.x64.exe*idna==3.20, pyyaml==6.0.3*deploy*'
        Should -Invoke Get-Prerequisite -ParameterFilter { -not $Offline } -Times 0 -Exactly
        Should -Invoke Get-Wheelhouse -ParameterFilter { -not $Offline } -Times 0 -Exactly
        Should -Invoke Stop-Service -Times 0 -Exactly
    }

    It 'completes offline when everything is available (Offline with everything available)' {
        $Offline = $true
        Invoke-ServerSetup
        Should -Invoke Get-Prerequisite -ParameterFilter { $Offline } -Times 5 -Exactly
        Should -Invoke Install-Service -Times 1 -Exactly
    }

    It 'puts the previous runtime back and starts the service again when the switch fails (Failure after stopping the service)' {
        Mock Install-Service { throw 'WinSW could not install the gamehub_pester service (exit code 1060).' }
        { Invoke-ServerSetup } | Should -Throw '*1060*'
        $order = @($script:calls)
        [array]::IndexOf($order, 'restore') | Should -BeGreaterThan ([array]::IndexOf($order, 'swap'))
        [array]::IndexOf($order, 'start') | Should -BeGreaterThan ([array]::IndexOf($order, 'restore'))
        Should -Invoke Complete-PythonRuntime -Times 0 -Exactly
        Should -Invoke Remove-StaleCache -Times 0 -Exactly
    }

    It 'removes the old virtual environment and the old WinSW copy only after success (Old virtual environment removed)' {
        New-Item -ItemType Directory -Force -Path (Join-Path $AppDir '.venv\Scripts'), (Join-Path $InstallRoot 'tools') | Out-Null
        Set-Content -LiteralPath (Join-Path $AppDir '.venv\pyvenv.cfg') -Value 'home = C:\Program Files\Python314'
        Set-Content -LiteralPath (Join-Path $InstallRoot 'tools\WinSW.exe') -Value 'old copy'
        Invoke-ServerSetup
        Join-Path $AppDir '.venv' | Should -Not -Exist
        Join-Path $InstallRoot 'tools\WinSW.exe' | Should -Not -Exist
        ($script:summary -join "`n") | Should -BeLike '*C:\Program Files\Python314*no longer*not removed*'
    }

    It 'keeps the old virtual environment when the update fails (Old virtual environment kept on failure)' {
        New-Item -ItemType Directory -Force -Path (Join-Path $AppDir '.venv\Scripts') | Out-Null
        Mock Install-Service { throw 'boom' }
        { Invoke-ServerSetup } | Should -Throw
        Join-Path $AppDir '.venv' | Should -Exist
    }

    It 'prints the game prerequisite report and the restart notice in the summary' {
        Mock Install-VcRuntime { [pscustomobject]@{ RestartNeeded = $true; Failed = $false } }
        Invoke-ServerSetup
        $text = $script:summary -join "`n"
        $text | Should -BeLike '*DirectSound (dsound.dll)*Windrose*'
        $text | Should -BeLike '*Restart Windows*'
    }

    It 'skips Visual C++ and DirectX when told to' {
        $SkipVcRuntimeInstall = $true
        $SkipDirectXInstall = $true
        Invoke-ServerSetup
        Should -Invoke Test-VcRuntimeNeeded -Times 0 -Exactly
        Should -Invoke Install-VcRuntime -Times 0 -Exactly
        Should -Invoke Install-DirectX -Times 0 -Exactly
    }
}

Describe 'Install-Service' {
    BeforeEach {
        Mock Write-Host { }
        $InstallRoot = Join-Path $TestDrive ([guid]::NewGuid().ToString('n'))
        $AppDir = Join-Path $InstallRoot 'app'
        $ServiceName = 'gamehub_pester'
        $winsw = Join-Path $InstallRoot 'cache\winsw\2.12.0\WinSW-x64.exe'
        New-Item -ItemType Directory -Force -Path (Split-Path $winsw) | Out-Null
        Set-Content -LiteralPath $winsw -Value 'verified winsw'
        Mock Get-Service { $null }
        Mock Invoke-ServiceWrapper { 0 }
    }

    It 'runs the panel with the private runtime, unbuffered, from the application folder' {
        Install-Service -WinSWExe $winsw -Port 8080 | Should -BeExactly (Join-Path $InstallRoot 'tools\gamehub_pester.exe')
        [xml]$xml = Get-Content -LiteralPath (Join-Path $InstallRoot 'tools\gamehub_pester.xml') -Raw
        $xml.service.executable | Should -BeExactly (Join-Path $InstallRoot 'python\python.exe')
        $xml.service.arguments | Should -BeExactly '-u run.py' -Because 'the embeddable Python ignores PYTHONUNBUFFERED'
        $xml.service.workingdirectory | Should -BeExactly $AppDir
        Get-Content -LiteralPath (Join-Path $InstallRoot 'tools\gamehub_pester.exe') | Should -BeExactly 'verified winsw'
        Should -Invoke Invoke-ServiceWrapper -Times 1 -Exactly -ParameterFilter { $Verb -eq 'install' }
    }

    It 'escapes paths so the service definition stays valid XML' {
        $InstallRoot = Join-Path $TestDrive 'Games & Co'
        $AppDir = Join-Path $InstallRoot 'app'
        Install-Service -WinSWExe $winsw -Port 8080 | Out-Null
        [xml]$xml = Get-Content -LiteralPath (Join-Path $InstallRoot 'tools\gamehub_pester.xml') -Raw
        $xml.service.workingdirectory | Should -BeExactly $AppDir
    }

    It 'names the exit code when WinSW cannot install the service' {
        Mock Invoke-ServiceWrapper { 1060 }
        { Install-Service -WinSWExe $winsw -Port 8080 } | Should -Throw '*1060*'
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

Describe 'Remove-LegacyGameFirewallRule' {
    BeforeEach {
        Mock Write-Host { }
        $script:warnings = @()
        Mock Write-Warn { $script:warnings += $Message }
    }

    It 'removes only the old per-port Enshrouded rules (Update over a server with an old rule)' {
        $old = @([pscustomobject]@{ DisplayName = 'GameHub Enshrouded UDP 15637' }, [pscustomobject]@{ DisplayName = 'GameHub Enshrouded UDP 17061' })
        Mock Get-NetFirewallRule { $old } -ParameterFilter { $DisplayName -eq 'GameHub Enshrouded UDP *' }
        Mock Remove-NetFirewallRule { }
        Remove-LegacyGameFirewallRule
        Should -Invoke Get-NetFirewallRule -Times 1 -Exactly -ParameterFilter { $DisplayName -eq 'GameHub Enshrouded UDP *' }
        Should -Invoke Remove-NetFirewallRule -Times 2 -Exactly -Because 'one call per old rule piped in'
    }

    It 'does nothing and says nothing when there is no old rule (No old rule)' {
        Mock Get-NetFirewallRule { @() }
        Mock Remove-NetFirewallRule { }
        Remove-LegacyGameFirewallRule
        Should -Invoke Remove-NetFirewallRule -Times 0 -Exactly
        $script:warnings | Should -BeNullOrEmpty
    }

    It 'only warns when they cannot be removed' {
        Mock Get-NetFirewallRule { throw 'access denied' }
        { Remove-LegacyGameFirewallRule } | Should -Not -Throw
        ($script:warnings -join ' ') | Should -BeLike '*Enshrouded*access denied*'
    }
}
