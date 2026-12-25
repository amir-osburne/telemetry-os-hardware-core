@echo off
rem Rebuild SystemMonitorSensors.exe (TelemetryOS hardware sensor service / helper) from SensorBridge.cs.
rem Requires .NET Framework 4.x compiler and LibreHardwareMonitorLib.dll in this folder.
cd /d "%~dp0"
"%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /optimize+ ^
  /win32manifest:app.manifest /r:System.ServiceProcess.dll ^
  /r:LibreHardwareMonitorLib.dll /out:SystemMonitorSensors.exe SensorBridge.cs
if errorlevel 1 (
  echo Build failed.
  pause
  exit /b 1
)
echo.
echo Done: sensors\SystemMonitorSensors.exe
if /i not "%~1"=="--nopause" pause
