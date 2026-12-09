@echo off
cd /d "%~dp0"
echo Building DesktopCat.exe ...
python -m pip install -r requirements.txt pyinstaller
python -m PyInstaller --noconsole --onedir --name DesktopCat --add-data "assets;assets" cat_pet.py
echo.
echo Done: dist\DesktopCat\DesktopCat.exe
pause
