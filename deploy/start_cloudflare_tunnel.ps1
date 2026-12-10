# 课堂实机演示 0 元 HTTPS 内网穿透脚本 (Cloudflare Quick Tunnel)
# 作用：无需域名 ICP 备案、无免费云容器冷启动休眠；将本机 8000 端口直接映射为公网 https://xxx.trycloudflare.com
# 用法：将生成的 https 地址填入 frontend/.env 的 VITE_API_BASE_URL，供手机 Android APK 真机直连笔记本后端。

$Port = 8000
Write-Host ">>> 正在为本机 FastAPI (端口 $Port) 建立 Cloudflare HTTPS 安全隧道..." -ForegroundColor Cyan

if (Get-Command cloudflared -ErrorAction SilentlyContinue) {
    cloudflared tunnel --url "http://127.0.0.1:$Port"
} else {
    Write-Host "未检测到 cloudflared 命令，请先执行: winget install --id Cloudflare.cloudflared" -ForegroundColor Yellow
}
