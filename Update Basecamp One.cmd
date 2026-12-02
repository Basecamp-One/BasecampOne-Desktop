@echo off
setlocal
cd /d "%~dp0"
echo Updating Basecamp One. Close the app first if it is open.
timeout /t 5 >nul
git pull --ff-only || goto failed
py -3.10-64 setup_alpha.py || goto failed
echo.
echo Basecamp One is up to date. Start it with your usual shortcut.
pause
exit /b
:failed
echo.
echo The update did not finish. Close the app, wait half a minute and double-click Update Basecamp One again.
pause
exit /b 1
