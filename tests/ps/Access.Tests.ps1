# Pester 5 tests for the installation folder permissions of setup\setup-server.ps1 (spec
# panel-installer "Only administrators can change the installation"; design D8). icacls runs through
# Invoke-AclTool, which every test mocks; the real permissions are checked by installer-e2e.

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

    function New-Security([string[]]$Sids, [bool]$Protected = $true, [string]$Rights = 'FullControl') {
        $security = New-Object System.Security.AccessControl.DirectorySecurity
        $security.SetAccessRuleProtection($Protected, $false)
        foreach ($sid in $Sids) {
            $rule = New-Object System.Security.AccessControl.FileSystemAccessRule(
                (New-Object System.Security.Principal.SecurityIdentifier($sid)), $Rights,
                'ContainerInherit, ObjectInherit', 'None', 'Allow')
            $security.AddAccessRule($rule)
        }
        return $security
    }
}

Describe 'Assert-DedicatedInstallRoot' {
    It 'refuses <Path> before changing anything (Installation folder that is not dedicated to the panel)' -ForEach @(
        @{ Path = 'C:\' }, @{ Path = 'D:\' }, @{ Path = $env:WINDIR }, @{ Path = (Join-Path $env:WINDIR 'gamehub') },
        @{ Path = $env:ProgramFiles }, @{ Path = (Join-Path $env:ProgramFiles 'GameHub') }, @{ Path = ${env:ProgramFiles(x86)} },
        @{ Path = $env:ProgramData }, @{ Path = (Join-Path $env:ProgramData 'gamehub') },
        @{ Path = (Join-Path $env:SystemDrive 'Users') }, @{ Path = (Join-Path $env:SystemDrive 'Users\admin\gamehub') }
    ) {
        { Assert-DedicatedInstallRoot -Path $Path } | Should -Throw '*folder of its own*'
    }

    It 'accepts a folder of its own: <Path>' -ForEach @(@{ Path = 'C:\gamehub' }, @{ Path = 'D:\servers\gamehub' }, @{ Path = 'C:\gamehub-dev\' }) {
        { Assert-DedicatedInstallRoot -Path $Path } | Should -Not -Throw
    }
}

Describe 'Set-InstallRootAccess' {
    BeforeEach {
        Mock Write-Host { }
        $root = Join-Path $TestDrive ([guid]::NewGuid().ToString('n'))
        New-Item -ItemType Directory -Force -Path $root | Out-Null
        Mock Invoke-AclTool { 0 }
    }

    It 'does nothing when only Administrators and SYSTEM have access, protected' {
        Mock Get-Acl { New-Security @('S-1-5-32-544', 'S-1-5-18') }
        Set-InstallRootAccess -Path $root
        Should -Invoke Invoke-AclTool -Times 0 -Exactly
    }

    It 'sets them when the folder inherits from its parent (Existing installation with inherited permissions)' {
        Mock Get-Acl { New-Security @('S-1-5-32-544', 'S-1-5-18', 'S-1-5-11') -Protected $false }
        Set-InstallRootAccess -Path $root
        Should -Invoke Invoke-AclTool -Times 1 -Exactly -ParameterFilter {
            ($Arguments -join ' ') -eq "$root /inheritance:r /grant:r *S-1-5-32-544:(OI)(CI)F *S-1-5-18:(OI)(CI)F" }
        Should -Invoke Invoke-AclTool -Times 1 -Exactly -ParameterFilter {
            ($Arguments -join ' ') -eq "$root /setowner *S-1-5-32-544 /T /C /Q" }
        Should -Invoke Invoke-AclTool -Times 1 -Exactly -ParameterFilter {
            ($Arguments -join ' ') -eq "$(Join-Path $root '*') /reset /T /C /Q" }
    }

    It 'sets them when another group still has access, even if protected' {
        Mock Get-Acl { New-Security @('S-1-5-32-544', 'S-1-5-18', 'S-1-5-32-545') }
        Set-InstallRootAccess -Path $root
        Should -Invoke Invoke-AclTool -Times 3 -Exactly
    }

    It 'sets them when the two groups do not have full control' {
        Mock Get-Acl { New-Security @('S-1-5-32-544', 'S-1-5-18') -Rights 'ReadAndExecute' }
        Set-InstallRootAccess -Path $root
        Should -Invoke Invoke-AclTool -Times 3 -Exactly
    }

    It 'names groups by SID, never by name (Windows in another language)' {
        Mock Get-Acl { New-Security @('S-1-5-11') -Protected $false }
        Set-InstallRootAccess -Path $root
        # Every principal icacls is given (grant and owner) is a well-known SID.
        Should -Invoke Invoke-AclTool -Times 0 -Exactly -ParameterFilter {
            @($Arguments | Where-Object { $_ -like '*:(OI)(CI)F' -and $_ -notmatch '^\*S-1-5-(32-544|18):' }).Count -gt 0 }
        Should -Invoke Invoke-AclTool -Times 1 -Exactly -ParameterFilter {
            $Arguments -contains '/setowner' -and $Arguments[[array]::IndexOf($Arguments, '/setowner') + 1] -eq '*S-1-5-32-544' }
    }

    It 'stops when the folder permissions cannot be set' {
        Mock Get-Acl { New-Security @('S-1-5-11') -Protected $false }
        Mock Invoke-AclTool { 5 } -ParameterFilter { $Arguments -contains '/inheritance:r' }
        { Set-InstallRootAccess -Path $root } | Should -Throw "*$root*5*"
    }

    It 'only warns when some files inside cannot be reset' {
        Mock Get-Acl { New-Security @('S-1-5-11') -Protected $false }
        Mock Invoke-AclTool { 1 } -ParameterFilter { $Arguments -contains '/reset' }
        $script:warnings = @()
        Mock Write-Warn { $script:warnings += $Message }
        { Set-InstallRootAccess -Path $root } | Should -Not -Throw
        ($script:warnings -join ' ') | Should -BeLike '*could not*'
    }
}
