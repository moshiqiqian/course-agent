@echo off
chcp 65001 >nul
rem 选课规划助手：一键启动（先打包前端，再启动后端，浏览器打开 http://127.0.0.1:8501）
cd /d %~dp0
if not exist frontend\dist\index.html (
  echo 正在打包前端……
  pushd frontend
  call npm install --no-audit --no-fund
  call npm run build
  popd
)
cd backend
start "" http://127.0.0.1:8501
uv run python -c "from course_agent.api.main import run; run()"
