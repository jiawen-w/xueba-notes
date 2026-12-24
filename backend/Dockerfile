FROM python:3.11-slim

# 安装 ffmpeg（视频截帧必须）
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Render 通过 $PORT 环境变量指定端口
CMD uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}
