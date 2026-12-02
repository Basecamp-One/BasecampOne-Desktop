@echo off
rem Puts a "Basecamp One" shortcut on the desktop that starts the app from this folder.
setlocal
set "BC_DIR=%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$d = $env:BC_DIR; $s = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'Basecamp One.lnk')); $s.TargetPath = Join-Path $d 'Start Basecamp One.cmd'; $s.WorkingDirectory = $d; $s.IconLocation = (Join-Path $d 'runner\basecamp-one.ico') + ',0'; $s.WindowStyle = 7; $s.Save()" || goto failed
echo A "Basecamp One" shortcut is now on your desktop.
pause
exit /b
:failed
echo The shortcut could not be created.
pause
exit /b 1
