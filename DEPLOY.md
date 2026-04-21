# Docker 部署指南（1Panel 编排模式）

## 架构

```
用户浏览器（摄像头 getUserMedia）
    │  WebSocket 发送帧（~2fps）
    ▼
1Panel（Nginx 反代 + HTTPS）
    │
    ▼
Docker 容器（FastAPI :8001）
    ├── YOLO 推理（CPU）
    ├── RapidOCR
    ├── 6 个 AI Agent
    └── SQLite（/app/data/）
```

## 第〇步：配置 Docker 镜像加速（重要）

拉取 `python:3.11-slim` 基础镜像在国内很慢，需要先配置加速。

**容器 → 设置 → 镜像加速**

添加以下加速地址（多个备选，哪个能用填哪个）：

```
https://docker.1panel.live
https://docker.m.daocloud.io
https://mirror.ccs.tencentyun.com
```

填好后点「保存」，1Panel 会自动重启 Docker。

> 如果以上加速器都不可用，可以在 1Panel **主机 → 终端** 中手动拉取：
> ```bash
> docker pull swr.cn-north-4.myhuaweicloud.com/ddn-k8s/docker.io/library/python:3.11-slim
> docker tag swr.cn-north-4.myhuaweicloud.com/ddn-k8s/docker.io/library/python:3.11-slim python:3.11-slim
> ```

## 第一步：上传项目

在 1Panel 的 **主机 → 文件管理** 中，把项目上传到 `/opt/smart-fridge/`。

最终目录结构：
```
/opt/smart-fridge/
├── api.py
├── Dockerfile
├── docker-compose.yml
├── best.pt
├── requirements.txt
├── agents/
├── core/
├── data/
├── html/
├── python/
├── static/
└── ...
```

## 第二步：1Panel 创建 Compose

**容器 → Compose → 创建 Compose**

- **名称**：`smart-fridge`
- **来源**：选「编排」
- **粘贴以下内容**：

```yaml
version: '3.8'

services:
  smart-fridge:
    build:
      context: /opt/smart-fridge
      dockerfile: Dockerfile
    image: smart-fridge:latest
    container_name: smart-fridge
    restart: unless-stopped
    ports:
      - "8001:8001"
    volumes:
      - /opt/smart-fridge/data:/app/data
    environment:
      - PYTHONUNBUFFERED=1
      - OPENAI_API_KEY=你的API_KEY
      - OPENAI_BASE_URL=https://ark.cn-beijing.volces.com/api/v3
      - OMP_NUM_THREADS=2
      - OPENBLAS_NUM_THREADS=2
      - MKL_NUM_THREADS=2
    mem_limit: 2560m
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8001/api/vision/ocr-test')"]
      interval: 60s
      timeout: 10s
      retries: 3
      start_period: 60s
```

点击确认，等待构建（首次约 5-10 分钟）。

## 第三步：1Panel 创建网站 + HTTPS

### 3.1 创建反向代理网站

**网站 → 创建网站 → 反向代理**
- 主域名：你的域名
- 代理地址：`http://127.0.0.1:8001`

### 3.2 申请 SSL 证书

**网站 → 点击网站名 → HTTPS → 申请证书**

选 Let's Encrypt，申请成功后开启「强制 HTTPS」。

### 3.3 添加 WebSocket 配置

**网站 → 点击网站名 → 配置文件**

在 `location / {` 上方添加：

```nginx
location /api/vision/ws {
    proxy_pass http://127.0.0.1:8001;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_read_timeout 3600s;
    proxy_send_timeout 3600s;
}

location /api/events {
    proxy_pass http://127.0.0.1:8001;
    proxy_http_version 1.1;
    proxy_set_header Connection "";
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_buffering off;
    proxy_cache off;
    proxy_read_timeout 3600s;
}
```

保存。

## 第四步：访问验证

浏览器打开 `https://你的域名`

1. 看到首页 → 部署成功
2. 点导航栏摄像头图标 → 启动 YOLO → 允许摄像头 → 看到食材检测

## 排查

| 问题 | 解决 |
|------|------|
| 容器构建失败 | 容器 → 点击 smart-fridge → 查看日志 |
| 摄像头不弹出 | 确认 HTTPS 已生效 |
| YOLO 无画面 | 确认 Nginx WebSocket 配置已添加 |
| 内存不够 | `docker stats` 查看，调整 `mem_limit` |
