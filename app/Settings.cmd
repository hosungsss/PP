@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
if not exist "runtime\python.exe" (
  echo Please reinstall the desktop application.
  pause
  exit /b 1
)
"runtime\python.exe" -B -E -s -X utf8 start.py --menu
set "rc=%errorlevel%"
if not "%rc%"=="0" echo FAILED - see above.
pause
exit /b %rc%
