@echo off
rem Course Agent launcher: build frontend if needed, start backend, open browser at http://127.0.0.1:18501
cd /d "%~dp0"
netstat -ano | findstr /r /c:"127.0.0.1:18501 .*LISTENING" /c:"0.0.0.0:18501 .*LISTENING" >nul
if not errorlevel 1 (
  echo Port 18501 is already in use. If Course Agent is already running, just open http://127.0.0.1:18501
  start "" http://127.0.0.1:18501
  pause
  exit /b
)
if exist "frontend\dist\index.html" goto run
echo Building frontend...
pushd "%~dp0frontend"
call npm install --no-audit --no-fund
call npm run build
popd
:run
cd /d "%~dp0backend"
start "" http://127.0.0.1:18501
uv run course-agent
