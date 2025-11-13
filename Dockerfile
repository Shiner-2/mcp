# Sử dụng Python 3.12 làm base image
FROM python:3.12-slim

# Thiết lập thư mục làm việc
WORKDIR /app

# Cài đặt các dependencies hệ thống cần thiết
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libfreetype6 \
    libpng16-16 \
    libjpeg62-turbo \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

# Cài đặt uv package manager
RUN pip install --no-cache-dir uv

# Copy các file cấu hình dependency
COPY pyproject.toml uv.lock ./

# Cài đặt dependencies sử dụng uv
RUN uv pip install --system -r pyproject.toml

# Copy toàn bộ source code
COPY . .

# Thiết lập các biến môi trường mặc định (có thể override khi chạy container)
ENV ES_URL=http://192.168.152.139:30920
ENV ES_USER=
ENV ES_PASS=
ENV ES_TIME_FIELD=@timestamp
ENV ES_DEFAULT_INDEX=filebeat-*,logs-*,*
ENV DEFAULT_TZ=Asia/Bangkok
ENV PYTHONUNBUFFERED=1

# Expose port nếu ứng dụng có chạy server (điều chỉnh theo nhu cầu)
EXPOSE 8000

# Command mặc định để chạy ứng dụng MCP
CMD ["python", "src/mcp_es.py"]
