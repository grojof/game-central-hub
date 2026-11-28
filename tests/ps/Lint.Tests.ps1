# Pester 5 tests: every PowerShell and batch file in the repository is ASCII (Windows PowerShell
# 5.1 reads BOM-less files as the ANSI code page, so any other byte corrupts strings), and
# PSScriptAnalyzer 1.25.0 reports nothing with the repository settings (design D5).
# Files are those git tracks plus new, not ignored ones, so .venv and downloads are never scanned.

[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSUseCompatibleCommands', '',
    Justification = 'Pester 5 syntax; the 5.1 profile only knows the inbox Pester 3.4')]
param()

BeforeDiscovery {
    $repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
    $listed = & git -C $repoRoot ls-files --cached --others --exclude-standard -- '*.ps1' '*.psm1' '*.psd1' '*.bat' '*.cmd'
    if ($LASTEXITCODE -ne 0 -or -not $listed) { throw 'git ls-files found no scripts' }
    $script:ScriptFiles = @($listed | Where-Object { Test-Path -LiteralPath (Join-Path $repoRoot $_) } | ForEach-Object {
        @{ Name = $_; Path = (Join-Path $repoRoot $_) }
    })
    $script:PowerShellFiles = @($script:ScriptFiles | Where-Object { $_.Name -match '\.ps(m|d)?1$' })
}

BeforeAll {
    $script:RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
    $script:Settings = Join-Path $script:RepoRoot 'PSScriptAnalyzerSettings.psd1'
    Import-Module PSScriptAnalyzer -RequiredVersion 1.25.0
}

Describe 'Script encoding' {
    It '<Name> is ASCII' -ForEach $script:ScriptFiles {
        $bytes = [IO.File]::ReadAllBytes($Path)
        $offending = @()
        for ($i = 0; $i -lt $bytes.Length; $i++) {
            if ($bytes[$i] -gt 0x7F) { $offending += $i; if ($offending.Count -ge 5) { break } }
        }
        $offending | Should -BeNullOrEmpty -Because "non-ASCII bytes at offsets $($offending -join ', ')"
    }
}

Describe 'PSScriptAnalyzer' {
    It '<Name> has no findings' -ForEach $script:PowerShellFiles {
        $findings = @(Invoke-ScriptAnalyzer -Path $Path -Settings $script:Settings |
            ForEach-Object { "line $($_.Line) $($_.RuleName): $($_.Message)" })
        $findings | Should -BeNullOrEmpty -Because ($findings -join [Environment]::NewLine)
    }
}
