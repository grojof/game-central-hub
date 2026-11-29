# Whether a pull request run needs its test jobs. Used by the "changes" job of ci.yml and of
# installer-e2e.yml; writes run=true|false to $GITHUB_OUTPUT.
#
# The tests are skipped when nothing the workflow is about changed in the pull request, or when a
# push to an open pull request changes nothing it is about since the previous commit AND the
# workflow's run on that previous commit passed: the code being merged was then already tested
# (each skipped run counts as passed only because the one before it passed). Anything unknown (a
# force push the runner cannot diff, a previous run that failed, was cancelled or is not found)
# runs the tests. Kept ASCII-only for Windows PowerShell 5.1.

[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSReviewUnusedParameter', '',
    Justification = 'The parameters are read by the main part below; the rule only checks the declaring scope')]
param(
    [string]$BaseSha = "",
    [string]$BeforeSha = "",
    [string]$Action = "",
    [string]$Workflow = "",
    [string]$Repository = "",
    # Files the workflow is about: matching Include (empty = every file) and not matching Exclude.
    [string]$Include = "",
    [string]$Exclude = ""
)

function Select-RelevantFile([string[]]$Files, [string]$Include, [string]$Exclude) {
    return @($Files | Where-Object {
        $_ -and (-not $Include -or $_ -match $Include) -and (-not $Exclude -or $_ -notmatch $Exclude)
    })
}

function Get-TestDecision {
    param(
        [string[]]$PullRequestFiles,
        [AllowNull()][string[]]$PushFiles = $null,     # $null: not a push to an open pull request, or unknown
        [string]$PreviousConclusion = "",
        [string]$Include = "",
        [string]$Exclude = ""
    )
    $result = { param($run, $reason, $files) [pscustomobject]@{ Run = $run; Reason = $reason; Files = @($files) } }
    $inPullRequest = Select-RelevantFile -Files $PullRequestFiles -Include $Include -Exclude $Exclude
    if (-not $inPullRequest) {
        return & $result $false "Nothing this workflow tests changed in the pull request: tests skipped." @()
    }
    if ($null -eq $PushFiles) {
        return & $result $true "Changed in the pull request:" $inPullRequest
    }
    $inPush = Select-RelevantFile -Files $PushFiles -Include $Include -Exclude $Exclude
    if (-not $inPush -and $PreviousConclusion -eq "success") {
        return & $result $false ("This push changes nothing this workflow tests, and its run on the previous commit " +
            "passed: tests skipped.") @()
    }
    if (-not $inPush) {
        return & $result $true "The run on the previous commit did not pass (conclusion '$PreviousConclusion'):" $inPullRequest
    }
    return & $result $true "Changed in this push:" $inPush
}

# Dot-sourced (Pester): define the functions above, run nothing.
if ($MyInvocation.InvocationName -eq '.') { return }

$ErrorActionPreference = "Stop"
$pullRequestFiles = @(git diff --name-only $BaseSha HEAD)
if ($LASTEXITCODE -ne 0) { throw "git diff against the base $BaseSha failed" }

$pushFiles = $null
$previous = ""
if ($Action -eq "synchronize" -and $BeforeSha) {
    $ErrorActionPreference = "Continue"
    $diff = @(git diff --name-only $BeforeSha HEAD 2>$null)
    if ($LASTEXITCODE -eq 0) { $pushFiles = $diff }
    $jq = "[.workflow_runs[] | select(.name == `"$Workflow`")][0].conclusion // `"`""
    $answer = gh api "repos/$Repository/actions/runs?head_sha=$BeforeSha&event=pull_request&per_page=30" --jq $jq 2>$null
    if ($LASTEXITCODE -eq 0) { $previous = "$answer".Trim() }
    $ErrorActionPreference = "Stop"
}

$decision = Get-TestDecision -PullRequestFiles $pullRequestFiles -PushFiles $pushFiles -PreviousConclusion $previous `
    -Include $Include -Exclude $Exclude
Write-Output $decision.Reason
$decision.Files | Select-Object -First 20 | ForEach-Object { Write-Output "  $_" }
"run=$(if ($decision.Run) { 'true' } else { 'false' })" | Out-File -FilePath $env:GITHUB_OUTPUT -Append -Encoding ascii
