@echo off
setlocal
cd /d "%~dp0"
if not exist "runtime\python.exe" goto fail
where node >nul || goto fail
where npm >nul || goto fail
call npm ci --prefix gemini-runtime --ignore-scripts --no-audit --no-fund || goto fail
"runtime\python.exe" -B -E -s -X utf8 gemini_agent.py --check || goto fail
"runtime\python.exe" -B -E -s -X utf8 gemini_agent.py --login || goto fail
"runtime\python.exe" -B -E -s -X utf8 gemini_agent.py --check || goto fail
pause
exit /b 0
:fail
echo Check runtime, Node.js 22 or 24, npm and Google login.
pause
exit /b 1
