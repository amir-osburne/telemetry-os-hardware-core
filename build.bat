@echo off
rem Rebuild SystemMonitor.exe (requires: python -m pip install pyinstaller pillow psutil)
cd /d "%~dp0"
python -m PyInstaller --noconfirm --clean --onefile --windowed --name SystemMonitor ^
  --icon "%~dp0icon.ico" --distpath "release" --workpath "build" --specpath "build" --add-data "%~dp0sensors;sensors" "monitor.py"
echo.
echo Done: release\SystemMonitor.exe
pause


