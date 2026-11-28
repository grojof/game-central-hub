# Run the PowerShell test suite the way CI does: Windows PowerShell 5.1, pinned Pester 5.9.1.
#   powershell -NoProfile -ExecutionPolicy Bypass -File tests\ps\Invoke-Tests.ps1
# Exit code: number of failed tests (0 = all passed).
# Also runs PSScriptAnalyzer 1.25.0 over every script (tests\ps\Lint.Tests.ps1).

[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSUseCompatibleCommands', '',
    Justification = 'Pester 5 syntax; the 5.1 profile only knows the inbox Pester 3.4')]
param()

$ErrorActionPreference = 'Stop'
Import-Module Pester -RequiredVersion 5.9.1

$config = New-PesterConfiguration
$config.Run.Path = $PSScriptRoot
$config.Run.Exit = $true
$config.Output.Verbosity = 'Detailed'
$config.TestResult.Enabled = $false
Invoke-Pester -Configuration $config
