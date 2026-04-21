# 鲜智食康 · 配置指南

本文档说明运行本项目所需的所有外部配置项。项目本身不包含任何密钥，所有敏感信息通过 `.env` 文件注入。

---

## 快速开始

```bash
# 1. 复制配置模板
cp .env.example .env

# 2. 编辑 .env，填入下方所需的真实值
# 3. 启动服务
docker-compose up -d
```

---

## 必填配置

### 1. AI 大模型 API 密钥

本项目使用两套 API：**Agent 多智能体**（7 个对话 Agent）和**视觉模型**（食物图像识别）。

#### 方案 A：统一使用 AiHubMix（推荐新手）

AiHubMix 是一个聚合代理平台，支持 DeepSeek、Qwen 等多个模型，一个 Key 即可运行全部功能。

| 环境变量 | 说明 | 示例 |
|----------|------|------|
| `AGENT_BASE_URL` | API 接口地址 | `https://aihubmix.com/v1` |
| `AGENT_API_KEY` | 你的 AiHubMix 密钥 | `sk-xxxxxxxxxxxxxxxx` |

视觉模型会自动回退到 `AGENT_API_KEY`，所以 `OPENAI_API_KEY` 可以留空。

**申请方式：** 注册 [AiHubMix](https://aihubmix.com) → 个人中心 → 创建 API Key

---

#### 方案 B：视觉模型使用字节跳动 ARK（豆包视觉，精度更高）

| 环境变量 | 说明 | 示例 |
|----------|------|------|
| `AGENT_BASE_URL` | Agent 接口地址 | `https://aihubmix.com/v1` |
| `AGENT_API_KEY` | Agent 侧密钥 | `sk-xxxxxxxxxxxxxxxx` |
| `OPENAI_BASE_URL` | ARK 接口地址 | `https://ark.cn-beijing.volces.com/api/v3` |
| `OPENAI_API_KEY` | 你的 ARK 密钥（UUID 格式） | `xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx` |
| `ARK_API_KEY` | 同上，与 `OPENAI_API_KEY` 一致 | `xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx` |
| `VISION_MODEL` | 你部署的视觉模型 Endpoint ID | `ep-20xxxxxxxxxx-xxxxx` |

**申请方式：**
1. 登录 [火山引擎控制台](https://ark.cn-beijing.volces.com)
2. 方舟平台 → API Key 管理 → 创建 API Key
3. 模型推理 → 创建推理接入点 → 选择 `Doubao-1.5-vision-pro` 或 `Doubao-vision-pro-32k`
4. 将接入点 ID（`ep-` 开头）填入 `VISION_MODEL`

---

### 2. YOLO 模型权重文件

食物检测依赖 YOLO 训练权重，文件较大（约 22 MB），不随代码仓库分发。

| 文件 | 放置路径 |
|------|---------|
| `best.pt` | 项目根目录 `./best.pt` |

**下载方式：** 从项目 [Releases 页](../../releases) 下载对应版本的 `best.pt`，放入项目根目录。

---

## 可选配置

### 3. 邮件服务（过期提醒功能）

不配置时系统会进入**模拟发送模式**（在后台日志中打印邮件内容，功能正常但不实际发送）。

| 环境变量 | 说明 | 默认值 |
|----------|------|--------|
| `SMTP_HOST` | SMTP 服务器地址 | `smtp.qq.com` |
| `SMTP_PORT` | SMTP 端口 | `587` |
| `SMTP_USER` | 发件邮箱账号 | 无 |
| `SMTP_PASSWORD` | 邮箱授权码（**非登录密码**） | 无 |
| `FROM_EMAIL` | 发件人邮箱（可与 `SMTP_USER` 相同） | 与 `SMTP_USER` 相同 |
| `FROM_NAME` | 发件人显示名 | `AI冰箱饮食管理系统` |

**QQ 邮箱授权码获取方式：**
1. 登录 QQ 邮箱网页版
2. 设置 → 账户 → POP3/IMAP/SMTP/Exchange/CardDAV/CalDAV服务
3. 开启 SMTP 服务 → 生成授权码
4. 将授权码（16 位字母）填入 `SMTP_PASSWORD`

> 其他邮箱（163、Gmail 等）同理，修改 `SMTP_HOST` 和 `SMTP_PORT` 即可。

---

## 完整 `.env` 示例

```dotenv
# Agent 多智能体（必填）
AGENT_BASE_URL=https://aihubmix.com/v1
AGENT_API_KEY=sk-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx

# 视觉模型（使用 ARK 时填写，否则留空）
OPENAI_API_KEY=
OPENAI_BASE_URL=
ARK_API_KEY=
VISION_MODEL=

# 邮件服务（可选）
SMTP_HOST=smtp.qq.com
SMTP_PORT=587
SMTP_USER=your-email@qq.com
SMTP_PASSWORD=your-authorization-code
FROM_EMAIL=your-email@qq.com
FROM_NAME=AI冰箱饮食管理系统
```

---

## 不需要你提供的内容

以下内容已包含在代码仓库中，无需额外配置：

- 中国食物成分表数据库（`knowledge/` 目录）
- 7 个 AI Agent 的系统提示词（`python/modules/agent_config.py`）
- 前端静态文件和 HTML 模板
- Nginx 反向代理配置模板（`nginx.conf`）
- Docker 构建文件（`Dockerfile`）

---

## 常见问题

**Q：没有 ARK 账号可以运行吗？**  
A：可以。仅填写 `AGENT_API_KEY` + `AGENT_BASE_URL` 即可，视觉模型会使用 `Qwen/Qwen2.5-VL-72B-Instruct` 作为回退，AiHubMix 平台支持该模型。

**Q：邮件功能不配置有什么影响？**  
A：食材过期提醒无法实际发送邮件，但系统会将邮件内容打印到后台日志，其余功能完全正常。

**Q：`VISION_MODEL` 留空会用什么模型？**  
A：有 `ARK_API_KEY` 时默认用 `ep-*`（需要你填写具体 ID）；无 ARK Key 时自动使用 `Qwen/Qwen2.5-VL-72B-Instruct`。
