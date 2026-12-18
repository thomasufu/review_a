FROM python:3.11-slim

WORKDIR /app

# 安装系统依赖（部分包可能需要）
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# 先复制依赖文件，利用 Docker 缓存层
COPY pyproject.toml requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt && pip install --no-cache-dir -e .

# 复制项目代码
COPY . .

# 容器保持运行（Cron 由 Hostless 管理）
CMD ["sleep", "infinity"]
