@echo off
rem Game Central Hub - deploy to a Windows Server, here or remotely over WinRM. See docs\deploy.md
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup\deploy.ps1" %*
pause
