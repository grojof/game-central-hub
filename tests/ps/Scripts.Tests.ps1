# Pester 5 tests: the setup scripts can be dot-sourced (to test their functions) without running
# their main program (design D5). Every command with side effects is mocked to throw, so even a
# script without the guard cannot elevate, prompt, connect, install or touch services here.

[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSUseCompatibleCommands', '',
    Justification = 'Pester 5 syntax; the 5.1 profile only knows the inbox Pester 3.4')]
param()

BeforeAll {
    $script:RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path

    $script:SideEffectCommands = @(
        'Start-Process', 'Read-Host', 'New-PSSession', 'Invoke-Command', 'Stop-Service', 'Start-Service',
        'Install-WindowsFeature', 'Get-WindowsFeature', 'Add-WindowsCapability', 'New-NetFirewallRule',
        'Invoke-WebRequest'
    )

    function Register-SideEffectMock {
        foreach ($name in $script:SideEffectCommands) {
            if (-not (Get-Command $name -ErrorAction SilentlyContinue)) {
                # Server-only cmdlets (e.g. Install-WindowsFeature) do not exist on a Windows client;
                # Pester can only mock existing commands, so provide a stub first.
                Set-Item -Path "function:global:$name" -Value ([scriptblock]::Create("throw 'main program ran: $name'"))
            }
            Mock $name ([scriptblock]::Create("throw 'main program ran: $name'"))
        }
    }
}

Describe 'deploy.ps1 can be loaded without running its main program' {
    BeforeAll {
        Register-SideEffectMock
        . (Join-Path $script:RepoRoot 'setup\deploy.ps1')
    }

    It 'defines its functions' {
        foreach ($name in 'Invoke-OnTarget', 'Join-RemotePath', 'Get-UserCandidate', 'Invoke-Manage', 'New-DeployPackage') {
            Get-Command $name -CommandType Function -ErrorAction SilentlyContinue | Should -Not -BeNullOrEmpty -Because "$name must be defined"
        }
    }

    It 'did not prompt, elevate or connect' {
        Should -Invoke Read-Host -Times 0 -Exactly -Scope Describe
        Should -Invoke Start-Process -Times 0 -Exactly -Scope Describe
        Should -Invoke New-PSSession -Times 0 -Exactly -Scope Describe
    }
}

Describe 'setup-server.ps1 can be loaded without running its main program' {
    BeforeAll {
        Register-SideEffectMock
        . (Join-Path $script:RepoRoot 'setup\setup-server.ps1')
    }

    It 'defines its functions' {
        foreach ($name in 'Install-PythonIfNeeded', 'Copy-ProjectItem', 'Copy-Application', 'Install-Service', 'Initialize-AppConfig') {
            Get-Command $name -CommandType Function -ErrorAction SilentlyContinue | Should -Not -BeNullOrEmpty -Because "$name must be defined"
        }
    }

    It 'did not install anything or touch services' {
        Should -Invoke Start-Process -Times 0 -Exactly -Scope Describe
        Should -Invoke Stop-Service -Times 0 -Exactly -Scope Describe
        Should -Invoke Install-WindowsFeature -Times 0 -Exactly -Scope Describe
        Should -Invoke New-NetFirewallRule -Times 0 -Exactly -Scope Describe
    }
}
