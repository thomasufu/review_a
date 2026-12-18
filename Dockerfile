FROM python:3.11-slim

WORKDIR /app

# 安装系统依赖
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# 1. 先复制依赖文件（利用缓存层）
COPY pyproject.toml requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# 2. 复制项目代码
COPY . .

# 3. 最后安装包（此时源码已存在）
RUN pip install --no-cache-dir -e .

# 容器保持运行
CMD ["sleep", "infinity"]
