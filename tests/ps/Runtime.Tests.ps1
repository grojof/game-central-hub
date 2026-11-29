# Pester 5 tests for the private Python runtime of setup\setup-server.ps1 (spec panel-installer
# "Private Python runtime", "The runtime matches the pinned Python and lock"; design D4).
# python/pip calls go through Invoke-Python, which the tests mock; folders live under $TestDrive.

[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSUseCompatibleCommands', '',
    Justification = 'Pester 5 syntax; the 5.1 profile only knows the inbox Pester 3.4')]
[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSUseDeclaredVarsMoreThanAssignments', '',
    Justification = 'Variables are set in BeforeEach and read by the tests through Pester scoping')]
param()

BeforeAll {
    $script:RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
    . (Join-Path $PSScriptRoot 'TestHelpers.ps1')
    Register-SideEffectBarrier
    . (Join-Path $script:RepoRoot 'setup\setup-server.ps1')
    Add-Type -AssemblyName System.IO.Compression.FileSystem

    function Set-AsciiFile([string]$Path, [string]$Text) {
        New-Item -ItemType Directory -Force -Path (Split-Path $Path) | Out-Null
        [System.IO.File]::WriteAllBytes($Path, [System.Text.Encoding]::ASCII.GetBytes($Text))
    }

    function New-FakeEmbeddableZip([string]$Path) {
        # The layout of python-3.14.10-embed-amd64.zip, with placeholder contents.
        $src = Join-Path $TestDrive ([guid]::NewGuid().ToString('n'))
        Set-AsciiFile -Path (Join-Path $src 'python.exe') -Text 'exe'
        Set-AsciiFile -Path (Join-Path $src 'python314.zip') -Text 'stdlib'
        Set-AsciiFile -Path (Join-Path $src 'python314._pth') -Text "python314.zip`r`n.`r`n`r`n# Uncomment to run site.main() automatically`r`n#import site`r`n"
        [System.IO.Compression.ZipFile]::CreateFromDirectory($src, $Path)
    }

    function New-RuntimeFixture {
        $root = Join-Path $TestDrive ([guid]::NewGuid().ToString('n'))
        $fixture = [pscustomobject]@{
            Root = $root; App = (Join-Path $root 'app'); Runtime = (Join-Path $root 'python')
            New = (Join-Path $root 'python.new'); Old = (Join-Path $root 'python.old')
            Zip = (Join-Path $root 'cache\python\3.14.10\python-3.14.10-embed-amd64.zip')
            Pip = (Join-Path $root 'cache\pip\26.2.2\pip-26.2.2-py3-none-any.whl')
            Wheels = (Join-Path $root 'cache\wheels'); Requirements = (Join-Path $root 'app\requirements.txt')
        }
        New-Item -ItemType Directory -Force -Path (Split-Path $fixture.Zip), $fixture.Wheels | Out-Null
        New-FakeEmbeddableZip -Path $fixture.Zip
        Set-AsciiFile -Path $fixture.Requirements -Text "fastapi==0.136.1 \`n    --hash=sha256:aaaa`nPyYAML==6.0.3 \`n    --hash=sha256:bbbb`n"
        return $fixture
    }

    function Get-PythonEntry([string]$Zip) {
        [pscustomobject]@{ id = 'python'; name = 'Python'; version = '3.14.10'; file = 'python-3.14.10-embed-amd64.zip'
                           sha256 = (Get-FileHash -LiteralPath $Zip -Algorithm SHA256).Hash.ToLowerInvariant() }
    }

    function Set-WorkingPipMock {
        # pip install --target: creates the packages; pip list: the locked set; python -c: imports fine.
        Mock Invoke-Python {
            $target = $Arguments[[array]::IndexOf($Arguments, '--target') + 1]
            New-Item -ItemType Directory -Force -Path (Join-Path $target 'fastapi') | Out-Null
            [pscustomobject]@{ ExitCode = 0; Lines = @('Successfully installed fastapi-0.136.1 PyYAML-6.0.3') }
        } -ParameterFilter { $Arguments -contains 'install' }
        Mock Invoke-Python {
            [pscustomobject]@{ ExitCode = 0; Lines = @('[{"name": "fastapi", "version": "0.136.1"}, {"name": "PyYAML", "version": "6.0.3"}]') }
        } -ParameterFilter { $Arguments -contains 'list' }
        Mock Invoke-Python { [pscustomobject]@{ ExitCode = 0; Lines = @() } } -ParameterFilter { $Arguments[0] -eq '-c' }
    }
}

Describe 'Expand-PythonRuntime' {
    It 'extracts the embeddable ZIP and writes the exact module search path, without import site' {
        $f = New-RuntimeFixture
        Expand-PythonRuntime -Zip $f.Zip -Destination $f.New -AppDir $f.App
        Join-Path $f.New 'python.exe' | Should -Exist
        $pth = [System.IO.File]::ReadAllText((Join-Path $f.New 'python314._pth'))
        $pth | Should -BeExactly ("python314.zip`r`n.`r`nLib\site-packages`r`n" + $f.App + "`r`n")
    }

    It 'leaves the application folder out of a tool runtime' {
        $f = New-RuntimeFixture
        Expand-PythonRuntime -Zip $f.Zip -Destination $f.New
        [System.IO.File]::ReadAllText((Join-Path $f.New 'python314._pth')) | Should -BeExactly "python314.zip`r`n.`r`nLib\site-packages`r`n"
    }
}

Describe 'Get-RuntimeState' {
    BeforeEach {
        Mock Write-Host { }
        $f = New-RuntimeFixture
        $entry = Get-PythonEntry $f.Zip
        Expand-PythonRuntime -Zip $f.Zip -Destination $f.Runtime -AppDir $f.App
        Write-RuntimeRecord -RuntimeDir $f.Runtime -PythonEntry $entry -Requirements $f.Requirements -AppDir $f.App
    }

    It 'reuses a runtime built from the pinned Python and the current lock (Nothing changed)' {
        (Get-RuntimeState -RuntimeDir $f.Runtime -PythonEntry $entry -Requirements $f.Requirements -AppDir $f.App).Ok | Should -BeTrue
    }

    It 'rebuilds when the lock changed (Lock changed)' {
        Add-Content -LiteralPath $f.Requirements -Value "idna==3.20 \`n    --hash=sha256:cccc"
        $state = Get-RuntimeState -RuntimeDir $f.Runtime -PythonEntry $entry -Requirements $f.Requirements -AppDir $f.App
        $state.Ok | Should -BeFalse
        $state.Reason | Should -BeLike '*lock*'
    }

    It 'rebuilds when the pinned Python changed' {
        $other = $entry.PSObject.Copy(); $other.sha256 = 'f' * 64
        (Get-RuntimeState -RuntimeDir $f.Runtime -PythonEntry $other -Requirements $f.Requirements -AppDir $f.App).Reason | Should -BeLike '*Python*'
    }

    It 'rebuilds when it was built for another application folder' {
        (Get-RuntimeState -RuntimeDir $f.Runtime -PythonEntry $entry -Requirements $f.Requirements -AppDir 'D:\other\app').Reason | Should -BeLike '*application folder*'
    }

    It 'rebuilds when <What> is missing (Damaged runtime)' -ForEach @(
        @{ What = 'python.exe'; File = 'python.exe' }
        @{ What = 'the build record'; File = 'runtime.json' }
        @{ What = 'python314._pth'; File = 'python314._pth' }
    ) {
        Remove-Item -LiteralPath (Join-Path $f.Runtime $File)
        $state = Get-RuntimeState -RuntimeDir $f.Runtime -PythonEntry $entry -Requirements $f.Requirements -AppDir $f.App
        $state.Ok | Should -BeFalse
        $state.Reason | Should -BeLike "*$What*"
    }

    It 'says there is none yet' {
        (Get-RuntimeState -RuntimeDir (Join-Path $TestDrive 'none') -PythonEntry $entry -Requirements $f.Requirements -AppDir $f.App).Ok | Should -BeFalse
    }
}

Describe 'New-PythonRuntime' {
    BeforeEach {
        Mock Write-Host { }
        $f = New-RuntimeFixture
        $entry = Get-PythonEntry $f.Zip
        $build = @{ InstallRoot = $f.Root; PythonZip = $f.Zip; PipWheel = $f.Pip; WheelDir = $f.Wheels
                   Requirements = $f.Requirements; AppDir = $f.App; PythonEntry = $entry }
        Set-WorkingPipMock
    }

    It 'builds next to the current runtime and records what it was built from (Intact locked set)' {
        Set-AsciiFile -Path (Join-Path $f.Runtime 'python.exe') -Text 'current'
        New-PythonRuntime @build | Should -BeExactly $f.New
        Should -Invoke Invoke-Python -Times 1 -Exactly -ParameterFilter {
            $Exe -eq (Join-Path $f.New 'python.exe') -and $Arguments[0] -eq (Join-Path $f.Pip 'pip') -and
            $Arguments -contains '--no-index' -and $Arguments -contains '--require-hashes' -and
            $Arguments -contains '--only-binary=:all:' -and ($Arguments -join ' ') -like "*--find-links $($f.Wheels)*" -and
            ($Arguments -join ' ') -like "*--target $(Join-Path $f.New 'Lib\site-packages')*" -and
            ($Arguments -join ' ') -like "*-r $($f.Requirements)" }
        (Get-RuntimeState -RuntimeDir $f.New -PythonEntry $entry -Requirements $f.Requirements -AppDir $f.App).Ok | Should -BeTrue
        Get-Content -LiteralPath (Join-Path $f.Runtime 'python.exe') -Raw | Should -BeExactly 'current'
    }

    It 'deletes a leftover python.new first' {
        Set-AsciiFile -Path (Join-Path $f.New 'stale.txt') -Text 'old attempt'
        New-PythonRuntime @build | Out-Null
        Join-Path $f.New 'stale.txt' | Should -Not -Exist
    }

    It 'names the package and leaves the current runtime when pip fails (Building the new runtime fails)' {
        Set-AsciiFile -Path (Join-Path $f.Runtime 'python.exe') -Text 'current'
        $lines = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'fixtures\pip-hash-mismatch.txt')
        Mock Invoke-Python { [pscustomobject]@{ ExitCode = 1; Lines = $lines } } -ParameterFilter { $Arguments -contains 'install' }
        { New-PythonRuntime @build } | Should -Throw '*idna==3.20*hash*'
        $f.New | Should -Not -Exist
        Get-Content -LiteralPath (Join-Path $f.Runtime 'python.exe') -Raw | Should -BeExactly 'current'
    }

    It 'refuses a runtime that does not hold exactly the locked set' {
        Mock Invoke-Python {
            [pscustomobject]@{ ExitCode = 0; Lines = @('[{"name": "fastapi", "version": "0.136.1"}, {"name": "six", "version": "1.17.0"}]') }
        } -ParameterFilter { $Arguments -contains 'list' }
        { New-PythonRuntime @build } | Should -Throw '*PyYAML==6.0.3*six==1.17.0*'
        $f.New | Should -Not -Exist
    }

    It 'refuses a runtime that cannot import the panel dependencies' {
        Mock Invoke-Python { [pscustomobject]@{ ExitCode = 1; Lines = @("ModuleNotFoundError: No module named 'yaml'") } } -ParameterFilter { $Arguments[0] -eq '-c' }
        { New-PythonRuntime @build } | Should -Throw "*import*No module named 'yaml'*"
        $f.New | Should -Not -Exist
    }
}

Describe 'Switch-PythonRuntime and Restore-PythonRuntime' {
    BeforeEach {
        $f = New-RuntimeFixture
        Set-AsciiFile -Path (Join-Path $f.Runtime 'python.exe') -Text 'current'
        Set-AsciiFile -Path (Join-Path $f.New 'python.exe') -Text 'new'
    }

    It 'puts the new runtime in place and keeps the current one aside' {
        Switch-PythonRuntime -InstallRoot $f.Root
        Get-Content -LiteralPath (Join-Path $f.Runtime 'python.exe') -Raw | Should -BeExactly 'new'
        Get-Content -LiteralPath (Join-Path $f.Old 'python.exe') -Raw | Should -BeExactly 'current'
        $f.New | Should -Not -Exist
    }

    It 'puts the previous runtime back after a later failure (Failure after stopping the service)' {
        Switch-PythonRuntime -InstallRoot $f.Root
        Restore-PythonRuntime -InstallRoot $f.Root
        Get-Content -LiteralPath (Join-Path $f.Runtime 'python.exe') -Raw | Should -BeExactly 'current'
        $f.Old | Should -Not -Exist
    }

    It 'keeps the new runtime when there was none before (first update from the venv layout)' {
        Remove-Item -LiteralPath $f.Runtime -Recurse
        Switch-PythonRuntime -InstallRoot $f.Root
        Restore-PythonRuntime -InstallRoot $f.Root
        Get-Content -LiteralPath (Join-Path $f.Runtime 'python.exe') -Raw | Should -BeExactly 'new'
    }

    It 'does nothing when the runtime was reused' {
        Remove-Item -LiteralPath $f.New -Recurse
        Switch-PythonRuntime -InstallRoot $f.Root
        Get-Content -LiteralPath (Join-Path $f.Runtime 'python.exe') -Raw | Should -BeExactly 'current'
        $f.Old | Should -Not -Exist
    }

    It 'removes the previous runtime once the installation succeeded' {
        Switch-PythonRuntime -InstallRoot $f.Root
        Complete-PythonRuntime -InstallRoot $f.Root
        $f.Old | Should -Not -Exist
        Join-Path $f.Runtime 'python.exe' | Should -Exist
    }
}
