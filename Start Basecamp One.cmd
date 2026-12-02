@echo off
setlocal
if not exist "%~dp0.venv\Scripts\pythonw.exe" goto setup
if not exist "%~dp0models\*.bcmodel" goto setup
:start
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0runner\main.py" --site "%~dp0site" --models "%~dp0models"
exit /b
:setup
echo Finishing the installation. This happens once and takes a few minutes.
py -3.10-64 "%~dp0setup_alpha.py" || goto failed
goto start
:failed
echo.
echo Setup did not finish. Check the internet connection and double-click Start Basecamp One again.
pause
exit /b 1
