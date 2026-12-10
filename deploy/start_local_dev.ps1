# Windows 本地前后端一键联调启动脚本 (PowerShell)
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot

Write-Host ">>> [1/2] 启动 FastAPI 后端服务 (http://127.0.0.1:8000 | Swagger: /docs) ..." -ForegroundColor Cyan
Start-Process powershell -WorkingDirectory "$RepoRoot\backend" -ArgumentList "-NoExit", "-Command", "python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000"

Write-Host ">>> [2/2] 启动 Vite 前端开发服务 (http://localhost:5173) ..." -ForegroundColor Green
Start-Process powershell -WorkingDirectory "$RepoRoot\frontend" -ArgumentList "-NoExit", "-Command", "npm run dev"
