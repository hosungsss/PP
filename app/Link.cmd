@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
"runtime\python.exe" -B -E -s -X utf8 link_clients.py
set "rc=%errorlevel%"
if not "%rc%"=="0" echo FAILED - see above.
pause
exit /b %rc%
