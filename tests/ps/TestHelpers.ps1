# Shared Pester helpers. Dot-source from a test file's top-level BeforeAll:
#   . (Join-Path $PSScriptRoot 'TestHelpers.ps1'); Register-SideEffectBarrier
#
# The barrier mocks every command that could change this machine (install software, download,
# touch services, the firewall or Windows features, open remote sessions) so that it throws.
# A mock registered in the top-level BeforeAll applies to every test in the file; a test that needs
# one of these commands overrides it with its own Mock. Without this, a test that fails in its red
# phase can run the real command: that is how a test once ran a real winget install of Python.

[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSUseCompatibleCommands', '',
    Justification = 'Pester 5 syntax; the 5.1 profile only knows the inbox Pester 3.4')]
param()

$script:SideEffectCommands = @(
    'winget', 'msiexec', 'Start-Process', 'Invoke-WebRequest', 'Invoke-RestMethod', 'Start-BitsTransfer',
    'Stop-Service', 'Start-Service', 'Restart-Service', 'New-Service', 'Set-Service',
    'Install-WindowsFeature', 'Get-WindowsFeature', 'Add-WindowsCapability', 'Get-WindowsCapability',
    'Get-NetFirewallRule',
    'Mount-DiskImage', 'Dismount-DiskImage', 'New-NetFirewallRule', 'Remove-NetFirewallRule',
    'New-PSSession', 'Invoke-Command', 'Enable-PSRemoting', 'Read-Host',
    'icacls', 'Set-Acl'
)

# The first Mock of a command fixes its parameter types for every later Mock in the file, so the
# barrier already relaxes the ones tests need to fake (a PSSession cannot be built without WinRM).
$script:RemoveParameterType = @{ 'Invoke-Command' = @('Session'); 'New-PSSession' = @('Credential'); 'Remove-NetFirewallRule' = @('InputObject') }

function Register-SideEffectBarrier {
    foreach ($name in $script:SideEffectCommands) {
        if (-not (Get-Command $name -ErrorAction SilentlyContinue)) {
            # Server-only cmdlets do not exist on a Windows client and Pester can only mock existing
            # commands: define a stub first (it throws as well).
            Set-Item -Path "function:global:$name" -Value ([scriptblock]::Create("throw 'side-effect barrier: $name'"))
        }
        $mockArgs = @{ CommandName = $name; MockWith = [scriptblock]::Create("throw 'side-effect barrier: $name was called without a test mock'") }
        if ($script:RemoveParameterType.ContainsKey($name)) { $mockArgs.RemoveParameterType = $script:RemoveParameterType[$name] }
        Mock @mockArgs
    }
}
