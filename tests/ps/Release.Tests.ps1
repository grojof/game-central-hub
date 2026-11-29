# Pester 5 tests: the package of a published version (spec panel-updates "A version is published
# from a tag", "The release package holds only the panel"; change panel-updates D2, task 1.2).
# build-release.ps1 is dot-sourced; each test builds from its own temporary project tree.

[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSUseCompatibleCommands', '',
    Justification = 'Pester 5 syntax; the 5.1 profile only knows the inbox Pester 3.4')]
[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSUseDeclaredVarsMoreThanAssignments', '',
    Justification = 'ProjectRoot is read by the build through dynamic scoping')]
param()

BeforeAll {
    $script:RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
    . (Join-Path $PSScriptRoot 'TestHelpers.ps1')
    Register-SideEffectBarrier
    . (Join-Path $script:RepoRoot 'setup\build-release.ps1')
    Add-Type -AssemblyName System.IO.Compression.FileSystem

    $script:Changelog = @'
# Changelog

## [Unreleased]

### Added

- Something not released yet.

## [1.2.0] - 2026-12-01

### Added

- The new thing.

### Fixed

- The old bug.

## [1.1.0] - 2026-11-01

- Older.

## [1.0.5] - 2026-10-01

[1.2.0]: https://github.com/grojof/game-central-hub/releases/tag/v1.2.0
'@

    function New-ReleaseTree([string]$Root, [string[]]$Extra = @()) {
        $files = @(
            'main.py', 'manage.py', 'run.py', 'requirements.txt', 'LICENSE', 'config.yaml', 'prerequisites.json',
            'templates\base.html', 'static\js\app.js', 'core\config.py', 'tests\test_x.py', 'openspec\config.yaml',
            'docs\d.md', '.github\workflows\ci.yml', 'tools\mock_server.py', 'README.md', 'pyproject.toml',
            'setup\setup-server.ps1', 'setup\update-panel.ps1', 'setup\prerequisites.ps1', 'setup\package.ps1'
        ) + $Extra
        foreach ($rel in $files) {
            $path = Join-Path $Root $rel
            New-Item -ItemType Directory -Force -Path (Split-Path $path) | Out-Null
            Set-Content -LiteralPath $path -Value $rel
        }
        Copy-Item -LiteralPath (Join-Path $script:RepoRoot 'setup\runtime-exclude.txt') -Destination (Join-Path $Root 'setup\runtime-exclude.txt')
        Set-Content -LiteralPath (Join-Path $Root 'CHANGELOG.md') -Value $script:Changelog -Encoding ASCII
    }

    function Get-ZipEntry([string]$ZipPath) {
        $zip = [System.IO.Compression.ZipFile]::OpenRead($ZipPath)
        try { return @($zip.Entries | Where-Object { $_.Name } | ForEach-Object { $_.FullName -replace '/', '\' }) }
        finally { $zip.Dispose() }
    }

    function Get-ZipText([string]$ZipPath, [string]$Entry) {
        $zip = [System.IO.Compression.ZipFile]::OpenRead($ZipPath)
        try {
            $reader = New-Object System.IO.StreamReader(($zip.Entries | Where-Object { $_.FullName -eq $Entry }).Open())
            try { return $reader.ReadToEnd() } finally { $reader.Dispose() }
        } finally { $zip.Dispose() }
    }
}

Describe 'build-release.ps1' {
    BeforeEach {
        Mock Write-Host { }
        $root = Join-Path $TestDrive ([guid]::NewGuid().ToString('n'))
        $ProjectRoot = Join-Path $root 'project'
        $out = Join-Path $root 'dist'
    }

    It 'builds game-central-hub-X.Y.Z.zip with VERSION and setup, without configuration or development files (Publish a version)' {
        New-ReleaseTree $ProjectRoot
        $build = Invoke-ReleaseBuild -Version '1.2.0' -OutputDir $out
        Split-Path $build.Zip -Leaf | Should -Be 'game-central-hub-1.2.0.zip'
        $entries = Get-ZipEntry $build.Zip
        foreach ($rel in 'VERSION', 'main.py', 'setup\setup-server.ps1', 'setup\update-panel.ps1', 'setup\package.ps1',
                         'setup\runtime-exclude.txt', 'prerequisites.json', 'LICENSE') {
            $entries | Should -Contain $rel
        }
        (Get-ZipText $build.Zip 'VERSION').Trim() | Should -Be '1.2.0'
        $entries | Should -Not -Contain 'DEPLOYED_VERSION.txt'
        $entries | Should -Not -Contain 'config.yaml'
        $entries | Should -Not -Contain 'CHANGELOG.md'
        foreach ($folder in 'tests', 'openspec', 'docs', '.github', 'tools') {
            @($entries | Where-Object { $_ -like "$folder\*" }) | Should -BeNullOrEmpty -Because "$folder is not part of the panel"
        }
    }

    It 'uses the CHANGELOG section of that version as the notes, up to the next version' {
        New-ReleaseTree $ProjectRoot
        $notes = Get-Content -LiteralPath (Invoke-ReleaseBuild -Version '1.2.0' -OutputDir $out).Notes -Raw
        $notes | Should -Match 'The new thing'
        $notes | Should -Match 'The old bug'
        $notes | Should -Not -Match 'Older'
        $notes | Should -Not -Match 'not released yet'
        $notes | Should -Not -Match '## \['
    }

    It 'keeps the CHANGELOG text as written, UTF-8 without a byte order mark (arrows, accents)' {
        New-ReleaseTree $ProjectRoot
        $path = Join-Path $ProjectRoot 'CHANGELOG.md'
        $text = "## [2.0.0] - 2026-12-01`n`n- In **System " + [char]0x2192 + " Updates**: espa" + [char]0x00F1 + "ol.`n"
        [IO.File]::WriteAllText($path, $text, (New-Object System.Text.UTF8Encoding($false)))
        $section = Get-ChangelogSection -Path $path -Version '2.0.0'
        $section | Should -BeExactly ("- In **System " + [char]0x2192 + " Updates**: espa" + [char]0x00F1 + "ol.")
        $notes = [IO.File]::ReadAllText((Invoke-ReleaseBuild -Version '2.0.0' -OutputDir $out).Notes, [Text.Encoding]::UTF8)
        $notes | Should -Match ([string][char]0x2192)
    }

    It 'stops at the link references after the last section' {
        New-ReleaseTree $ProjectRoot
        { Get-ChangelogSection -Path (Join-Path $ProjectRoot 'CHANGELOG.md') -Version '1.0.5' } |
            Should -Throw '*1.0.5*empty*'
    }

    It 'fails when the CHANGELOG has no section for the version (Version missing from the CHANGELOG)' {
        New-ReleaseTree $ProjectRoot
        { Invoke-ReleaseBuild -Version '1.2.1' -OutputDir $out } | Should -Throw '*CHANGELOG*1.2.1*'
        Test-Path (Join-Path $out 'game-central-hub-1.2.1.zip') | Should -BeFalse
    }

    It 'fails on a version that is not X.Y.Z' -TestCases @(@{ V = '1.2' }, @{ V = 'v1.2.0' }, @{ V = '1.2.0-beta' }, @{ V = '' }) {
        New-ReleaseTree $ProjectRoot
        { Invoke-ReleaseBuild -Version $V -OutputDir $out } | Should -Throw '*X.Y.Z*'
    }

    It 'fails when a third-party binary would go in the package (Nothing that is not part of the panel)' -TestCases @(
        @{ F = 'static\helper.exe' }, @{ F = 'core\native.dll' }, @{ F = 'setup\vc_redist.msi' }, @{ F = 'core\x.cab' },
        @{ F = 'wheels\a-1.0-py3-none-any.whl' }) {
        New-ReleaseTree $ProjectRoot -Extra @($F)
        { Invoke-ReleaseBuild -Version '1.2.0' -OutputDir $out } | Should -Throw "*$(Split-Path $F -Leaf)*"
        Test-Path (Join-Path $out 'game-central-hub-1.2.0.zip') | Should -BeFalse
    }
}

Describe 'New-DeployPackage keeps its deploy mode' {
    It 'still writes DEPLOYED_VERSION.txt and its own name without -Release' {
        Mock Write-Host { }
        $root = Join-Path $TestDrive ([guid]::NewGuid().ToString('n'))
        $ProjectRoot = Join-Path $root 'project'
        New-ReleaseTree $ProjectRoot
        $zip = New-DeployPackage -IncludeConfig $false -Version 'stamp' -OutputDir $TestDrive
        $entries = Get-ZipEntry $zip
        $entries | Should -Contain 'DEPLOYED_VERSION.txt'
        $entries | Should -Not -Contain 'VERSION'
        Split-Path $zip -Leaf | Should -BeLike 'gamehub_deploy_*.zip'
    }
}
