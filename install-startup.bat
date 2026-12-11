@echo off
REM BulletRemote - auto-start ON: run hidden when Windows starts
set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "HERE=%~dp0"
> "%STARTUP%\BulletRemote.vbs" echo Set sh = CreateObject("WScript.Shell")
>> "%STARTUP%\BulletRemote.vbs" echo sh.CurrentDirectory = "%HERE:~0,-1%"
>> "%STARTUP%\BulletRemote.vbs" echo sh.Run "pythonw.exe ""%HERE%main.py""", 0, False
echo Auto-start is ON.
echo BulletRemote will start hidden in the background whenever the PC turns on.
echo Turn it off anytime with uninstall-startup.bat.
pause
