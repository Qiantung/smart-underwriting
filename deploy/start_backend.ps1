# 一键启动后端服务脚本（自动定位 backend/.venv 虚拟环境，避免误调全局 Python 报 No module named uvicorn）
$ErrorActionPreference = "Stop"
$BackendDir = Split-Path -Parent $PSScriptRoot | Join-Path -ChildPath "backend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    Write-Host "未检测到 backend\.venv 虚拟环境，正在自动创建并安装依赖..." -ForegroundColor Yellow
    python -m venv (Join-Path $BackendDir ".venv")
    & $VenvPython -m pip install -r (Join-Path $BackendDir "requirements.txt")
}

Set-Location $BackendDir
Write-Host ">>> 正在启动瑞泰智核保 FastAPI 后端 (http://127.0.0.1:8000/docs) ..." -ForegroundColor Green
& $VenvPython -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
