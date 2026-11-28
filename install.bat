@echo off
setlocal
echo =============================================
echo  Game Central Hub - Windows Server Installer
echo =============================================
echo.
echo This installer prepares C:\gamehub\app and creates the gamehub_service service.
echo Run this window as Administrator.
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup\setup-server.ps1"
set EXITCODE=%ERRORLEVEL%
echo.
if not "%EXITCODE%"=="0" (
  echo Installation failed with exit code %EXITCODE%.
) else (
  echo Installation completed.
)
echo.
pause
exit /b %EXITCODE%
