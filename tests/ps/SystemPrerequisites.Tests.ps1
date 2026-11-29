# Pester 5 tests for the system prerequisites of setup\setup-server.ps1: Visual C++ by version and
# DirectX without copying OS files (spec panel-installer "Visual C++ runtime by version", "Game DLLs
# are checked, never copied"; design D5, D6). The registry, Start-Process and System32 are faked.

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

    function Set-VcRegistryMock([string]$Version) {
        # $null: no runtime installed; otherwise the x64 key with Installed = 1 and the version parts.
        if (-not $Version) {
            Mock Get-ItemProperty { $null } -ParameterFilter { "$LiteralPath" -like '*VC\Runtimes*' }
            return
        }
        $v = [version]$Version
        $script:vcKey = [pscustomobject]@{ Installed = 1; Version = "v$Version"; Major = $v.Major; Minor = $v.Minor; Bld = $v.Build; Rbld = $v.Revision }
        Mock Get-ItemProperty { $script:vcKey } -ParameterFilter { "$LiteralPath" -like '*VC\Runtimes\X64' }
        Mock Get-ItemProperty { $null } -ParameterFilter { "$LiteralPath" -like '*WOW6432Node*' }
    }
}

Describe 'Get-VcRuntimeVersion and Test-VcRuntimeNeeded' {
    It 'reads the installed version from the registry' {
        Set-VcRegistryMock '14.51.36247.0'
        Get-VcRuntimeVersion | Should -Be ([version]'14.51.36247.0')
    }

    It 'needs the pinned version when <Case> (<Installed>)' -ForEach @(
        @{ Case = 'none is installed'; Installed = $null; Needed = $true }
        @{ Case = 'an older one is installed (Older version installed)'; Installed = '14.44.35211.0'; Needed = $true }
        @{ Case = 'the same one is installed (Same or newer version installed)'; Installed = '14.52.37029.0'; Needed = $false }
        @{ Case = 'a newer one is installed (Same or newer version installed)'; Installed = '14.60.1.0'; Needed = $false }
    ) {
        Set-VcRegistryMock $Installed
        Test-VcRuntimeNeeded -Minimum '14.52.37029.0' | Should -Be $Needed
    }

    It 'ignores a key that says the runtime is not installed' {
        $script:vcKey = [pscustomobject]@{ Installed = 0; Major = 14; Minor = 60; Bld = 1; Rbld = 0 }
        Mock Get-ItemProperty { $script:vcKey } -ParameterFilter { "$LiteralPath" -like '*VC\Runtimes*' }
        Get-VcRuntimeVersion | Should -BeNullOrEmpty
    }
}

Describe 'Install-VcRuntime' {
    BeforeEach {
        Mock Write-Host { }
        $installer = 'C:\gamehub\cache\vc_redist\14.52.37029.0\VC_redist.x64.exe'
    }

    It 'runs the verified installer silently and reports success for exit code 0' {
        Mock Start-Process { [pscustomobject]@{ ExitCode = 0 } }
        (Install-VcRuntime -Installer $installer).RestartNeeded | Should -BeFalse
        Should -Invoke Start-Process -Times 1 -Exactly -ParameterFilter {
            $FilePath -eq $installer -and "$ArgumentList" -eq '/install /quiet /norestart' -and $Wait }
    }

    It 'records that Windows must restart for exit code <Code> (Restart requested)' -ForEach @(@{ Code = 3010 }, @{ Code = 1641 }) {
        Mock Start-Process { [pscustomobject]@{ ExitCode = $Code } }
        (Install-VcRuntime -Installer $installer).RestartNeeded | Should -BeTrue
    }

    It 'counts a newer installed version as present (exit code 1638)' {
        Mock Start-Process { [pscustomobject]@{ ExitCode = 1638 } }
        $result = Install-VcRuntime -Installer $installer
        $result.RestartNeeded | Should -BeFalse
        $result.Failed | Should -BeFalse
    }

    It 'warns with the exit code and goes on for any other code (Visual C++ installer fails)' {
        Mock Start-Process { [pscustomobject]@{ ExitCode = 1603 } }
        $script:warnings = @()
        Mock Write-Warn { $script:warnings += $Message }
        $result = Install-VcRuntime -Installer $installer
        $result.Failed | Should -BeTrue
        ($script:warnings -join ' ') | Should -BeLike '*1603*games may not start*'
    }
}

Describe 'Write-GamePrerequisiteReport' {
    BeforeEach {
        Mock Write-Host { }
        $script:warnings = @()
        Mock Write-Warn { $script:warnings += $Message }
        Mock Remove-Item { }
        Mock Copy-Item { }
    }

    It 'runs manage.py prerequisites with the private runtime and returns its lines (dsound.dll missing on Server Core)' {
        Mock Invoke-Python { [pscustomobject]@{ ExitCode = 0; Lines = @(
            '[ok] Microsoft Visual C++ Redistributable (x64)',
            '[missing] DirectSound (dsound.dll): Missing: dsound.dll Needed by: Windrose. This edition of Windows does not include dsound.dll.') } }
        $lines = Write-GamePrerequisiteReport -Python 'C:\gamehub\python\python.exe' -AppDir 'C:\gamehub\app'
        Should -Invoke Invoke-Python -Times 1 -Exactly -ParameterFilter {
            $Exe -eq 'C:\gamehub\python\python.exe' -and ($Arguments -join ' ') -eq 'C:\gamehub\app\manage.py prerequisites' }
        ($lines -join "`n") | Should -BeLike '*Windrose*'
        $script:warnings | Should -BeNullOrEmpty
    }

    It 'says to open the System page when the report cannot be made, without failing' {
        Mock Invoke-Python { [pscustomobject]@{ ExitCode = 1; Lines = @('ERROR: boom') } }
        { Write-GamePrerequisiteReport -Python 'C:\gamehub\python\python.exe' -AppDir 'C:\gamehub\app' } | Should -Not -Throw
        ($script:warnings -join ' ') | Should -BeLike '*System page*'
    }

    It 'never removes or copies a system file (Copy left by an earlier installer)' {
        Mock Invoke-Python { [pscustomobject]@{ ExitCode = 0; Lines = @('[ok] DirectSound (dsound.dll)') } }
        Write-GamePrerequisiteReport -Python 'C:\gamehub\python\python.exe' -AppDir 'C:\gamehub\app' | Out-Null
        Should -Invoke Remove-Item -Times 0 -Exactly
        Should -Invoke Copy-Item -Times 0 -Exactly
    }
}

Describe 'Import-InstalledWinSW' {
    BeforeEach {
        Mock Write-Host { }
        $root = Join-Path $TestDrive ([guid]::NewGuid().ToString('n'))
        $tools = Join-Path $root 'tools'
        $cache = Join-Path $root 'cache'
        New-Item -ItemType Directory -Force -Path $tools | Out-Null
        [System.IO.File]::WriteAllBytes((Join-Path $tools 'WinSW.exe'), [System.Text.Encoding]::ASCII.GetBytes('pinned winsw'))
        $sha = (Get-FileHash -LiteralPath (Join-Path $tools 'WinSW.exe') -Algorithm SHA256).Hash.ToLowerInvariant()
        $entry = [pscustomobject]@{ id = 'winsw'; name = 'WinSW'; version = '2.12.0'; file = 'WinSW-x64.exe'
                                    url = 'https://github.com/winsw/winsw/releases/download/v2.12.0/WinSW-x64.exe'; sha256 = $sha }
        $ServiceName = 'gamehub_pester'
        Mock Invoke-Download { throw 'no download expected' }
    }

    It 'fills the cache from a matching copy already on the server, so nothing is downloaded (Wrapper already correct)' {
        Import-InstalledWinSW -Entry $entry -CacheRoot $cache -ToolsDir $tools
        Get-Prerequisite -Entry $entry -CacheRoot $cache | Should -BeExactly (Join-Path $cache 'winsw\2.12.0\WinSW-x64.exe')
        Should -Invoke Invoke-Download -Times 0 -Exactly
    }

    It 'ignores copies that do not match the pinned hash (Old or unknown wrapper on the server)' {
        [System.IO.File]::WriteAllBytes((Join-Path $tools 'WinSW.exe'), [System.Text.Encoding]::ASCII.GetBytes('old winsw'))
        [System.IO.File]::WriteAllBytes((Join-Path $tools 'gamehub_pester.exe'), [System.Text.Encoding]::ASCII.GetBytes('unknown'))
        Import-InstalledWinSW -Entry $entry -CacheRoot $cache -ToolsDir $tools
        Join-Path $cache 'winsw\2.12.0\WinSW-x64.exe' | Should -Not -Exist
    }

    It 'replaces a service executable that does not match with the verified copy (Old or unknown wrapper on the server)' {
        $InstallRoot = $root
        $AppDir = Join-Path $root 'app'
        [System.IO.File]::WriteAllBytes((Join-Path $tools 'gamehub_pester.exe'), [System.Text.Encoding]::ASCII.GetBytes('unknown'))
        Mock Get-Service { $null }
        Mock Invoke-ServiceWrapper { 0 }
        Install-Service -WinSWExe (Join-Path $tools 'WinSW.exe') -Port 8080 | Out-Null
        (Get-FileHash -LiteralPath (Join-Path $tools 'gamehub_pester.exe') -Algorithm SHA256).Hash.ToLowerInvariant() | Should -BeExactly $sha
    }
}

Describe 'DirectX' {
    BeforeEach {
        Mock Write-Host { }
        $script:SystemDir = Join-Path $TestDrive ([guid]::NewGuid().ToString('n'))
        New-Item -ItemType Directory -Force -Path $script:SystemDir | Out-Null
        $package = 'C:\gamehub\cache\directx\9.29.1974\directx_Jun2010_redist.exe'
        Mock Start-Process { [pscustomobject]@{ ExitCode = 0 } }
        Mock Copy-Item { }
    }

    It 'is not needed when its DLLs are present' {
        foreach ($dll in 'd3dx9_43.dll', 'xinput1_3.dll') { Set-Content -LiteralPath (Join-Path $script:SystemDir $dll) -Value 'x' }
        Test-DirectXNeeded | Should -BeFalse
    }

    It 'is needed when one of its DLLs is missing' {
        Set-Content -LiteralPath (Join-Path $script:SystemDir 'd3dx9_43.dll') -Value 'x'
        Test-DirectXNeeded | Should -BeTrue
    }

    It 'extracts the pinned offline package and runs its setup silently' {
        Install-DirectX -Package $package
        Should -Invoke Start-Process -Times 1 -Exactly -ParameterFilter { $FilePath -eq $package -and "$ArgumentList" -like '/Q /T:*' }
        Should -Invoke Start-Process -Times 1 -Exactly -ParameterFilter { $FilePath -like '*\DXSETUP.exe' -and "$ArgumentList" -eq '/silent' }
    }

    It 'never copies a file into the Windows folder, even when a DLL is still missing (dsound.dll missing on Server Core)' {
        Install-DirectX -Package $package
        Should -Invoke Copy-Item -Times 0 -Exactly
    }
}
