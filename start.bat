@echo off
rem Course Agent launcher: build frontend if needed, start backend, open browser at http://127.0.0.1:8501
cd /d "%~dp0"
if exist "frontend\dist\index.html" goto run
echo Building frontend...
pushd "%~dp0frontend"
call npm install --no-audit --no-fund
call npm run build
popd
:run
cd /d "%~dp0backend"
start "" http://127.0.0.1:8501
uv run course-agent
