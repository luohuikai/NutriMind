# 鲜智食康 · NutriMind

> 基于多智能体辩论与多模态感知的智能冰箱健康饮食管理系统

---

## 项目简介

**鲜智食康** 是一套面向家庭用户（尤其是老年群体）的 AI 健康饮食管理平台。系统通过 **7 个专业 AI 智能体的多轮辩论**，综合平衡健康、营养、节俭、心理、烹饪、购物等多个维度，最终生成个性化的每日餐食方案、家庭购物清单与温情家书。

系统同时集成了 **YOLO 食材实时识别**、**中国食物成分表营养查询**、**OCR 生产日期/保质期提取** 等多模态能力，让"冰箱里有什么"和"今天吃什么"两个问题都能由 AI 智能作答。

---

## 核心特性

| 特性 | 说明 |
|------|------|
| 多智能体辩论 | 7 个角色各异的 Agent 进行最多 4 轮博弈，Host Agent 主持并输出决策矩阵 |
| 视觉识别 | YOLO 实时检测食材类别，OCR 读取保质期，WebSocket 流式推送画面 |
| 营养数据库 | 内置《中国食物成分表第六版》，支持本地查询与 AI 估算兜底 |
| 健康约束 | 支持糖尿病、高血压、高血脂、痛风、骨质疏松等慢性病饮食限制 |
| 流式输出 | SSE 实时推送多智能体辩论过程、菜谱、购物单到前端 |
| 个性化记忆 | 每用户独立习惯文件，自动学习饮食偏好与消费风格 |
| 一键部署 | Docker + Nginx 容器化，支持 1Panel 可视化编排 |

---

## 系统架构

```
用户浏览器（WebSocket / SSE / REST）
        │
        ▼
Nginx 反向代理（HTTPS 443）
        │
        ▼
FastAPI 服务（:8001）
  ├── 多智能体编排器（Orchestrator）
  │     ├── Phase 1  初始方案（健康 + 节俭）
  │     ├── Phase 2  动态辩论（最多 4 轮）
  │     ├── Phase 3  心理调解（Psychology Agent）
  │     ├── Phase 4  量化评分（决策矩阵）
  │     ├── Phase 5  家书生成（温情收尾）
  │     ├── Phase 6  菜谱生成（Recipe Agent）
  │     └── Phase 7  购物清单（Shopping Agent）
  │
  ├── 视觉服务（YOLO + RapidOCR）
  │     ├── WebSocket 实时帧推送
  │     └── 多图分组食材识别
  │
  ├── 营养分析（中国食物成分表 v6）
  │
  └── 用户管理（注册 / 登录 / 画像提取）

SQLite（data/data.db）          知识库（knowledge/*.json）
```

---

## 多智能体系统

系统共包含 **7 个专业智能体**，各自拥有独立的角色设定、专属工具与 LLM 参数：

| 智能体 | 文件 | 职责 | 核心工具 |
|--------|------|------|----------|
| 健康顾问 | `agents/health_agent.py` | 慢性病饮食限制审核、BMI/钠风险评估 | 饮食规则查询、营养成分查询 |
| 节俭顾问 | `agents/frugal_agent.py` | 食材利用率最大化、临期食品调度 | 冰箱库存查询、临期食材检测 |
| 心理顾问 | `agents/psychology_agent.py` | 情感调解、老人/孩子接受度评估 | 辩论冲突仲裁 |
| 菜谱专家 | `agents/recipe_agent.py` | 具体菜肴设计、批量营养计算 | 批量营养查询、餐食营养核算 |
| 购物规划 | `agents/shopping_agent.py` | 时令食材推荐、购物清单生成 | 时令食材查询 |
| 辩论主持 | `agents/host_agent.py` | 辩论主持与决策矩阵仲裁 | 决策矩阵生成 |
| 对话助手 | `agents/chat_agent.py` | 自然语言信息收集，为分析做准备 | 用户档案注入 |

### 辩论流程

```
用户输入愿望 + 健康信息
        │
        ▼
Phase 1  健康 Agent → 初始健康方案
         节俭 Agent → 初始节俭方案
        │
        ▼
Phase 2  动态辩论（1-4 轮）
         每轮：健康反驳 → 节俭响应 → 心理调解（强制）→ 菜谱提案（强制）→ 主持小结
         收敛检测：连续 2 轮无进展 → 强制达成妥协
        │
        ▼
Phase 3  心理 Agent 最终仲裁（固定结构输出）
        │
        ▼
Phase 4  各 Agent 对前 3 名方案 5 维度打分（0-100）
         评分维度及权重（动态调整）：
           营养均衡度 25%  健康合规性 25%  食材利用率 20%
           心理接受度 15%  实操便捷度 15%
        │
        ▼
Phase 5-7  温情家书 + 菜谱详情 + 购物清单
```

---

## 项目结构

```
NutriMind-PDRI/
├── api.py                          # FastAPI 主入口（~1300 行）
├── requirements.txt                # Python 依赖
├── Dockerfile                      # 容器构建文件
├── docker-compose.yml              # Compose 编排
├── nginx.conf                      # Nginx 反代配置模板
├── .env.example                    # 环境变量模板
├── best.pt                         # YOLO 模型权重（22.5 MB）
│
├── agents/                         # 智能体实现
│   ├── base_agent.py               # 抽象基类
│   ├── health_agent.py
│   ├── frugal_agent.py
│   ├── psychology_agent.py
│   ├── recipe_agent.py
│   ├── shopping_agent.py
│   ├── host_agent.py
│   └── chat_agent.py
│
├── core/                           # 编排框架
│   ├── orchestrator.py             # 7 阶段多智能体工作流（900+ 行）
│   ├── blackboard.py               # 共享黑板（Agent 间通信）
│   ├── message_bus.py              # 事件发布系统
│   ├── habit_tracker.py            # 用户饮食习惯追踪
│   ├── decision_matrix.py          # 量化评分矩阵
│   ├── constraint_checker.py       # 健康/饮食约束验证
│   ├── checklist.py                # 决议追踪
│   ├── critic.py                   # 约束违规检测
│   └── tracer.py                   # 工作流执行追踪
│
├── python/modules/                 # 功能模块
│   ├── config.py                   # LLM 配置
│   ├── agent_config.py             # Agent 配置与系统提示词
│   ├── db.py                       # SQLite 数据库管理
│   ├── food_module.py              # 食物识别与分析
│   ├── user_module.py              # 用户档案管理
│   ├── nutrition_db.py             # 营养数据库（食物成分表 v6）
│   ├── vision_service.py           # YOLO 视觉服务
│   ├── vision_detector.py          # 视觉检测工具
│   ├── diet_rules.py               # 疾病饮食限制规则
│   ├── nutrition_advisor.py        # 营养分析
│   ├── nutrition_reporter.py       # 报告生成
│   ├── nutrition_visualization.py  # 数据可视化
│   ├── fridge_env.py               # 冰箱环境管理
│   └── email_module.py             # 邮件通知
│
├── knowledge/                      # 知识库（JSON）
│   ├── retriever.py                # 语义检索
│   ├── health_clinical_guidelines.json
│   ├── health_diseases.json
│   ├── recipe_pairing.json
│   ├── psychology_eating.json
│   ├── shopping_seasonal.json
│   └── frugal_storage.json
│
├── html/                           # 前端页面
│   ├── login.html                  # 登录/注册
│   ├── home.html                   # 主控台
│   ├── agent-home.html             # 多智能体分析界面
│   ├── analysis.html               # 分析结果展示
│   ├── fridge.html                 # 冰箱库存管理
│   ├── shopping.html               # 购物清单
│   ├── nutrition-report.html       # 营养报告
│   └── health_plan.html            # 健康计划
│
├── data/                           # 运行时数据（挂载卷）
│   ├── data.db                     # SQLite 数据库
│   └── user_habits_*.json          # 用户习惯文件
│
└── static/                         # 静态资源
```

---

## 技术栈

### 后端
| 类别 | 技术 |
|------|------|
| Web 框架 | FastAPI 0.100+ / Uvicorn |
| 语言 | Python 3.11 |
| 数据库 | SQLite3（WAL 模式） |
| 视觉 AI | Ultralytics YOLO（CPU 推理） |
| OCR | RapidOCR + ONNX Runtime |
| LLM | OpenAI 兼容接口（支持 DeepSeek、Qwen、GLM 等） |
| 实时通信 | WebSocket（视觉流）+ SSE（Agent 流式输出） |

### 前端
| 类别 | 技术 |
|------|------|
| 技术栈 | 原生 HTML / CSS / JavaScript |
| 实时通信 | WebSocket API / EventSource API |
| 摄像头 | `getUserMedia`（需 HTTPS） |

### 部署
| 类别 | 技术 |
|------|------|
| 容器化 | Docker（python:3.11-slim） |
| 编排 | Docker Compose |
| 反向代理 | Nginx（HTTPS + WebSocket + SSE） |
| 服务器面板 | 1Panel |

---

## 数据库模型

```sql
-- 用户表
users (id, name, age, gender, height, weight, email, personalized_needs JSON, created_at, updated_at)

-- 会话表
sessions (token, user_id, expires_at)

-- 冰箱库存
fridge_items (id, name, category, zone, confidence, source, production_date, shelf_life_days, expiration_date, created_at)

-- 分析历史
analysis_history (id, created_at, wish, user_input, chat_history JSON,
                  health_summary, debate JSON, matrix, letter, recipe, shopping,
                  tracer_steps JSON, graph_state JSON)

-- 每日营养记录
daily_nutrition (user_id, date, kcal, protein_g, carb_g, fat_g, fiber_g,
                 calcium_mg, iron_mg, sodium_mg, vit_a_ug, vit_c_mg, ...)

-- 社区留言板
board_messages (id, user_id, content, created_at)
board_replies  (id, message_id, user_id, content, created_at)
```

---

## API 接口

### 认证
| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/auth/register` | 注册 |
| POST | `/api/auth/login` | 登录 |
| POST | `/api/auth/logout` | 登出 |
| GET  | `/api/auth/me` | 当前用户信息 |
| POST | `/api/auth/reset/send-code` | 发送验证码 |
| POST | `/api/auth/reset/by-code` | 验证码重置密码 |
| POST | `/api/auth/extract-profile` | 从身份证/病历图片提取档案 |

### 食物识别与营养
| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/recognize_food` | 文本食物识别 |
| POST | `/api/recognize_food_image` | 图片食物识别 |
| POST | `/api/analyze_nutrition` | 营养成分分析 |
| POST | `/api/personalized_suggestion` | 个性化建议 |
| POST | `/api/detect_fridge_ingredients` | 多图冰箱扫描（YOLO + LLM） |
| POST | `/api/generate_recipes` | 根据食材生成菜谱 |

### 多智能体分析
| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/run` | 触发 7 阶段分析 |
| POST | `/api/abort` | 取消进行中的分析 |
| GET  | `/api/status` | 当前运行状态 |
| GET  | `/api/events` | SSE 事件流（实时结果） |

### 结果查询
| 方法 | 路径 | 说明 |
|------|------|------|
| GET  | `/api/recipe` | 最新菜谱推荐 |
| GET  | `/api/shopping` | 最新购物清单 |
| GET  | `/api/matrix` | 决策矩阵 |
| GET  | `/api/letter` | 温情家书 |
| GET  | `/api/debate` | 辩论记录 |
| GET  | `/api/health-summary` | 健康顾问摘要 |
| GET  | `/api/tool-trace` | 工具调用追踪 |
| POST | `/api/analysis/save` | 保存分析会话 |
| GET  | `/api/analysis/list` | 历史分析列表 |
| GET  | `/api/analysis/latest` | 最新分析 |
| GET  | `/api/analysis/{id}` | 指定分析详情 |

### 对话与用户偏好
| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/chat` | 单轮对话（信息收集） |
| POST | `/api/chat/extract` | 从对话历史提取结构化数据 |
| GET  | `/api/habits` | 获取用户饮食习惯 |
| PATCH | `/api/habits` | 更新饮食习惯 |

---

## 快速开始

### 本地开发

**环境要求：** Python 3.11+，摄像头（可选）

```bash
# 1. 克隆项目
git clone <repo-url>
cd NutriMind-PDRI

# 2. 安装依赖
pip install -r requirements.txt

# 3. 配置环境变量
cp .env.example .env
# 编辑 .env，填入 LLM API Key
```

`.env` 关键配置项：

```dotenv
# LLM 服务（支持任何 OpenAI 兼容接口）
AGENT_BASE_URL=https://aihubmix.com/v1
AGENT_API_KEY=sk-xxxxxxxx

# 视觉模型（可选，默认使用 Qwen2.5-VL）
VISION_MODEL=Qwen/Qwen2.5-VL-72B-Instruct
```

```bash
# 4. 启动服务
python api.py
# 服务运行在 http://localhost:8001

# 5. 访问前端
# 登录页：http://localhost:8001/login.html
# 主控台：http://localhost:8001/home.html
```

### Docker 部署

```bash
# 构建并启动
docker-compose up -d

# 查看日志
docker logs smart-fridge

# 停止
docker-compose down
```

### 生产环境（1Panel）

详见 [DEPLOY.md](DEPLOY.md)，包含：
- Docker 国内镜像加速配置
- 1Panel Compose 编排步骤
- Nginx HTTPS + WebSocket + SSE 配置
- SSL 证书申请

---

## 环境变量说明

| 变量名 | 必填 | 说明 |
|--------|------|------|
| `AGENT_API_KEY` | 是 | LLM API Key（支持 DeepSeek / Qwen / GLM 等） |
| `AGENT_BASE_URL` | 是 | LLM API 接口地址（OpenAI 兼容格式） |
| `VISION_MODEL` | 否 | 视觉识别模型，默认 `Qwen2.5-VL-72B-Instruct` |
| `ARK_API_KEY` | 否 | 字节跳动 Ark 平台 API Key（备选） |
| `OPENAI_API_KEY` | 否 | OpenAI 官方 API Key（备选） |
| `OPENAI_BASE_URL` | 否 | OpenAI 自定义接口地址（备选） |

---

## 知识库

系统内置 6 个领域知识库（`knowledge/` 目录下的 JSON 文件），支持关键词语义检索，并附带证据等级标注（临床指南 / 研究证据 / 实践经验）：

| 文件 | 内容 |
|------|------|
| `health_clinical_guidelines.json` | 临床饮食指南 |
| `health_diseases.json` | 慢性病饮食禁忌与建议 |
| `recipe_pairing.json` | 食材搭配与烹饪技巧 |
| `psychology_eating.json` | 饮食心理学指导 |
| `shopping_seasonal.json` | 时令食材采购指南 |
| `frugal_storage.json` | 食物保鲜与储存技巧 |

---

## 常见问题

| 问题 | 解决方案 |
|------|----------|
| 容器构建失败 | 检查 Docker 镜像加速是否配置；查看 `docker logs smart-fridge` |
| 摄像头无法调用 | 确认已通过 HTTPS 访问（`getUserMedia` 要求安全上下文） |
| YOLO 无画面输出 | 检查 Nginx 是否已添加 WebSocket 配置 |
| SSE 流中断 | 检查 Nginx 是否已添加 `proxy_buffering off` 配置 |
| LLM 返回超时 | 检查 `AGENT_BASE_URL` 可达性；适当增大 Nginx `proxy_read_timeout` |
| 内存不足 | `docker stats` 查看实际用量；调整 `docker-compose.yml` 中的 `mem_limit` |

---

## 开发说明

- 新增 Agent：继承 `agents/base_agent.py` 中的 `BaseAgent`，实现 `run()` 方法，并在 `core/orchestrator.py` 中注册到对应阶段
- 修改评分权重：编辑 `core/decision_matrix.py` 中的 `DIMENSION_WEIGHTS` 字典
- 扩展知识库：向 `knowledge/` 下的 JSON 文件追加条目，格式保持与现有条目一致
- 新增饮食规则：编辑 `python/modules/diet_rules.py`，在对应疾病的禁忌/推荐列表中添加食物

---

## License

本项目为学术研究项目，仅供学习参考。
