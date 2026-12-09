@echo off
cd /d "%~dp0"
where pyw >nul 2>nul && (start "" pyw "%~dp0cat_pet.py" & exit /b)
where pythonw >nul 2>nul && (start "" pythonw "%~dp0cat_pet.py" & exit /b)
start "" python "%~dp0cat_pet.py"
