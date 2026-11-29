# Pester 5 tests for .github\scripts\Test-PushNeedsTests.ps1: when a pull request push needs the
# test jobs again. The decision is a pure function; the script part that asks git and the GitHub
# API is not run here.

[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSUseCompatibleCommands', '',
    Justification = 'Pester 5 syntax; the 5.1 profile only knows the inbox Pester 3.4')]
param()

BeforeAll {
    $repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
    . (Join-Path $PSScriptRoot 'TestHelpers.ps1')
    Register-SideEffectBarrier
    . (Join-Path $repoRoot '.github\scripts\Test-PushNeedsTests.ps1')
    $script:Docs = @{ Exclude = '^(openspec|docs|analysis)/|\.md$' }
}

Describe 'Get-TestDecision' {
    It 'skips the tests when the pull request changes only specs and docs' {
        $d = Get-TestDecision @Docs -PullRequestFiles @('openspec/specs/x/spec.md', 'docs/a.md', 'README.md')
        $d.Run | Should -BeFalse
    }

    It 'runs the tests when the pull request changes code and this is its first run' {
        $d = Get-TestDecision @Docs -PullRequestFiles @('core/a.py', 'docs/a.md')
        $d.Run | Should -BeTrue
    }

    It 'skips the tests for a push that only ticks tasks after a passing run of the previous commit' {
        $d = Get-TestDecision @Docs -PullRequestFiles @('core/a.py', 'openspec/changes/c/tasks.md') `
            -PushFiles @('openspec/changes/c/tasks.md') -PreviousConclusion 'success'
        $d.Run | Should -BeFalse
        $d.Reason | Should -BeLike '*previous commit*passed*'
    }

    It 'runs the tests when the previous commit <Case>' -ForEach @(
        @{ Case = 'failed'; Conclusion = 'failure' }
        @{ Case = 'was cancelled'; Conclusion = 'cancelled' }
        @{ Case = 'has no known run'; Conclusion = '' }
    ) {
        $d = Get-TestDecision @Docs -PullRequestFiles @('core/a.py') -PushFiles @('docs/a.md') -PreviousConclusion $Conclusion
        $d.Run | Should -BeTrue
    }

    It 'runs the tests when the push itself changes code, even after a passing run' {
        $d = Get-TestDecision @Docs -PullRequestFiles @('core/a.py') -PushFiles @('core/a.py', 'docs/a.md') -PreviousConclusion 'success'
        $d.Run | Should -BeTrue
    }

    It 'runs the tests when what the push changed is unknown (a force push the runner cannot diff)' {
        $d = Get-TestDecision @Docs -PullRequestFiles @('core/a.py') -PushFiles $null -PreviousConclusion 'success'
        $d.Run | Should -BeTrue
    }

    It 'can look only at the files a workflow is about' {
        $e2e = @{ Include = '^(setup/|prerequisites\.json$|tests/e2e/)'; Exclude = '' }
        (Get-TestDecision @e2e -PullRequestFiles @('core/a.py')).Run | Should -BeFalse
        (Get-TestDecision @e2e -PullRequestFiles @('setup/setup-server.ps1')).Run | Should -BeTrue
        (Get-TestDecision @e2e -PullRequestFiles @('setup/setup-server.ps1') -PushFiles @('core/a.py') -PreviousConclusion 'success').Run |
            Should -BeFalse
    }
}
