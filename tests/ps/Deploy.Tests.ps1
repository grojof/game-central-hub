# Pester 5 characterization tests for setup\deploy.ps1 helpers (task 4.3): they pin down what the
# helpers do today so later changes (prerequisites cache, release distribution) cannot silently
# change it. The script is dot-sourced; its guard keeps the main program from running.

[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSUseCompatibleCommands', '',
    Justification = 'Pester 5 syntax; the 5.1 profile only knows the inbox Pester 3.4')]
[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSUseDeclaredVarsMoreThanAssignments', '',
    Justification = 'InstallRoot is read by Invoke-Manage through dynamic scoping')]
param()

BeforeAll {
    $repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
    . (Join-Path $PSScriptRoot 'TestHelpers.ps1')
    Register-SideEffectBarrier
    . (Join-Path $repoRoot 'setup\deploy.ps1')

    function Find-TestPython {
        # Any CPython works: the venv only needs to run a fake manage.py.
        $py = Get-Command py.exe -CommandType Application -ErrorAction SilentlyContinue
        if ($py) {
            $exe = & $py.Source -3.14 -c 'import sys; print(sys.executable)' 2>$null
            if ($LASTEXITCODE -eq 0 -and $exe) { return $exe.Trim() }
        }
        $python = Get-Command python.exe -CommandType Application -ErrorAction SilentlyContinue
        if ($python) { return $python.Source }
        return $null
    }
}

Describe 'Join-RemotePath' {
    It 'joins <Base> and <Child> into <Expected>' -ForEach @(
        @{ Base = 'C:\gamehub'; Child = 'deploy'; Expected = 'C:\gamehub\deploy' }
        @{ Base = 'C:\gamehub\'; Child = '\deploy'; Expected = 'C:\gamehub\deploy' }
        @{ Base = 'D:\games\hub'; Child = 'app\manage.py'; Expected = 'D:\games\hub\app\manage.py' }
    ) {
        Join-RemotePath $Base $Child | Should -BeExactly $Expected
    }

    It 'does not require the drive to exist on this PC' {
        # The target's drives are not the client's: Join-Path would fail here.
        Join-RemotePath 'Q:\nowhere' 'x' | Should -BeExactly 'Q:\nowhere\x'
    }
}

Describe 'Get-UserCandidate' {
    It 'tries a bare user name as local account and as COMPUTER\user, nothing else' {
        $candidates = Get-UserCandidate -Computer 'SRV01' -User 'Administrator'
        $candidates | Should -Be @('.\Administrator', 'SRV01\Administrator')
    }

    It 'keeps a qualified name <User> as the only candidate' -ForEach @(
        @{ User = 'SRV01\admin' }
        @{ User = 'admin@example.invalid' }
    ) {
        @(Get-UserCandidate -Computer 'SRV01' -User $User) | Should -Be @($User)
    }
}

Describe 'Confirm-Action' {
    It 'answers <Answer> as <Expected> (default no)' -ForEach @(
        @{ Answer = ''; Expected = $false }
        @{ Answer = '   '; Expected = $false }
        @{ Answer = 's'; Expected = $true }
        @{ Answer = 'SI'; Expected = $true }
        @{ Answer = 'y'; Expected = $true }
        @{ Answer = 'Yes'; Expected = $true }
        @{ Answer = 'n'; Expected = $false }
        @{ Answer = 'sure'; Expected = $false }
    ) {
        Mock Read-Host { $Answer }
        Confirm-Action 'Continue?' | Should -Be $Expected
        Should -Invoke Read-Host -Times 1 -Exactly -ParameterFilter { $Prompt -eq 'Continue? (y/N)' }
    }

    It 'returns the default on an empty answer and shows (Y/n) when the default is yes' {
        Mock Read-Host { '' }
        Confirm-Action 'Continue?' $true | Should -BeTrue
        Should -Invoke Read-Host -Times 1 -Exactly -ParameterFilter { $Prompt -eq 'Continue? (Y/n)' }
    }
}

Describe 'Invoke-OnTarget' {
    Context 'local connection' {
        It 'runs the script block here with its arguments' {
            Invoke-OnTarget -Conn @{ Local = $true } -Script { param($a, $b) "$a-$b" } -ArgumentList @('x', 'y') |
                Should -BeExactly 'x-y'
        }

        It 'does not turn native stderr into a terminating error, like a remote session' {
            $ErrorActionPreference = 'Stop'
            $script = { cmd.exe /c 'echo to-stderr 1>&2' 2>&1 | ForEach-Object { "$_" }; 'after' }
            # Control: run directly under Stop, Windows PowerShell 5.1 aborts on the first stderr line.
            { & $script } | Should -Throw
            $out = Invoke-OnTarget -Conn @{ Local = $true } -Script $script
            $out | Should -Contain 'after'
            ($out -match 'to-stderr').Count | Should -Be 1
            $ErrorActionPreference | Should -Be 'Stop' -Because 'the caller keeps its preference'
        }
    }

    Context 'remote connection' {
        It 'sends the script block and arguments to the session with Invoke-Command' {
            Mock Invoke-Command { 'remote-result' } -RemoveParameterType Session
            $conn = @{ Local = $false; Session = 'fake-session' }
            Invoke-OnTarget -Conn $conn -Script { param($a) $a } -ArgumentList @('arg1') | Should -BeExactly 'remote-result'
            Should -Invoke Invoke-Command -Times 1 -Exactly -ParameterFilter {
                $Session -eq 'fake-session' -and $ArgumentList.Count -eq 1 -and $ArgumentList[0] -eq 'arg1' -and
                $ScriptBlock.ToString().Trim() -eq 'param($a) $a'
            }
        }
    }
}

Describe 'Invoke-Manage' {
    Context 'output handling' {
        BeforeEach {
            Mock Write-Host { }
            Mock Write-Err { }
            Mock Invoke-OnTarget { 'first line'; 'ERROR: it broke'; '42'; 7 }
        }

        It 'returns the integer as Code and every other item as a text line' {
            $r = Invoke-Manage -Conn @{ Local = $true } -Arguments @('servers') -Quiet
            $r.Code | Should -Be 7
            $r.Lines | Should -Be @('first line', 'ERROR: it broke', '42') -Because 'printed numbers stay lines'
        }

        It 'prints lines, ERROR: lines as errors, unless -Quiet' {
            Invoke-Manage -Conn @{ Local = $true } -Arguments @('servers') | Out-Null
            Should -Invoke Write-Err -Times 1 -Exactly -ParameterFilter { $m -eq 'ERROR: it broke' }
            Should -Invoke Write-Host -Times 2 -Exactly
        }

        It 'prints nothing with -Quiet' {
            Invoke-Manage -Conn @{ Local = $true } -Arguments @('servers') -Quiet | Out-Null
            Should -Invoke Write-Host -Times 0 -Exactly
            Should -Invoke Write-Err -Times 0 -Exactly
        }

        It 'reports code 1 when the target returns no exit code' {
            Mock Invoke-OnTarget { 'only text' }
            (Invoke-Manage -Conn @{ Local = $true } -Arguments @('servers') -Quiet).Code | Should -Be 1
        }
    }

    Context 'running manage.py on this machine' {
        BeforeAll {
            $script:Python = Find-TestPython
            $script:Root = Join-Path $TestDrive 'gamehub'
            $app = Join-Path $script:Root 'app'
            if ($script:Python) {
                & $script:Python -m venv --without-pip (Join-Path $app '.venv')
                if ($LASTEXITCODE -ne 0) { throw 'could not create the test venv' }
            }
            Set-Content -LiteralPath (Join-Path $app 'manage.py') -Encoding ASCII -Value @'
import os, sys
print("line one")
print("ERROR: something failed")
print("to stderr", file=sys.stderr)
print("args=" + ",".join(sys.argv[1:]))
print("env=" + os.environ.get("GAMEHUB_TEST_VALUE", "<unset>"))
print("cwd-ok=" + str(os.path.basename(os.getcwd()) == "app"))
print("exe=" + sys.executable)
sys.exit(3)
'@
            # The private runtime of a newer installation: a venv whose launcher sits where the
            # embeddable python.exe would be (<root>\python\python.exe).
            $script:Private = Join-Path $TestDrive 'private'
            if ($script:Python) {
                & $script:Python -m venv --without-pip (Join-Path $script:Private 'python')
                if ($LASTEXITCODE -ne 0) { throw 'could not create the test runtime' }
                Copy-Item -LiteralPath (Join-Path $script:Private 'python\Scripts\python.exe') -Destination (Join-Path $script:Private 'python\python.exe')
                New-Item -ItemType Directory -Force -Path (Join-Path $script:Private 'app') | Out-Null
                Copy-Item -LiteralPath (Join-Path $app 'manage.py') -Destination (Join-Path $script:Private 'app\manage.py')
            }
        }

        BeforeEach {
            if (-not $script:Python) { Set-ItResult -Skipped -Because 'no Python found to create a test venv' }
        }

        It 'returns the exit code, stdout and stderr lines, and passes arguments and env vars' {
            $InstallRoot = $script:Root
            $before = (Get-Location).Path
            $r = Invoke-Manage -Conn @{ Local = $true } -Arguments @('servers', '--x') -EnvVars @{ GAMEHUB_TEST_VALUE = 'hello' } -Quiet
            $r.Code | Should -Be 3
            foreach ($line in 'line one', 'ERROR: something failed', 'to stderr', 'args=servers,--x', 'env=hello', 'cwd-ok=True') {
                $r.Lines | Should -Contain $line
            }
            $env:GAMEHUB_TEST_VALUE | Should -BeNullOrEmpty -Because 'env vars are removed afterwards'
            (Get-Location).Path | Should -Be $before -Because 'the working directory is restored'
        }

        It 'uses the app venv on a server not yet updated (Server still on the old layout)' {
            $InstallRoot = $script:Root
            $r = Invoke-Manage -Conn @{ Local = $true } -Arguments @('servers') -Quiet
            $r.Lines | Should -Contain ('exe=' + (Join-Path $script:Root 'app\.venv\Scripts\python.exe'))
        }

        It 'uses the private runtime once the server has it (Running a command after the update)' {
            $InstallRoot = $script:Private
            $r = Invoke-Manage -Conn @{ Local = $true } -Arguments @('servers') -Quiet
            $r.Code | Should -Be 3
            $r.Lines | Should -Contain ('exe=' + (Join-Path $script:Private 'python\python.exe'))
        }

        It 'fails with code 1 and an ERROR line when the panel is not installed (Panel not installed)' {
            $InstallRoot = Join-Path $TestDrive 'empty'
            $r = Invoke-Manage -Conn @{ Local = $true } -Arguments @('servers') -Quiet
            $r.Code | Should -Be 1
            $r.Lines.Count | Should -Be 1
            $r.Lines[0] | Should -BeLike 'ERROR:*not installed*option 1*'
        }
    }
}

Describe 'Get-GameServer' {
    It 'parses id|name|driver|path rows and ignores anything else' {
        Mock Invoke-Manage {
            [pscustomobject]@{ Code = 0; Lines = @(
                '1|Enshrouded|enshrouded|C:\gamehub\gameservers\enshrouded'
                'not a row'
                'x|bad|id|C:\x'
                '2|Conan|conan_exiles_enhanced|D:\games\conan'
            ) }
        }
        $servers = Get-GameServer @{ Local = $true }
        $servers.Count | Should -Be 2
        $servers[0].Id | Should -Be 1
        $servers[0].Id | Should -BeOfType [int]
        $servers[0].Name | Should -BeExactly 'Enshrouded'
        $servers[1].Driver | Should -BeExactly 'conan_exiles_enhanced'
        $servers[1].Path | Should -BeExactly 'D:\games\conan'
        Should -Invoke Invoke-Manage -Times 1 -Exactly -ParameterFilter { $Arguments -contains 'servers' -and $Quiet }
    }

    It 'returns an empty array, not null, when there are no servers' {
        Mock Invoke-Manage { [pscustomobject]@{ Code = 0; Lines = @() } }
        $servers = Get-GameServer @{ Local = $true }
        ($servers -is [array]) | Should -BeTrue
        $servers.Count | Should -Be 0
    }
}

Describe 'Show-GamePort' {
    It 'says the panel opens the ports in Windows Firewall, and where to turn it off' {
        $script:printed = @()
        Mock Write-Host { $script:printed += "$Object" }
        Mock Invoke-Manage { [pscustomobject]@{ Code = 0; Lines = @('UDP 7777 game', 'UDP 27015 query') } }
        Mock Get-TargetState { [pscustomobject]@{ IPs = @('192.168.1.20') } }
        Show-GamePort -Conn @{ Local = $true } -ServerId 1
        ($script:printed -join ' ') | Should -BeLike '*panel opens these ports in Windows Firewall*Settings > Network*'
        ($script:printed -join ' ') | Should -Not -BeLike '*driver opens*'
    }
}


Describe 'Invoke-Rollback and the copies the panel makes before updating itself' {
    # change panel-updates D5: core.updates.backup writes <root>\deploy\backups\app-<stamp>.zip with
    # app/... and data/... entries, so option 9 of deploy.bat lists and restores it like its own.
    BeforeEach {
        Mock Write-Host { }
        Mock Write-OK { }
        Mock Write-Warn { }
        Mock Stop-Service { }
        Mock Start-Service { }
        Mock Get-Service { [pscustomobject]@{ Status = 'Running' } }
        $InstallRoot = Join-Path $TestDrive ([guid]::NewGuid().ToString('n'))
        $ServiceName = 'gamehub_service'
        New-Item -ItemType Directory -Force -Path (Join-Path $InstallRoot 'app'), (Join-Path $InstallRoot 'data'),
            (Join-Path $InstallRoot 'deploy\backups') | Out-Null
        Set-Content -LiteralPath (Join-Path $InstallRoot 'app\main.py') -Value 'new version'
        Set-Content -LiteralPath (Join-Path $InstallRoot 'data\hub.db') -Value 'current data'
        $zipPath = Join-Path $InstallRoot 'deploy\backups\app-20261201_100000.zip'
        $zip = [System.IO.Compression.ZipFile]::Open($zipPath, [System.IO.Compression.ZipArchiveMode]::Create)
        try {
            foreach ($pair in @(@('app/main.py', 'old version'), @('app/core/x.py', 'x = 1'), @('data/hub.db', 'old data'))) {
                $writer = New-Object System.IO.StreamWriter($zip.CreateEntry($pair[0]).Open())
                $writer.Write($pair[1])
                $writer.Dispose()
            }
        } finally { $zip.Dispose() }
    }

    It 'restores the app files of the latest copy and leaves data alone' {
        Invoke-Rollback @{ Local = $true } -Latest
        (Get-Content -LiteralPath (Join-Path $InstallRoot 'app\main.py') -Raw).Trim() | Should -Be 'old version'
        Test-Path -LiteralPath (Join-Path $InstallRoot 'app\core\x.py') | Should -BeTrue
        (Get-Content -LiteralPath (Join-Path $InstallRoot 'data\hub.db') -Raw).Trim() | Should -Be 'current data'
        Should -Invoke Stop-Service -Times 1 -Exactly
        Should -Invoke Start-Service -Times 1 -Exactly
    }
}

Describe 'Get-RunningGamesNote' {
    # change game-updates-and-disk D7: games run outside the panel and keep running while it restarts.
    It 'says the running games keep running and does not ask to stop them' {
        $note = @(Get-RunningGamesNote -Processes @('enshrouded_server', 'ConanSandboxServer-Win64-Shipping'))
        ($note -join ' ') | Should -Match 'enshrouded_server, ConanSandboxServer-Win64-Shipping'
        ($note -join ' ') | Should -Match 'keep running'
        ($note -join ' ') | Should -Not -Match 'Stop them'
        ($note -join ' ') | Should -Not -Match 'They stop'
    }

    It 'says nothing when no game runs' {
        @(Get-RunningGamesNote -Processes @()).Count | Should -Be 0
    }
}
