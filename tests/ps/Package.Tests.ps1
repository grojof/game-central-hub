# Pester 5 tests: what the deploy package contains and that it leaves out exactly what the
# installer leaves out (spec deploy-tool, tasks 6.1-6.2, design D8). Both scripts are dot-sourced;
# the package and the installation are built from the same temporary project tree.

[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSUseCompatibleCommands', '',
    Justification = 'Pester 5 syntax; the 5.1 profile only knows the inbox Pester 3.4')]
[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSUseDeclaredVarsMoreThanAssignments', '',
    Justification = 'ProjectRoot is read by New-DeployPackage through dynamic scoping')]
param()

BeforeAll {
    $script:RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
    . (Join-Path $PSScriptRoot 'TestHelpers.ps1')
    Register-SideEffectBarrier
    . (Join-Path $script:RepoRoot 'setup\deploy.ps1')
    . (Join-Path $script:RepoRoot 'setup\setup-server.ps1')
    Add-Type -AssemblyName System.IO.Compression.FileSystem

    function New-ProjectTree([string]$Root) {
        $files = @(
            'main.py', 'manage.py', 'run.py', 'requirements.txt', 'LICENSE', 'config.yaml',
            'templates\base.html', 'static\js\app.js', 'core\config.py', 'core\__pycache__\config.cpython-314.pyc',
            'tests\test_x.py', 'openspec\config.yaml', '.agents\skills\s.md', '.claude\skills\s.md',
            'analysis\a.md', 'docs\d.md', 'tools\mock_server.py', '.venv\Scripts\python.exe', '.git\HEAD',
            'README.md', 'pyproject.toml', 'requirements-dev.txt', 'deploy.bat', 'prerequisites.json',
            'setup\setup-server.ps1', 'setup\deploy.ps1', 'setup\prerequisites.ps1',
            'setup\redist\VC_redist.x64.exe', 'cache\winsw\2.12.0\WinSW-x64.exe', 'prerequisites\directx\x.exe'
        )
        foreach ($rel in $files) {
            $path = Join-Path $Root $rel
            New-Item -ItemType Directory -Force -Path (Split-Path $path) | Out-Null
            Set-Content -LiteralPath $path -Value $rel
        }
        Copy-Item -LiteralPath (Join-Path $script:RepoRoot 'setup\runtime-exclude.txt') -Destination (Join-Path $Root 'setup\runtime-exclude.txt')
    }

    function Get-ZipEntry([string]$ZipPath) {
        $zip = [System.IO.Compression.ZipFile]::OpenRead($ZipPath)
        try { return @($zip.Entries | Where-Object { $_.Name } | ForEach-Object { $_.FullName -replace '/', '\' }) }
        finally { $zip.Dispose() }
    }

    function Get-RelativeFile([string]$Root) {
        $prefix = $Root.TrimEnd('\').Length + 1
        return @(Get-ChildItem -LiteralPath $Root -Recurse -File -Force | ForEach-Object { $_.FullName.Substring($prefix) })
    }
}

Describe 'New-DeployPackage' {
    BeforeEach {
        Mock Write-Host { }
        # TestDrive is shared by the tests of a Describe: each test gets its own folder.
        $root = Join-Path $TestDrive ([guid]::NewGuid().ToString('n'))
        $ProjectRoot = Join-Path $root 'project'
        New-ProjectTree $ProjectRoot
        $out = Join-Path $root 'out'
        New-Item -ItemType Directory -Path $out | Out-Null
    }

    It 'contains what the installer needs and nothing for development (Package contents)' {
        $zip = New-DeployPackage -IncludeConfig $true -Version 'test' -OutputDir $out
        $entries = Get-ZipEntry $zip
        foreach ($rel in 'main.py', 'manage.py', 'run.py', 'requirements.txt', 'LICENSE', 'templates\base.html',
                         'static\js\app.js', 'core\config.py', 'setup\setup-server.ps1', 'setup\prerequisites.ps1',
                         'setup\runtime-exclude.txt', 'prerequisites.json', 'DEPLOYED_VERSION.txt') {
            $entries | Should -Contain $rel
        }
        foreach ($folder in 'tests', 'openspec', '.agents', '.claude', 'analysis', 'docs', 'tools', '.venv', '.git', 'core\__pycache__',
                           'setup\redist', 'cache', 'prerequisites') {
            @($entries | Where-Object { $_ -like "$folder\*" }) | Should -BeNullOrEmpty -Because "$folder is not needed on the server"
        }
        foreach ($file in 'README.md', 'pyproject.toml', 'requirements-dev.txt', 'deploy.bat') {
            $entries | Should -Not -Contain $file
        }
    }

    It 'leaves config.yaml out on an update and includes it on a first installation (Update without configuration)' {
        Get-ZipEntry (New-DeployPackage -IncludeConfig $false -Version 'u' -OutputDir $out) |
            Should -Not -Contain 'config.yaml'
        Get-ZipEntry (New-DeployPackage -IncludeConfig $true -Version 'f' -OutputDir $out) |
            Should -Contain 'config.yaml'
    }

    It 'carries the prerequisites it is given under prerequisites\ (Package with prerequisites)' {
        $file = Join-Path $root 'pc-cache\winsw\2.12.0\WinSW-x64.exe'
        New-Item -ItemType Directory -Force -Path (Split-Path $file) | Out-Null
        Set-Content -LiteralPath $file -Value 'winsw'
        $prereqs = @([pscustomobject]@{ Source = $file; Entry = 'prerequisites\winsw\2.12.0\WinSW-x64.exe' })
        $entries = Get-ZipEntry (New-DeployPackage -IncludeConfig $false -Version 'p' -OutputDir $out -Prerequisites $prereqs)
        @($entries | Where-Object { $_ -like 'prerequisites\*' }) | Should -Be @('prerequisites\winsw\2.12.0\WinSW-x64.exe')
    }

    It 'carries no prerequisite when none is given, even with a filled cache (Prerequisites not requested)' {
        $entries = Get-ZipEntry (New-DeployPackage -IncludeConfig $false -Version 'n' -OutputDir $out)
        @($entries | Where-Object { $_ -like 'prerequisites\*' -or $_ -like 'cache\*' -or $_ -like '*.whl' }) | Should -BeNullOrEmpty
    }

    It 'never carries the old setup\redist folder (Files left in the old redist folder)' {
        $entries = Get-ZipEntry (New-DeployPackage -IncludeConfig $true -Version 'r' -OutputDir $out)
        @($entries | Where-Object { $_ -like 'setup\redist\*' }) | Should -BeNullOrEmpty
    }

    It 'writes the package into the given folder' {
        $zip = New-DeployPackage -IncludeConfig $false -Version 'v' -OutputDir $out
        Split-Path $zip | Should -Be $out
    }
}

Describe 'Package and installation share one exclusion list' {
    BeforeEach {
        Mock Write-Host { }
        $root = Join-Path $TestDrive ([guid]::NewGuid().ToString('n'))
        $ProjectRoot = Join-Path $root 'project'
        New-ProjectTree $ProjectRoot
        $out = Join-Path $root 'out'
        $app = Join-Path $root 'gamehub\app'
        New-Item -ItemType Directory -Path $out | Out-Null
    }

    It 'leaves a newly listed folder out of both (New exclusion)' {
        New-Item -ItemType Directory -Force -Path (Join-Path $ProjectRoot 'brand-new-dev-folder') | Out-Null
        Set-Content -LiteralPath (Join-Path $ProjectRoot 'brand-new-dev-folder\notes.txt') -Value 'dev'
        Add-Content -LiteralPath (Join-Path $ProjectRoot 'setup\runtime-exclude.txt') -Value 'brand-new-dev-folder'

        $entries = Get-ZipEntry (New-DeployPackage -IncludeConfig $true -Version 'n' -OutputDir $out)
        Copy-Application -SourceRoot $ProjectRoot -TargetDir $app

        @($entries | Where-Object { $_ -like 'brand-new-dev-folder\*' }) | Should -BeNullOrEmpty
        Join-Path $app 'brand-new-dev-folder' | Should -Not -Exist
    }

    It 'installs exactly what the package carries, except setup and the version stamp' {
        $entries = Get-ZipEntry (New-DeployPackage -IncludeConfig $true -Version 'c' -OutputDir $out)
        Copy-Application -SourceRoot $ProjectRoot -TargetDir $app
        $packaged = @($entries | Where-Object { $_ -notlike 'setup\*' -and $_ -ne 'DEPLOYED_VERSION.txt' } | Sort-Object)
        $installed = @(Get-RelativeFile $app | Sort-Object)
        $installed | Should -Be $packaged
    }
}

Describe 'Update-LocalCache' {
    BeforeEach {
        Mock Write-Host { }
        $root = Join-Path $TestDrive ([guid]::NewGuid().ToString('n'))
        $cache = Join-Path $root 'cache'
        New-Item -ItemType Directory -Force -Path $root | Out-Null
        $req = Join-Path $root 'requirements.txt'
        Set-Content -LiteralPath $req -Value "idna==3.20 \`n    --hash=sha256:aaaa"
        $sha = { param($text) $h = [System.Security.Cryptography.SHA256]::Create(); try { (($h.ComputeHash([Text.Encoding]::ASCII.GetBytes($text)) | ForEach-Object { $_.ToString('x2') }) -join '') } finally { $h.Dispose() } }
        $manifest = [pscustomobject]@{ downloads = @(
            [pscustomobject]@{ id = 'python'; name = 'Python'; version = '3.14.10'; file = 'python.zip'; url = 'https://www.python.org/python.zip'; sha256 = (& $sha 'python') },
            [pscustomobject]@{ id = 'pip'; name = 'pip'; version = '26.2.2'; file = 'pip.whl'; url = 'https://files.pythonhosted.org/pip.whl'; sha256 = (& $sha 'pip') },
            [pscustomobject]@{ id = 'winsw'; name = 'WinSW'; version = '2.12.0'; file = 'WinSW-x64.exe'; url = 'https://github.com/w.exe'; sha256 = (& $sha 'winsw') }) }
        Mock Invoke-Download {
            $text = if ($Url -like '*pip.whl') { 'pip' } elseif ($Url -like '*python.zip') { 'python' } else { 'winsw' }
            [IO.File]::WriteAllBytes($Destination, [Text.Encoding]::ASCII.GetBytes($text))
        }
        Mock New-ToolPython { 'C:\tool\python.exe' }
        Mock Remove-ToolPython { }
        Mock Get-Wheelhouse { }
    }

    It 'downloads and verifies every prerequisite and the server wheels into the PC cache (Preparing a package for a server without internet)' {
        Update-LocalCache -Manifest $manifest -CacheRoot $cache -Requirements $req
        Should -Invoke Invoke-Download -Times 3 -Exactly
        foreach ($rel in 'python\3.14.10\python.zip', 'pip\26.2.2\pip.whl', 'winsw\2.12.0\WinSW-x64.exe') { Join-Path $cache $rel | Should -Exist }
        Should -Invoke Get-Wheelhouse -Times 1 -Exactly -ParameterFilter {
            $ForServer -and $Python -eq 'C:\tool\python.exe' -and $WheelDir -eq (Join-Path $cache 'wheels') -and
            $PipWheel -eq (Join-Path $cache 'pip\26.2.2\pip.whl') -and -not $Offline }
    }

    It 'downloads nothing when the PC cache is already filled (Cache on the PC already filled)' {
        Update-LocalCache -Manifest $manifest -CacheRoot $cache -Requirements $req
        Update-LocalCache -Manifest $manifest -CacheRoot $cache -Requirements $req
        Should -Invoke Invoke-Download -Times 3 -Exactly
    }

    It 'stops with the name of the file that failed and does not go on (Download fails on the PC)' {
        Mock Invoke-Download { throw 'The remote name could not be resolved' } -ParameterFilter { $Url -like '*github*' }
        { Update-LocalCache -Manifest $manifest -CacheRoot $cache -Requirements $req } | Should -Throw '*no package*WinSW-x64.exe*'
        Should -Invoke Get-Wheelhouse -Times 0 -Exactly
    }
}

Describe 'Get-PrerequisitePackageFile' {
    BeforeEach {
        $root = Join-Path $TestDrive ([guid]::NewGuid().ToString('n'))
        $cache = Join-Path $root 'cache'
        New-Item -ItemType Directory -Force -Path $root | Out-Null
        $req = Join-Path $root 'requirements.txt'
        Set-Content -LiteralPath $req -Value @("idna==3.20 \", '    --hash=sha256:aaaa', "pyyaml==6.0.3 \", '    --hash=sha256:bbbb')
        New-Item -ItemType Directory -Force -Path (Join-Path $cache 'wheels') | Out-Null
        foreach ($w in 'idna-3.20-py3-none-any.whl', 'PyYAML-6.0.3-cp314-cp314-win_amd64.whl', 'idna-3.10-py3-none-any.whl') {
            Set-Content -LiteralPath (Join-Path $cache "wheels\$w") -Value 'w'
        }
        $manifest = [pscustomobject]@{ downloads = @(
            [pscustomobject]@{ id = 'python'; version = '3.14.10'; file = 'python.zip' },
            [pscustomobject]@{ id = 'directx'; version = '9.29.1974'; file = 'dx.exe' },
            [pscustomobject]@{ id = 'winsw'; version = '2.12.0'; file = 'WinSW-x64.exe' }) }
    }

    It 'leaves out what the server cache already holds (Server already has part of them)' {
        $has = @('file:python\3.14.10\python.zip', 'file:directx\9.29.1974\dx.exe', 'wheel:idna-3.20-py3-none-any.whl')
        $files = Get-PrerequisitePackageFile -Manifest $manifest -CacheRoot $cache -Requirements $req -ServerHas $has
        @($files | ForEach-Object { $_.Entry }) | Should -Be @('prerequisites\winsw\2.12.0\WinSW-x64.exe', 'prerequisites\wheels\PyYAML-6.0.3-cp314-cp314-win_amd64.whl')
        ($files | Where-Object { $_.Entry -like '*WinSW*' }).Source | Should -Be (Join-Path $cache 'winsw\2.12.0\WinSW-x64.exe')
    }

    It 'sends every pinned file and only the locked wheels to an empty server' {
        $files = Get-PrerequisitePackageFile -Manifest $manifest -CacheRoot $cache -Requirements $req -ServerHas @()
        @($files).Count | Should -Be 5
        @($files | Where-Object { $_.Entry -like '*idna-3.10*' }) | Should -BeNullOrEmpty -Because 'that wheel is not in the lock'
    }
}
