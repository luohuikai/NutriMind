# ── 智能冰箱健康饮食管理系统 Docker 镜像（国内优化版） ──
# 使用阿里云镜像，解决 Docker Hub 拉取超时
FROM docker.1panel.live/library/python:3.11-slim

# ── 换 APT 清华源 ──
RUN sed -i 's|deb.debian.org|mirrors.tuna.tsinghua.edu.cn|g' /etc/apt/sources.list.d/debian.sources 2>/dev/null; \
    sed -i 's|deb.debian.org|mirrors.tuna.tsinghua.edu.cn|g' /etc/apt/sources.list 2>/dev/null; \
    apt-get update && apt-get install -y --no-install-recommends \
    libglib2.0-0 libsm6 libxext6 libxrender-dev libgl1 \
    fonts-liberation fonts-dejavu \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# ── pip 清华源 ──
RUN pip config set global.index-url https://pypi.tuna.tsinghua.edu.cn/simple \
    && pip config set global.trusted-host pypi.tuna.tsinghua.edu.cn

COPY requirements.txt .

RUN pip install --no-cache-dir \
    -r requirements.txt \
    websockets \
    aiofiles \
    && rm -rf /root/.cache/pip

# ── 预下载 ultralytics 字体 ──
RUN mkdir -p /root/.config/Ultralytics \
    && cp /usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf \
          /root/.config/Ultralytics/Arial.ttf 2>/dev/null || true

COPY . .

RUN mkdir -p /app/data

# ── 预热 ultralytics ──
RUN python -c "\
import os; os.environ['YOLO_OFFLINE']='1'; os.environ['ULTRALYTICS_SKIP_REQUIREMENTS_CHECKS']='1';\
from ultralytics import YOLO; print('ultralytics OK')\
" 2>/dev/null || true

EXPOSE 8001

ENV YOLO_OFFLINE=1
ENV ULTRALYTICS_SKIP_REQUIREMENTS_CHECKS=1
ENV ONLINE=False

CMD ["python", "api.py"]
