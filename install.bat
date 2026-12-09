@echo off
cd /d "%~dp0"
echo Installing PySide6 ...
where py >nul 2>nul && (py -m pip install -r requirements.txt) || (python -m pip install -r requirements.txt)
echo.
echo Done. Double-click run.bat to start the cat.
pause
