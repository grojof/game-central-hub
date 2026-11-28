@echo off
rem Game Central Hub - deploy remoto a Windows Server (WinRM). Ver docs\deploy.md
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup\deploy.ps1" %*
pause
