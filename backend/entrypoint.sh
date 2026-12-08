#!/bin/sh
# 容器入口：首次启动自动播种虚构数据；已有数据库则原样保留，不覆盖演示进度
set -e

mkdir -p "$(dirname "$APP_DB_PATH")"

if [ ! -f "$APP_DB_PATH" ]; then
  echo "[entrypoint] 未发现数据库，执行虚构种子初始化（逻辑日第 1 日 + 活动样例）..."
  python seed_data.py
else
  echo "[entrypoint] 沿用已有数据库：$APP_DB_PATH"
fi

echo "[entrypoint] 启动 FastAPI（托管 API 与前端页面）..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
