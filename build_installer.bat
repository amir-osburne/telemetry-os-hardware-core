@echo off
rem Stage the widget + sensor runtime and compile the Inno Setup installer.
rem Requires: build.bat already run, Inno Setup 6 installed (ISCC.exe).
setlocal
cd /d "%~dp0"
if not exist "build\dist\SystemMonitor\SystemMonitor.exe" (
  echo Run build.bat first.
  exit /b 1
)
set "STAGE=%~dp0build\stage"
if exist "%STAGE%" rmdir /s /q "%STAGE%"
mkdir "%STAGE%\sensors"
xcopy /e /i /q /y "build\dist\SystemMonitor\*" "%STAGE%\" >nul
copy /y "sensors\SystemMonitorSensors.exe" "%STAGE%\sensors\" >nul
copy /y "sensors\*.dll" "%STAGE%\sensors\" >nul
copy /y "sensors\PawnIO_setup.exe" "%STAGE%\sensors\" >nul
set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" (
  echo Inno Setup 6 not found. Install it from https://jrsoftware.org/isinfo.php
  exit /b 1
)
"%ISCC%" /DStageDir="%STAGE%" /DOutputDir="%~dp0release" "installer\TelemetryOS.iss"
if errorlevel 1 exit /b 1
echo.
echo Done: release\TelemetryOS-Setup-*.exe
if /i not "%~1"=="--nopause" pause
