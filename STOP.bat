@echo off
REM BulletRemote - stop ONLY this folder's agent (via agent.pid)
cd /d "%~dp0"
if not exist agent.pid (
  echo No agent.pid found - BulletRemote does not appear to be running from this folder.
  pause
  exit /b
)
set /p PID=<agent.pid
taskkill /PID %PID% /F
if errorlevel 1 (
  echo Could not stop PID %PID% - it may already be stopped.
) else (
  echo BulletRemote agent stopped ^(PID %PID%^).
)
del agent.pid 2>nul
del status.txt 2>nul
echo Start it again anytime with START.bat.
pause
