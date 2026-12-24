@echo off
rem Rebuild SystemMonitorSensors.exe (elevated sensor helper) from SensorBridge.cs.
rem Requires .NET Framework 4.x compiler and LibreHardwareMonitorLib.dll in this folder.
cd /d "%~dp0"
"%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /optimize+ ^
  /r:LibreHardwareMonitorLib.dll /out:SystemMonitorSensors.exe SensorBridge.cs
echo.
echo Done: sensors\SystemMonitorSensors.exe
pause
