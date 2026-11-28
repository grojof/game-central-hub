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
            'README.md', 'pyproject.toml', 'requirements-dev.txt', 'deploy.bat',
            'setup\setup-server.ps1', 'setup\deploy.ps1'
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
        $zip = New-DeployPackage -IncludeRedist $false -IncludeConfig $true -Version 'test' -OutputDir $out
        $entries = Get-ZipEntry $zip
        foreach ($rel in 'main.py', 'manage.py', 'run.py', 'requirements.txt', 'LICENSE', 'templates\base.html',
                         'static\js\app.js', 'core\config.py', 'setup\setup-server.ps1', 'setup\runtime-exclude.txt',
                         'DEPLOYED_VERSION.txt') {
            $entries | Should -Contain $rel
        }
        foreach ($folder in 'tests', 'openspec', '.agents', '.claude', 'analysis', 'docs', 'tools', '.venv', '.git', 'core\__pycache__') {
            @($entries | Where-Object { $_ -like "$folder\*" }) | Should -BeNullOrEmpty -Because "$folder is not needed on the server"
        }
        foreach ($file in 'README.md', 'pyproject.toml', 'requirements-dev.txt', 'deploy.bat') {
            $entries | Should -Not -Contain $file
        }
    }

    It 'leaves config.yaml out on an update and includes it on a first installation (Update without configuration)' {
        Get-ZipEntry (New-DeployPackage -IncludeRedist $false -IncludeConfig $false -Version 'u' -OutputDir $out) |
            Should -Not -Contain 'config.yaml'
        Get-ZipEntry (New-DeployPackage -IncludeRedist $false -IncludeConfig $true -Version 'f' -OutputDir $out) |
            Should -Contain 'config.yaml'
    }

    It 'writes the package into the given folder' {
        $zip = New-DeployPackage -IncludeRedist $false -IncludeConfig $false -Version 'v' -OutputDir $out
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

        $entries = Get-ZipEntry (New-DeployPackage -IncludeRedist $false -IncludeConfig $true -Version 'n' -OutputDir $out)
        Copy-Application -SourceRoot $ProjectRoot -TargetDir $app

        @($entries | Where-Object { $_ -like 'brand-new-dev-folder\*' }) | Should -BeNullOrEmpty
        Join-Path $app 'brand-new-dev-folder' | Should -Not -Exist
    }

    It 'installs exactly what the package carries, except setup and the version stamp' {
        $entries = Get-ZipEntry (New-DeployPackage -IncludeRedist $false -IncludeConfig $true -Version 'c' -OutputDir $out)
        Copy-Application -SourceRoot $ProjectRoot -TargetDir $app
        $packaged = @($entries | Where-Object { $_ -notlike 'setup\*' -and $_ -ne 'DEPLOYED_VERSION.txt' } | Sort-Object)
        $installed = @(Get-RelativeFile $app | Sort-Object)
        $installed | Should -Be $packaged
    }
}
