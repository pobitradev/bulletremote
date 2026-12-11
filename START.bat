@echo off
REM BulletRemote - start the agent hidden in the background
cd /d "%~dp0"
if exist agent.pid (
  set /p OLDPID=<agent.pid
  tasklist /FI "PID eq %OLDPID%" 2>nul | find "%OLDPID%" >nul
  if not errorlevel 1 (
    echo BulletRemote is already running ^(PID %OLDPID%^).
    echo Use STOP.bat first if you want to restart it.
    pause
    exit /b
  )
)
start "" pythonw.exe "%~dp0main.py"
echo BulletRemote started in the background (no window).
echo You should get a Telegram message: PC online.
echo Check anytime with STATUS.bat, stop with STOP.bat.
pause
