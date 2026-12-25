@echo off
rem Rebuild the TelemetryOS widget (requires: python -m pip install pyinstaller pillow psutil).
rem Produces an onedir build in build\dist\SystemMonitor (no onefile self-extraction).
cd /d "%~dp0"
python -m PyInstaller --noconfirm --clean --onedir --windowed --name SystemMonitor ^
  --icon "%~dp0icon.ico" --version-file "%~dp0version_info.txt" ^
  --distpath "%~dp0build\dist" --workpath "%~dp0build\work" --specpath "%~dp0build" "%~dp0monitor.py"
echo.
echo Done: build\dist\SystemMonitor\SystemMonitor.exe
if /i not "%~1"=="--nopause" pause
