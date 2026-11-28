# PSScriptAnalyzer settings for this repository (PSScriptAnalyzer 1.25.0).
#   Invoke-ScriptAnalyzer -Path . -Recurse -Settings .\PSScriptAnalyzerSettings.psd1
# The scripts run on Windows PowerShell 5.1 on Windows Server, so syntax and commands are checked
# against that platform. The newest 5.1 server profile shipped with PSScriptAnalyzer is Windows
# Server 2019 (build 17763); newer servers only add commands.
@{
    Severity     = @('Error', 'Warning', 'Information')

    ExcludeRules = @(
        # The setup scripts are interactive console tools run by a person: Write-Host is how they
        # print coloured progress and prompts. Nothing consumes their output as a pipeline.
        'PSAvoidUsingWriteHost'
        # The functions are private helpers of two scripts, not exported cmdlets: -WhatIf/-Confirm
        # would never be passed to them. The scripts ask the operator themselves (Confirm-Action)
        # before anything destructive.
        'PSUseShouldProcessForStateChangingFunctions'
    )

    Rules        = @{
        PSUseCompatibleSyntax   = @{
            Enable         = $true
            TargetVersions = @('5.1')
        }
        PSUseCompatibleCommands = @{
            Enable         = $true
            TargetProfiles = @('win-8_x64_10.0.17763.0_5.1.17763.316_x64_4.0.30319.42000_framework')
        }
        PSUseCompatibleTypes    = @{
            Enable         = $true
            TargetProfiles = @('win-8_x64_10.0.17763.0_5.1.17763.316_x64_4.0.30319.42000_framework')
        }
    }
}
