@echo off
setlocal
cd /d "%~dp0"
"runtime\python.exe" -B -E -s -X utf8 selfcheck.py
set "rc=%errorlevel%"
if not "%rc%"=="0" echo FAILED - see above.
pause
exit /b %rc%
