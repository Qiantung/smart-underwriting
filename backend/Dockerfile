FROM python:3.11-slim

WORKDIR /workspace

# 安装基础系统字体支持（供成员 B Playwright / PDF 中文渲染）
RUN apt-get update && apt-get install -y --no-install-recommends \
    fonts-noto-cjk \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r ./backend/requirements.txt

COPY docs/contracts ./docs/contracts
COPY backend ./backend

WORKDIR /workspace/backend
EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
