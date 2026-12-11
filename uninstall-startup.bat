@echo off
REM BulletRemote - auto-start OFF
set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
del "%STARTUP%\BulletRemote.vbs" 2>nul
echo Auto-start is OFF.
echo BulletRemote will no longer start by itself when the PC turns on.
echo You can still start it manually with START.bat.
pause
