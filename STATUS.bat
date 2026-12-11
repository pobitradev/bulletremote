@echo off
REM BulletRemote - is the agent running?
cd /d "%~dp0"
echo Folder : %~dp0
if exist VERSION ( set /p VER=<VERSION ) else ( set VER=unknown )
echo Version: %VER%
if not exist agent.pid (
  echo Status : NOT RUNNING ^(no agent.pid^)
  echo Start it with START.bat.
  pause
  exit /b
)
set /p PID=<agent.pid
tasklist /FI "PID eq %PID%" 2>nul | find "%PID%" >nul
if errorlevel 1 (
  echo Status : NOT RUNNING ^(stale agent.pid, PID %PID% is gone^)
  echo Start it with START.bat.
) else (
  echo Status : RUNNING ^(PID %PID%^)
  if exist status.txt ( echo. & type status.txt )
)
pause
