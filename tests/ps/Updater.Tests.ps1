# Pester 5 tests: the updater the panel starts outside its service (spec panel-updates "An update
# is backed up and runs outside the panel", "A failed update is put back"; change panel-updates D6,
# task 5.1). The installer, the service cmdlets and the wait are mocked.

[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSUseCompatibleCommands', '',
    Justification = 'Pester 5 syntax; the 5.1 profile only knows the inbox Pester 3.4')]
[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSUseDeclaredVarsMoreThanAssignments', '',
    Justification = 'f is set in BeforeEach and read by the tests through Pester scoping')]
param()

BeforeAll {
    $script:RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
    . (Join-Path $PSScriptRoot 'TestHelpers.ps1')
    Register-SideEffectBarrier
    . (Join-Path $script:RepoRoot 'setup\update-panel.ps1')
    Add-Type -AssemblyName System.IO.Compression.FileSystem

    function New-UpdateFixture {
        $root = Join-Path $TestDrive ([guid]::NewGuid().ToString('n'))
        $app = Join-Path $root 'app'
        $data = Join-Path $root 'data'
        $package = Join-Path $root 'deploy\updates\staging-1.3.0'
        foreach ($dir in $app, $data, (Join-Path $package 'setup'), (Join-Path $root 'deploy\backups')) {
            New-Item -ItemType Directory -Force -Path $dir | Out-Null
        }
        Set-Content -LiteralPath (Join-Path $app 'main.py') -Value 'half-updated'
        Set-Content -LiteralPath (Join-Path $data 'hub.db') -Value 'current data'
        Set-Content -LiteralPath (Join-Path $package 'VERSION') -Value '1.3.0'
        Set-Content -LiteralPath (Join-Path $package 'setup\setup-server.ps1') -Value '# installer'
        $backup = Join-Path $root 'deploy\backups\app-20261201_100000.zip'
        $zip = [System.IO.Compression.ZipFile]::Open($backup, [System.IO.Compression.ZipArchiveMode]::Create)
        try {
            foreach ($pair in @(@('app/main.py', 'version 1.2.0'), @('app/core/x.py', 'x = 1'), @('data/hub.db', 'old data'))) {
                $writer = New-Object System.IO.StreamWriter($zip.CreateEntry($pair[0]).Open())
                $writer.Write($pair[1])
                $writer.Dispose()
            }
        } finally { $zip.Dispose() }
        $result = Join-Path $data 'update-result.json'
        $running = '{"status": "running", "from": "1.2.0", "to": "1.3.0", "started_at": "2026-12-01T10:00:00+01:00", ' +
                   '"finished_at": null, "log": "C:/gamehub/logs/update.log", "backup": "b", "reason": null, ' +
                   '"updater": {"pid": 1, "create_time": 2.5, "exe": "powershell.exe"}}'
        [IO.File]::WriteAllText($result, $running, (New-Object System.Text.UTF8Encoding($false)))
        return [pscustomobject]@{ Root = $root; App = $app; Data = $data; Package = $package; Backup = $backup; Result = $result }
    }

    function Invoke-Fixture($f, [int]$Port = 9191) {
        return @(Invoke-PanelUpdate -Package $f.Package -Backup $f.Backup -InstallRoot $f.Root -AppDir $f.App `
            -ServiceName 'gamehub_service' -ResultFile $f.Result -From '1.2.0' -DelaySeconds 0 -Port $Port -AnswerSeconds 6)
    }

    function Read-Result($f) { return Get-Content -LiteralPath $f.Result -Raw | ConvertFrom-Json }
}

Describe 'update-panel.ps1' {
    BeforeEach {
        Mock Stop-Service { }
        Mock Start-Service { }
        Mock Get-Service { [pscustomobject]@{ Status = 'Running' } }
        $script:logged = @()
        Mock Write-Host { $script:logged += "$Object" }
        # The panel answers unless a test says otherwise; waiting between tries takes no time.
        Mock Invoke-WebRequest { [pscustomobject]@{ StatusCode = 200 } }
        Mock Start-Sleep { }
        $f = New-UpdateFixture
    }

    It 'records a successful update and removes the package, keeping the backup (Successful update)' {
        Mock Invoke-Installer { [pscustomobject]@{ Code = 0; LastError = $null } }
        Invoke-Fixture $f | Should -BeNullOrEmpty -Because 'the log goes to the console, not the output'
        $result = Read-Result $f
        $result.status | Should -Be 'succeeded'
        $result.finished_at | Should -Not -BeNullOrEmpty
        $result.from | Should -Be '1.2.0'
        $result.to | Should -Be '1.3.0'
        $result.updater.pid | Should -Be 1
        Test-Path -LiteralPath $f.Package | Should -BeFalse
        Test-Path -LiteralPath $f.Backup | Should -BeTrue
        Should -Invoke Invoke-Installer -Times 1 -Exactly -ParameterFilter {
            $Package -eq $f.Package -and $InstallRoot -eq $f.Root -and $AppDir -eq $f.App -and $ServiceName -eq 'gamehub_service' }
        Should -Invoke Stop-Service -Times 0 -Exactly
        ($script:logged -join "`n") | Should -Match 'installer'
    }

    It 'puts the previous app back, starts the panel and records why when the installer fails (Installer fails)' {
        Mock Invoke-Installer { [pscustomobject]@{ Code = 1; LastError = 'Copy-Application: access denied' } }
        Invoke-Fixture $f | Should -BeNullOrEmpty -Because 'the log goes to the console, not the output'
        (Get-Content -LiteralPath (Join-Path $f.App 'main.py') -Raw).Trim() | Should -Be 'version 1.2.0'
        Test-Path -LiteralPath (Join-Path $f.App 'core\x.py') | Should -BeTrue
        (Get-Content -LiteralPath (Join-Path $f.Data 'hub.db') -Raw).Trim() | Should -Be 'current data'
        Should -Invoke Stop-Service -Times 1 -Exactly
        Should -Invoke Start-Service -Times 1 -Exactly
        $result = Read-Result $f
        $result.status | Should -Be 'failed'
        $result.reason | Should -Match 'access denied'
        $result.reason | Should -Match '1'
        $result.finished_at | Should -Not -BeNullOrEmpty
        Test-Path -LiteralPath $f.Package | Should -BeFalse
        ($script:logged -join "`n") | Should -Match 'restored'
    }

    It 'still starts the panel and records the failure when putting the app back fails' {
        Mock Invoke-Installer { [pscustomobject]@{ Code = 1; LastError = 'phase 5 failed' } }
        Mock Restore-AppFromBackup { throw 'the backup cannot be read' }
        Invoke-Fixture $f | Out-Null
        Should -Invoke Start-Service -Times 1 -Exactly
        $result = Read-Result $f
        $result.status | Should -Be 'failed'
        $result.reason | Should -Match 'phase 5 failed'
        $result.reason | Should -Match 'cannot be read'
    }

    It 'still records the failure when the panel cannot be started again' {
        Mock Invoke-Installer { [pscustomobject]@{ Code = 1; LastError = 'phase 5 failed' } }
        Mock Start-Service { throw 'service did not start' }
        Invoke-Fixture $f | Out-Null
        $result = Read-Result $f
        $result.status | Should -Be 'failed'
        $result.reason | Should -Match 'service did not start'
    }

    It 'treats an installer that cannot be run as a failure' {
        Mock Invoke-Installer { throw 'powershell.exe not found' }
        Invoke-Fixture $f | Out-Null
        (Read-Result $f).status | Should -Be 'failed'
        Should -Invoke Start-Service -Times 1 -Exactly
    }

    It 'writes the result as UTF-8 without a byte order mark (the panel reads it with Python)' {
        Mock Invoke-Installer { [pscustomobject]@{ Code = 0; LastError = $null } }
        Invoke-Fixture $f | Out-Null
        $bytes = [IO.File]::ReadAllBytes($f.Result)
        ($bytes[0] -eq 0xEF -and $bytes[1] -eq 0xBB) | Should -BeFalse
    }
}

Describe 'update-panel.ps1 waits for the panel to answer (change update-safety D2)' {
    BeforeEach {
        Mock Stop-Service { }
        Mock Start-Service { }
        Mock Get-Service { [pscustomobject]@{ Status = 'Running' } }
        Mock Write-Host { }
        Mock Start-Sleep { }
        Mock Invoke-Installer { [pscustomobject]@{ Code = 0; LastError = $null } }
        $script:appRestored = $false
        $f = New-UpdateFixture
    }

    It 'asks the panel on its port after a successful installer' {
        Mock Invoke-WebRequest { [pscustomobject]@{ StatusCode = 200 } }
        Invoke-Fixture $f | Out-Null
        (Read-Result $f).status | Should -Be 'succeeded'
        Should -Invoke Invoke-WebRequest -ParameterFilter { $Uri -eq 'http://127.0.0.1:9191/login' }
    }

    It 'puts the previous app back when the new version does not answer (New version does not start)' {
        Mock Invoke-WebRequest { if ($script:appRestored) { [pscustomobject]@{ StatusCode = 200 } } else { throw 'Unable to connect' } }
        Mock Restore-AppFromBackup { $script:appRestored = $true }
        Invoke-Fixture $f | Out-Null
        Should -Invoke Restore-AppFromBackup -Times 1 -Exactly
        Should -Invoke Start-Service -Times 1 -Exactly
        $result = Read-Result $f
        $result.status | Should -Be 'failed'
        $result.reason | Should -Match 'did not answer on port 9191'
        $result.reason | Should -Not -Match 'database'
        (Get-Content -LiteralPath (Join-Path $f.Data 'hub.db') -Raw).Trim() | Should -Be 'current data'
    }

    It 'also puts the database back when the previous version does not answer either (Previous version needs its database back)' {
        Mock Invoke-WebRequest { throw 'Unable to connect' }
        Invoke-Fixture $f | Out-Null
        (Get-Content -LiteralPath (Join-Path $f.Data 'hub.db') -Raw).Trim() | Should -Be 'old data'
        (Get-Content -LiteralPath (Join-Path $f.Data 'hub.db.failed-update') -Raw).Trim() | Should -Be 'current data'
        Should -Invoke Start-Service -Times 2 -Exactly
        $result = Read-Result $f
        $result.status | Should -Be 'failed'
        $result.reason | Should -Match 'database was restored'
        $result.reason | Should -Match 'still does not answer'
    }

    It 'says when the panel answers again after the database was put back' {
        $script:starts = 0
        Mock Start-Service { $script:starts++ }
        Mock Invoke-WebRequest { if ($script:starts -ge 2) { [pscustomobject]@{ StatusCode = 200 } } else { throw 'Unable to connect' } }
        Invoke-Fixture $f | Out-Null
        $result = Read-Result $f
        $result.status | Should -Be 'failed'
        $result.reason | Should -Match 'database was restored'
        $result.reason | Should -Not -Match 'still does not answer'
    }

    It 'reads the port from config.yaml when the panel did not pass one (an older panel starts the updater)' {
        Set-Content -LiteralPath (Join-Path $f.App 'config.yaml') -Value @('app:', '  host: 0.0.0.0', '  port: 9876', 'paths:', '  data: C:/gamehub/data')
        Mock Invoke-WebRequest { [pscustomobject]@{ StatusCode = 200 } }
        Invoke-Fixture $f -Port 0 | Out-Null
        Should -Invoke Invoke-WebRequest -ParameterFilter { $Uri -eq 'http://127.0.0.1:9876/login' }
    }

    It 'counts an HTTP error status as an answer: the panel is up' {
        Mock Invoke-WebRequest { throw (New-Object System.Net.WebException('The remote server returned an error: (503)', $null,
            [System.Net.WebExceptionStatus]::ProtocolError, $null)) }
        Wait-PanelAnswer -Port 9191 -Seconds 3 | Should -BeTrue
    }
}

Describe 'Restore-AppFromBackup' {
    It 'never writes outside the install root, whatever the backup holds' {
        $f = New-UpdateFixture
        $evil = Join-Path $f.Root 'deploy\backups\app-evil.zip'
        $zip = [System.IO.Compression.ZipFile]::Open($evil, [System.IO.Compression.ZipArchiveMode]::Create)
        try {
            $writer = New-Object System.IO.StreamWriter($zip.CreateEntry('app/../../outside.txt').Open())
            $writer.Write('x')
            $writer.Dispose()
        } finally { $zip.Dispose() }
        { Restore-AppFromBackup -Backup $evil -InstallRoot $f.Root } | Should -Throw '*outside*'
        Test-Path -LiteralPath (Join-Path (Split-Path $f.Root) 'outside.txt') | Should -BeFalse
    }
}

Describe 'Invoke-Installer' {
    It 'returns only the exit code and the last line, with every line in the log' {
        $package = Join-Path $TestDrive ([guid]::NewGuid().ToString('n'))
        New-Item -ItemType Directory -Force -Path (Join-Path $package 'setup') | Out-Null
        # A stand-in installer: it prints and exits; it changes nothing.
        Set-Content -LiteralPath (Join-Path $package 'setup\setup-server.ps1') -Encoding ASCII -Value @(
            'param($InstallRoot, $AppDir, $ServiceName)',
            'Write-Output "Copying the application to $AppDir..."',
            'Write-Output "Copy-Application: access denied"',
            'exit 3')
        $script:logged = @()
        Mock Write-Host { $script:logged += "$Object" }
        $run = @(Invoke-Installer -Package $package -InstallRoot 'C:\nowhere' -AppDir 'C:\nowhere\app' -ServiceName 'x')
        $run.Count | Should -Be 1
        $run[0].Code | Should -Be 3
        $run[0].LastError | Should -Be 'Copy-Application: access denied'
        ($script:logged -join "`n") | Should -BeLike '*Copying the application to C:\nowhere\app*'
    }

    It 'logs what the installer writes to stderr and still returns its exit code' {
        # installer-e2e on PR 29: setup-server's failing Start-Service wrote to stderr, which
        # ErrorActionPreference Stop turned into an exception ("the installer could not be run").
        $package = Join-Path $TestDrive ([guid]::NewGuid().ToString('n'))
        New-Item -ItemType Directory -Force -Path (Join-Path $package 'setup') | Out-Null
        Set-Content -LiteralPath (Join-Path $package 'setup\setup-server.ps1') -Encoding ASCII -Value @(
            'param($InstallRoot, $AppDir, $ServiceName)',
            'Write-Output "Starting the service..."',
            '[Console]::Error.WriteLine("Start-Service : Failed to start service gamehub_e2e")',
            'exit 1')
        $script:logged = @()
        Mock Write-Host { $script:logged += "$Object" }
        $ErrorActionPreference = 'Stop'
        $run = @(Invoke-Installer -Package $package -InstallRoot 'C:\nowhere' -AppDir 'C:\nowhere\app' -ServiceName 'x')
        $run.Count | Should -Be 1
        $run[0].Code | Should -Be 1
        $run[0].LastError | Should -BeLike '*Failed to start service*'
        ($script:logged -join "`n") | Should -BeLike '*Failed to start service*'
    }

    It 'passes the extra installer arguments through (the end-to-end test skips the Windows components)' {
        $package = Join-Path $TestDrive ([guid]::NewGuid().ToString('n'))
        New-Item -ItemType Directory -Force -Path (Join-Path $package 'setup') | Out-Null
        Set-Content -LiteralPath (Join-Path $package 'setup\setup-server.ps1') -Encoding ASCII -Value @(
            'param($InstallRoot, $AppDir, $ServiceName, [switch]$SkipDirectXInstall)',
            'Write-Output "skip directx: $SkipDirectXInstall"',
            'exit 0')
        Mock Write-Host { }
        $run = @(Invoke-Installer -Package $package -InstallRoot 'C:\nowhere' -AppDir 'C:\nowhere\app' -ServiceName 'x' `
            -InstallerArgument @('-SkipDirectXInstall'))
        $run[0].Code | Should -Be 0
        $run[0].LastError | Should -Be 'skip directx: True'
    }
}
