from __future__ import annotations
import asyncio
import threading
from contextlib import asynccontextmanager
from typing import AsyncGenerator, List, Optional

from fastapi import FastAPI, UploadFile, File, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from python.modules.food_module import FoodAnalyzer
from python.modules.user_module import UserInfo
from python.modules.email_module import email_module
import python.modules.db as user_db
import base64
import json
import os
import re
import sys
from datetime import datetime
from python.modules.config import LLM_CONFIG

# 确保当前目录在 sys.path 中，供 agents/core 子包导入
sys.path.insert(0, os.path.dirname(__file__))

from core.orchestrator import Orchestrator
from agents.chat_agent import ChatAgent

# 多智能体 SSE 广播
_sse_clients: list[asyncio.Queue] = []
_clients_lock = threading.Lock()
_loop: asyncio.AbstractEventLoop | None = None


def _broadcast(event: dict) -> None:
    if _loop is None:
        return
    payload = json.dumps(event, ensure_ascii=False)

    async def _send():
        with _clients_lock:
            clients = list(_sse_clients)
        dead = []
        for q in clients:
            try:
                await q.put(payload)
            except Exception:
                dead.append(q)
        if dead:
            with _clients_lock:
                for q in dead:
                    if q in _sse_clients:
                        _sse_clients.remove(q)

    asyncio.run_coroutine_threadsafe(_send(), _loop)


# 单例 Orchestrator
_orch: Orchestrator | None = None
_chat: ChatAgent | None = None
_is_running: bool = False
_has_results: bool = False


def _build_orchestrator() -> Orchestrator:
    orch = Orchestrator()

    def on_message(msg):
        if msg.sender == "host" and msg.round_num == 4:
            return
        entry = orch.blackboard.get_latest_by_agent(msg.sender)
        entry_type = entry.entry_type if entry else "message"
        intent = entry.intent if entry and hasattr(entry, 'intent') else ""
        # 获取Agent的数据来源和工具调用记录
        data_sources = []
        tool_results = []
        agent_obj = getattr(orch, msg.sender, None)
        if agent_obj and hasattr(agent_obj, 'get_data_sources'):
            data_sources = agent_obj.get_data_sources()
        if agent_obj and hasattr(agent_obj, 'get_tool_results'):
            tool_results = agent_obj.get_tool_results()
        # 先发 message（前端创建气泡和工具面板），再发 tool_call（填充面板）
        _broadcast({
            "type": "message",
            "sender": msg.sender,
            "content": msg.content,
            "round_num": msg.round_num,
            "entry_type": entry_type,
            "intent": intent,
            "data_sources": data_sources,
            "tool_count": len(tool_results),
            "timestamp": msg.timestamp,
        })
        # 广播工具调用事件（每个工具调用单独推送，填充到刚创建的面板）
        for tr in tool_results:
            _broadcast({
                "type": "tool_call",
                "agent": msg.sender,
                "tool": tr.get("tool", ""),
                "result": tr.get("result", {}),
            })

    orch.subscribe_bus(on_message)

    def on_status(text: str):
        _broadcast({"type": "status", "text": text})

    orch.set_status_callback(on_status)

    def on_done(summary: str):
        global _is_running, _has_results
        _is_running = False
        if summary == "aborted":
            _has_results = False
            _broadcast({"type": "aborted"})
        elif summary == "error":
            _has_results = False
            _broadcast({"type": "error", "text": "分析过程中出现错误，请重试"})
        else:
            _has_results = True
            _broadcast({"type": "done"})

    orch.set_done_callback(on_done)

    _STREAMING_AGENTS = {"host", "recipe", "shopping"}

    def on_token(agent_name: str, token: str):
        if agent_name in _STREAMING_AGENTS:
            _broadcast({"type": "token", "sender": agent_name, "token": token})

    orch.set_token_callback(on_token)

    def on_stream_end(agent_name: str):
        _broadcast({"type": "stream_end", "sender": agent_name})

    orch.set_stream_end_callback(on_stream_end)

    def on_step(step: dict):
        _broadcast({"type": "step", **step})

    orch.tracer.add_callback(on_step)

    return orch


# FastAPI 生命周期
@asynccontextmanager
async def lifespan(app: FastAPI):
    global _loop, _orch, _chat
    _loop = asyncio.get_running_loop()
    _orch = _build_orchestrator()
    _chat = ChatAgent()
    yield


def _is_next_recipe_boundary_line(line):
    # 检测菜谱分割边界
    s = line.strip()
    if not s:
        return False
    if s.startswith("菜名：") or s.startswith("菜名:"):
        return True
    if re.match(r"^#{1,6}\s", s):
        return True
    if re.match(r"^#{1,6}\s*菜名", s):
        return True
    return False


def _strip_trailing_markdown_artifacts(steps: str) -> str:
    lines = steps.split("\n")
    while lines:
        t = lines[-1].strip()
        if not t:
            lines.pop()
            continue
        if _is_next_recipe_boundary_line(t) or re.match(r"^#{1,6}\s*$", t):
            lines.pop()
            continue
        break
    return "\n".join(lines).rstrip()


def _clean_list_item_text(s: str) -> str:
    s = (s or "").strip()
    if not s:
        return ""
    # 去掉常见列表前缀/编号
    s = re.sub(r"^\s*[\-\*\+]\s+", "", s)
    s = re.sub(r"^\s*\d+\s*[.)、]\s*", "", s)
    s = re.sub(r"^\s*[（(]?\d+[）)]\s*", "", s)
    # 去掉末尾无意义标点
    s = s.strip(" \t\r")
    return s.strip()


def _to_markdown_bullets(lines: list[str]) -> str:
    items: list[str] = []
    for line in lines:
        t = _clean_list_item_text(line)
        if not t:
            continue
        # 过滤模型可能输出的段落标题/噪声
        if _is_next_recipe_boundary_line(t):
            continue
        if t.startswith(("食材：", "食材:", "做法：", "做法:", "要求：", "要求:")):
            continue
        if re.match(r"^[-=_]{3,}\s*$", t):
            continue
        items.append(t)
    # 去重但保持顺序
    seen: set[str] = set()
    deduped: list[str] = []
    for it in items:
        if it in seen:
            continue
        seen.add(it)
        deduped.append(it)
    return "\n".join([f"- {it}" for it in deduped]).rstrip()


def _to_markdown_steps(lines: list[str]) -> str:
    steps: list[str] = []
    for line in lines:
        t = (line or "").strip()
        if not t:
            continue
        if _is_next_recipe_boundary_line(t):
            break
        if t.startswith(("菜名：", "菜名:", "食材：", "食材:", "做法：", "做法:", "要求：", "要求:")):
            continue
        if re.match(r"^[-=_]{3,}\s*$", t):
            continue
        t = _clean_list_item_text(t)
        if t:
            steps.append(t)
    # 重新编号，保证是标准 Markdown 有序列表
    return "\n".join([f"{i}. {s}" for i, s in enumerate(steps, start=1)]).rstrip()


app = FastAPI(lifespan=lifespan)

# 解决跨域问题
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 生产环境需指定具体域名
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 初始化食物分析器
food_analyzer = FoodAnalyzer()


# 认证依赖

def _get_current_user_optional(request):
    # 从 Bearer token 获取当前用户（可选）
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        token = auth[7:]
        return user_db.get_session_user(token)
    return None


def _get_current_user(request):
    # 要求登录，未登录抛异常
    user = _get_current_user_optional(request)
    if not user:
        from fastapi.responses import JSONResponse
        raise Exception("未登录")
    return user


# 认证接口

@app.post("/api/auth/register")
async def auth_register(req: Request):
    body = await req.json()
    name = (body.get("name") or "").strip()
    password = (body.get("password") or "").strip()
    if not name or not password:
        return {"ok": False, "error": "姓名和密码不能为空"}
    if len(password) < 4:
        return {"ok": False, "error": "密码至少4位"}
    try:
        user = user_db.register_user(
            name=name, password=password,
            age=int(body.get("age", 25)),
            gender=body.get("gender", "其他"),
            height=float(body.get("height", 170)),
            weight=float(body.get("weight", 65)),
            email=body.get("email", ""),
            personalized_needs=body.get("personalized_needs", [])
        )
        token = user_db.create_session(user["id"])
        return {"ok": True, "token": token, "user": user}
    except ValueError as e:
        return {"ok": False, "error": str(e)}


@app.post("/api/auth/login")
async def auth_login(req: Request):
    body = await req.json()
    name = (body.get("name") or "").strip()
    password = (body.get("password") or "").strip()
    user = user_db.verify_password(name, password)
    if not user:
        return {"ok": False, "error": "用户名或密码错误"}
    token = user_db.create_session(user["id"])
    return {"ok": True, "token": token, "user": user}


@app.post("/api/auth/logout")
async def auth_logout(req: Request):
    auth = req.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        user_db.delete_session(auth[7:])
    return {"ok": True}


@app.get("/api/auth/me")
async def auth_me(req: Request):
    user = _get_current_user_optional(req)
    if not user:
        return {"ok": False, "error": "未登录"}
    return {"ok": True, "user": user}


@app.post("/api/auth/reset/send-code")
async def auth_send_reset_code(req: Request):
    body = await req.json()
    email = (body.get("email") or "").strip()
    if not email:
        return {"ok": False, "error": "请输入邮箱"}
    # 查找该邮箱对应的用户
    conn = user_db._get_conn()
    row = conn.execute("SELECT id, name FROM users WHERE email=?", (email,)).fetchone()
    conn.close()
    if not row:
        return {"ok": False, "error": "该邮箱未注册"}
    code = user_db.create_email_code(email, "reset")
    # 发送邮件
    try:
        from python.modules.email_module import email_module
        result = email_module._send_via_smtp(
            email,
            "【智能冰箱饮食管理】密码重置验证码",
            f"您的验证码是：{code}\n\n有效期5分钟，请尽快使用。\n如非本人操作请忽略。"
        )
        if not result.get("success"):
            return {"ok": False, "error": result.get("message", "邮件发送失败")}
    except Exception as e:
        return {"ok": False, "error": f"邮件发送失败: {e}"}
    return {"ok": True, "message": "验证码已发送到邮箱"}


@app.post("/api/auth/reset/by-code")
async def auth_reset_by_code(req: Request):
    body = await req.json()
    email = (body.get("email") or "").strip()
    code = (body.get("code") or "").strip()
    new_password = (body.get("new_password") or "").strip()
    if not email or not code or not new_password:
        return {"ok": False, "error": "请填写完整信息"}
    if len(new_password) < 4:
        return {"ok": False, "error": "新密码至少4位"}
    if not user_db.verify_email_code(email, code, "reset"):
        return {"ok": False, "error": "验证码无效或已过期"}
    conn = user_db._get_conn()
    row = conn.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
    conn.close()
    if not row:
        return {"ok": False, "error": "用户不存在"}
    user_db.reset_password(row["id"], new_password)
    return {"ok": True, "message": "密码已重置，请重新登录"}


@app.post("/api/auth/reset/by-identity")
async def auth_reset_by_identity(req: Request):
    body = await req.json()
    name = (body.get("name") or "").strip()
    email = (body.get("email") or "").strip()
    age = int(body.get("age", 0))
    height = float(body.get("height", 0))
    new_password = (body.get("new_password") or "").strip()
    if not name or not new_password:
        return {"ok": False, "error": "请填写完整信息"}
    if len(new_password) < 4:
        return {"ok": False, "error": "新密码至少4位"}
    user = user_db.verify_identity(name, email, age, height)
    if not user:
        return {"ok": False, "error": "身份验证失败，信息不匹配"}
    user_db.reset_password(user["id"], new_password)
    return {"ok": True, "message": "密码已重置，请重新登录"}


@app.post("/api/auth/extract-profile")
async def auth_extract_profile(file: UploadFile = File(...)):
    # 从证件/病历图片提取个人信息
    try:
        image_data = await file.read()
        base64_image = base64.b64encode(image_data).decode('utf-8')
        ext = (file.filename or '').rsplit('.', 1)[-1].lower()
        mime = {'png': 'image/png', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg',
                'bmp': 'image/bmp', 'webp': 'image/webp'}.get(ext, 'image/jpeg')

        from openai import OpenAI
        client = OpenAI(api_key=LLM_CONFIG["api_key"], base_url=LLM_CONFIG["base_url"])
        response = client.chat.completions.create(
            model=LLM_CONFIG["model"],
            messages=[{
                "role": "user",
                "content": [
                    {"type": "text", "text": """请仔细阅读这张图片（可能是身份证、病历、体检报告、健康档案等），从中提取以下个人信息。
严格按JSON格式返回，缺失的字段留空字符串，不要编造信息：
{"name": "姓名", "age": 年龄数字或0, "gender": "男/女/空", "height": 身高cm数字或0, "weight": 体重kg数字或0, "email": "邮箱或空", "needs": "健康需求/疾病，逗号分隔"}

注意：
- 如果是身份证，可从出生日期算出年龄（今年是2026年）
- 如果是病历/体检报告，提取诊断的疾病作为健康需求
- 体重如果是斤，请转换为公斤
- 只返回JSON，不要其他文字"""},
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{base64_image}"}}
                ]
            }],
            temperature=0.1,
            timeout=30
        )
        raw = response.choices[0].message.content.strip()
        # 从返回中提取JSON
        import re as _re
        json_match = _re.search(r'\{[^{}]+\}', raw, _re.DOTALL)
        if json_match:
            data = json.loads(json_match.group())
            # 合理化校验
            if data.get("age") and (int(data["age"]) < 0 or int(data["age"]) > 150):
                data["age"] = 0
            if data.get("height") and (float(data["height"]) < 30 or float(data["height"]) > 250):
                data["height"] = 0
            if data.get("weight") and (float(data["weight"]) < 10 or float(data["weight"]) > 300):
                data["weight"] = 0
            return {"ok": True, "profile": data}
        return {"ok": False, "error": "无法从图片中提取结构化信息", "raw": raw}
    except Exception as e:
        return {"ok": False, "error": f"识别失败: {e}"}


# 定义请求模型
class FoodRecognitionRequest(BaseModel):
    food_input: str

class NutritionAnalysisRequest(BaseModel):
    food_name: str

class SuggestionRequest(BaseModel):
    user_info: UserInfo
    food_name: str

# 接口1：食物识别
@app.post("/api/recognize_food")
def recognize_food(request: FoodRecognitionRequest):
    food_name = food_analyzer.recognize_food(request.food_input)
    return {"food_name": food_name}

# 接口2：营养成分分析
@app.post("/api/analyze_nutrition")
def analyze_nutrition(request: NutritionAnalysisRequest):
    nutrition = food_analyzer.analyze_nutrition(request.food_name)
    return nutrition

# 接口3：个性化建议
@app.post("/api/personalized_suggestion")
def personalized_suggestion(request: SuggestionRequest):
    suggestion = food_analyzer.personalized_suggestion(request.user_info, request.food_name)
    return {"suggestion": suggestion}

# 接口4：通过图片识别食物
@app.post("/api/recognize_food_image")
async def recognize_food_image(food_image: UploadFile = File(...)):
    # 识别食物图片，用系统临时目录避免残留文件
    import tempfile
    contents = await food_image.read()
    tmp_path = None
    try:
        # 用系统级临时目录而非项目根目录，避免污染仓库
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
            tmp.write(contents)
            tmp_path = tmp.name
        food_name = food_analyzer.recognize_food_image(tmp_path)
    finally:
        if tmp_path:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
    return {"food_name": food_name}

# 接口5：检测冰箱食材
@app.post("/api/detect_fridge_ingredients")
async def detect_fridge_ingredients(request: Request):
    try:
        # 获取所有上传的文件，并按“食材组”分组处理
        form_data = await request.form()

        files_by_group: dict[int, list[tuple[int, UploadFile]]] = {}
        has_any_file = False

        for key, value in form_data.items():
            if not hasattr(value, "file"):
                continue

            has_any_file = True
            upload_file = value

            # 新格式：fridge_group_{groupIndex}_image_{imageIndex}
            m = re.match(r"^fridge_group_(\d+)_image_(\d+)$", key)
            if m:
                group_index = int(m.group(1))
                image_index = int(m.group(2))
            else:
                # 兼容旧格式：fridge_image_{i}（旧逻辑是一张图识别一组食材）
                m2 = re.match(r"^fridge_image_(\d+)$", key)
                if m2:
                    group_index = int(m2.group(1))
                    image_index = 0
                else:
                    # 未知 key，全部归到 group 0
                    group_index = 0
                    image_index = len(files_by_group.get(group_index, []))

            files_by_group.setdefault(group_index, []).append((image_index, upload_file))

        if not has_any_file:
            return {"error": "No files uploaded"}

        all_ingredients = []

        # 每个“食材组”一起交给大模型：同一组多张图片属于同一种食材
        for group_index in sorted(files_by_group.keys()):
            group_items = sorted(files_by_group[group_index], key=lambda x: x[0])
            group_image_b64: list[str] = []
            temp_paths: list[str] = []

            for image_index, file in group_items:
                image_path = f"temp_fridge_group_{group_index}_image_{image_index}.jpg"
                contents = await file.read()
                with open(image_path, "wb") as f:
                    f.write(contents)
                temp_paths.append(image_path)

                with open(image_path, "rb") as f:
                    image_data = f.read()
                base64_image = base64.b64encode(image_data).decode("utf-8")
                group_image_b64.append(base64_image)

            llm_prompt = (
                "以下所有图片都来自同一个框，且都属于同一种冰箱食材。"
                "请不要识别出多种不同食材，只识别这一组的食材名称。"
                "尽可能识别生产日期和保质期/截止日期（能识别就填，不能识别返回空字符串）。"
                "请只输出 JSON 数组，且数组长度必须为 1。"
                "唯一对象字段："
                "name（食材名称）、"
                "category（分类，必须是以下之一：水果、蔬菜、根茎类、坚果豆类、肉类、海鲜、乳制品、蛋类、主食、调味品、饮品、冷冻；不确定时填 未分类）、"
                "productionDate（YYYY-MM-DD 或空字符串）、"
                "expirationDate（YYYY-MM-DD 或空字符串）。"
                "不要输出任何其它文字。"
            )

            response = food_analyzer.client.chat.completions.create(
                model=LLM_CONFIG["model"],
                messages=[
                    {
                        "role": "user",
                        "content": (
                            [{"type": "text", "text": llm_prompt}]
                            + [
                                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}
                                for b64 in group_image_b64
                            ]
                        ),
                    }
                ],
                temperature=LLM_CONFIG["temperature"],
                timeout=LLM_CONFIG["timeout"],
            )

            content = response.choices[0].message.content or ""
            json_match = re.search(r"\[.*?\]", content, re.DOTALL)
            parsed_ok = False

            if json_match:
                try:
                    ingredients_arr = json.loads(json_match.group(0))
                    if isinstance(ingredients_arr, list) and ingredients_arr:
                        ing0 = ingredients_arr[0] if isinstance(ingredients_arr[0], dict) else {}
                        all_ingredients.append(
                            {
                                "name": ing0.get("name", "") or "未知食材",
                                "category": (ing0.get("category", "") or "未分类").strip() or "未分类",
                                "productionDate": ing0.get("productionDate", "") or "",
                                "expirationDate": ing0.get("expirationDate", "") or "",
                            }
                        )
                        parsed_ok = True
                except json.JSONDecodeError:
                    parsed_ok = False

            if not parsed_ok:
                # 最简单的兜底：尽量从文本里猜一个名字
                name_guess = ""
                for line in content.split("\n"):
                    line = line.strip()
                    if not line:
                        continue
                    if "name" in line and ":" in line:
                        parts = line.split(":", 1)
                        if len(parts) > 1:
                            name_guess = parts[1].strip().strip('"').strip("'")
                            break
                    if "食材" in line and ":" in line:
                        parts = line.split(":", 1)
                        if len(parts) > 1:
                            name_guess = parts[1].strip()
                            break
                if not name_guess:
                    name_guess = "未知食材"
                all_ingredients.append({"name": name_guess, "productionDate": "", "expirationDate": ""})

            # 删除临时文件
            for p in temp_paths:
                try:
                    os.remove(p)
                except Exception:
                    pass

        # 去重处理
        seen = set()
        unique_ingredients = []
        for ing in all_ingredients:
            name = ing.get("name", "")
            if name and name not in seen:
                seen.add(name)
                unique_ingredients.append(ing)
        
        # 计算食材状态
        for ing in unique_ingredients:
            if "expirationDate" in ing and ing["expirationDate"]:
                exp_date = ing["expirationDate"]
                today = datetime.now().strftime("%Y-%m-%d")
                try:
                    if exp_date < today:
                        ing["status"] = "expired"
                    elif exp_date == today or (datetime.strptime(exp_date, "%Y-%m-%d") - datetime.now()).days <= 5:
                        ing["status"] = "expiring"
                    else:
                        ing["status"] = "fresh"
                except:
                    ing["status"] = "fresh"
            else:
                ing["status"] = "fresh"
        
        return {"ingredients": unique_ingredients}
    except Exception as e:
        # 出错时返回空数组
        return {"ingredients": []}

# 接口6：生成食谱
@app.post("/api/generate_recipes")
async def generate_recipes(request: Request):
    try:
        data = await request.json()
        ingredients = data.get("ingredients", [])
        preferred_cuisine = data.get("preferred_cuisine", "中餐")
        dietary_restrictions = data.get("dietary_restrictions", "")
        cooking_skill = data.get("cooking_skill", "入门")
        
        # 构建食材列表
        ingredient_names = [ing.get("name", "") for ing in ingredients if ing.get("name")]
        
        if not ingredient_names:
            return {"recipes": []}
        
        available_ingredients_text = "、".join(ingredient_names)
        # 兜底用：不用所有食材也能生成“合理的”食谱
        chosen_ingredient_names = ingredient_names[: min(5, len(ingredient_names))]
        chosen_ingredients_text = "、".join(chosen_ingredient_names) if chosen_ingredient_names else available_ingredients_text
        
        # 构建提示词：严格格式 + 可解析 + 不输出多余内容
        prompt = f"""基于以下可用食材（不要求全部使用）：{available_ingredients_text}，生成{preferred_cuisine}食谱，考虑饮食禁忌：{dietary_restrictions}，适合{ cooking_skill }水平的人制作。
请只返回2个食谱，且严格按下面格式输出（每个字段都必须出现一次）：

菜名：
食材：
做法：

规则（非常重要）：
1) 「食材：」只写「做法」里会用到的材料（从上面可用食材中挑选），写到食材名即可；并且必须使用 Markdown 无序列表，每行一个：以 `- ` 开头
2) 「做法：」必须使用 Markdown 有序列表，每行一个步骤：以 `1. ` / `2. ` 这种格式开头；步骤内容必须能对应到上面的「食材」
3) 只允许在「食材：」和「做法：」下面写内容；不要输出任何其它段落/标题/前后缀/总结/备注
4) 食谱之间仅用下一段新的「菜名：」开始；不要使用 Markdown 标题（如##）、加粗菜名、分隔线
5) 不要输出任何代码块、JSON、表格
"""
        
        # 调用LLM生成食谱
        response = food_analyzer.client.chat.completions.create(
            model=LLM_CONFIG["model"],
            messages=[
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            temperature=LLM_CONFIG["temperature"],
            timeout=LLM_CONFIG["timeout"]
        )
        
        # 解析响应
        content = response.choices[0].message.content
        
        # 解析食谱，按照指定格式
        recipes = []
        
        try:
            # 按照格式解析（兼容半角/全角冒号）
            sections = re.split(r"菜名[:：]", content)
            for section in sections[1:]:  # 跳过第一个空部分
                if not section.strip():
                    continue
                
                recipe = {}
                
                # 提取菜名
                lines = section.split('\n')
                recipe['title'] = lines[0].strip() if lines else '未知食谱'
                
                # 提取食材
                ingredients_start = None
                for i, line in enumerate(lines):
                    if ('食材：' in line) or ('食材:' in line):
                        ingredients_start = i
                        break
                
                if ingredients_start is not None:
                    ingredients_lines = []
                    # 支持「食材：xxx」同一行的写法
                    if '食材：' in lines[ingredients_start]:
                        inline = lines[ingredients_start].split('食材：', 1)[-1].strip()
                    else:
                        inline = lines[ingredients_start].split('食材:', 1)[-1].strip()
                    if inline and inline != lines[ingredients_start].strip():
                        ingredients_lines.append(inline)
                    for i in range(ingredients_start + 1, len(lines)):
                        line = lines[i].strip()
                        if ('做法：' in line) or ('做法:' in line):
                            break
                        if _is_next_recipe_boundary_line(line):
                            break
                        if line:
                            ingredients_lines.append(line)
                    recipe['ingredients'] = _to_markdown_bullets(ingredients_lines)
                else:
                    recipe['ingredients'] = ''
                
                # 提取做法
                steps_start = None
                for i, line in enumerate(lines):
                    if ('做法：' in line) or ('做法:' in line):
                        steps_start = i
                        break
                
                if steps_start is not None:
                    steps_lines = []
                    # 支持「做法：1. xxx」同一行的写法
                    if '做法：' in lines[steps_start]:
                        inline = lines[steps_start].split('做法：', 1)[-1].strip()
                    else:
                        inline = lines[steps_start].split('做法:', 1)[-1].strip()
                    if inline and inline != lines[steps_start].strip():
                        steps_lines.append(inline)
                    for i in range(steps_start + 1, len(lines)):
                        line = lines[i]
                        if _is_next_recipe_boundary_line(line):
                            break
                        steps_lines.append(line.rstrip())
                    cleaned_steps_text = _strip_trailing_markdown_artifacts('\n'.join(steps_lines))
                    recipe['steps'] = _to_markdown_steps(cleaned_steps_text.split('\n'))
                else:
                    recipe['steps'] = ''
                
                # 确保食谱数据完整
                if recipe['title']:
                    recipes.append(recipe)
                    
        except Exception as e:
            # 如果解析失败，返回基于食材的简单食谱
            recipes = [
                {
                    "title": f"{chosen_ingredients_text}炒鸡蛋",
                    "ingredients": f"{chosen_ingredients_text}、鸡蛋、盐、糖",
                    "steps": f"1. {chosen_ingredients_text}洗净切块\n2. 鸡蛋打散\n3. 热锅倒油，炒鸡蛋盛出\n4. 锅中放油，炒{chosen_ingredients_text}出汁\n5. 加入炒好的鸡蛋，加盐糖调味\n6. 出锅即可"
                },
                {
                    "title": f"{chosen_ingredients_text}汤",
                    "ingredients": f"{chosen_ingredients_text}、葱花、盐、香油",
                    "steps": f"1. {chosen_ingredients_text}洗净切块\n2. 锅中加水烧开\n3. 加入{chosen_ingredients_text}煮5分钟\n4. 加盐调味\n5. 撒葱花，滴几滴香油即可"
                }
            ]
        
        # 若解析到的食谱不足，补齐（保证前端稳定展示）
        if len(recipes) < 2:
            fallback_ingredient_md = _to_markdown_bullets(chosen_ingredient_names)
            fallback_steps_md = _to_markdown_steps(
                [
                    f"准备食材：{chosen_ingredients_text}（可按口味加盐、油、葱姜蒜）",
                    "热锅少油，下主要食材翻炒/煮熟",
                    "按口味调味，出锅即可",
                ]
            )
            while len(recipes) < 2:
                recipes.append(
                    {
                        "title": f"{chosen_ingredients_text}家常做法（备选）",
                        "ingredients": fallback_ingredient_md,
                        "steps": fallback_steps_md,
                    }
                )

        # 确保返回至少一个食谱
        if not recipes:
            recipes = [
                {
                    "title": "推荐食谱",
                    "ingredients": _to_markdown_bullets(chosen_ingredient_names),
                    "steps": _to_markdown_steps(["准备所有食材", "根据个人喜好烹饪", "美味享用"])
                }
            ]
        
        return {"recipes": recipes}
    except Exception as e:
        # 出错时返回基于食材的默认食谱
        try:
            data = await request.json()
            ingredients = data.get("ingredients", [])
            ingredient_names = [ing.get("name", "") for ing in ingredients if ing.get("name")]
            chosen = ingredient_names[: min(5, len(ingredient_names))]
            ingredients_text = "、".join(chosen) if chosen else "食材"
        except:
            ingredients_text = "食材"
        
        return {"recipes": [
            {
                "title": f"{ingredients_text}料理",
                "ingredients": f"{ingredients_text}、盐、油",
                "steps": f"1. 准备{ingredients_text}\n2. 烹饪\n3. 享用"
            }
        ]}


class ExpirationAlertRequest(BaseModel):
    email: str
    expired_ingredients: List[str] = []
    expiring_ingredients: List[str] = []


@app.post("/api/send_expiration_alert")
def send_expiration_alert(request: ExpirationAlertRequest):
    result = email_module.send_expiration_alert(
        email=request.email,
        expired_ingredients=request.expired_ingredients,
        expiring_ingredients=request.expiring_ingredients
    )
    return result


# 多智能体 API 路由

class AgentRunRequest(BaseModel):
    wish:            str = ""
    health_info:     str = ""
    spending_info:   str = ""
    psychology_info: str = ""
    input:           str = ""


@app.get("/api/status")
async def get_agent_status():
    return {"ok": True, "running": _is_running, "has_results": _has_results}


@app.post("/api/run")
async def run_analysis(req: AgentRunRequest, request: Request):
    global _is_running, _has_results
    if not _orch:
        return {"ok": False, "error": "orchestrator not ready"}
    _is_running = True
    _has_results = False
    _broadcast({"type": "start"})
    # 传入当前登录用户ID，确保分析使用正确的用户数据
    user = _get_current_user_optional(request)
    uid = user["id"] if user else 0
    _orch.run(
        user_input=req.input,
        wish=req.wish,
        health_info=req.health_info,
        spending_info=req.spending_info,
        psychology_info=req.psychology_info,
        user_id=uid,
    )
    return {"ok": True}


@app.post("/api/abort")
async def abort_analysis():
    global _is_running
    if not _orch:
        return {"ok": False, "error": "orchestrator not ready"}
    _orch.abort()
    _is_running = False
    return {"ok": True}


class AgentChatMessage(BaseModel):
    role:    str
    content: str

class AgentChatRequest(BaseModel):
    history: list[AgentChatMessage]
    user_name: Optional[str] = None


def _build_user_context_for_chat(user_name, user_id=0):
    # 拼接用户信息 + 习惯画像作为 ChatAgent 上下文
    parts = []

    # 1. 数据库用户基础信息
    if user_name:
        profile = user_db.get_user_profile_for_agent(user_name)
        if profile and "未找到" not in profile:
            parts.append(f"【用户基础信息】{profile}")

    # 2. 当前用户的习惯画像（按 user_id 隔离）
    if _orch and user_id:
        _orch.habits.set_user(user_id)
        habit_summary = _orch.habits.summary_for_prompt()
        if habit_summary:
            parts.append(habit_summary)

    return "\n\n".join(parts)


@app.post("/api/chat")
async def chat_with_ai(req: AgentChatRequest, request: Request):
    if not _chat:
        return {"reply": "服务未就绪，请稍后重试", "ready": False, "summary": None}
    history = [{"role": m.role, "content": m.content} for m in req.history]

    # 从 token 获取当前登录用户（不再依赖 req.user_name 或 list_all_users）
    auth_user = _get_current_user_optional(request)
    target_user = auth_user
    if not target_user and req.user_name:
        target_user = user_db.get_user_by_name_exact(req.user_name)
    try:
        role = user_db.classify_user_role(target_user.get("age") if target_user else None)
        _chat.set_user_role(role)
    except Exception:
        pass

    # 将用户画像注入为 system 消息
    user_name = target_user.get("name", "") if target_user else (req.user_name or "")
    user_uid = target_user.get("id", 0) if target_user else 0
    user_ctx = _build_user_context_for_chat(user_name, user_id=user_uid)
    if user_ctx:
        history.insert(0, {
            "role": "system",
            "content": (
                "以下是该用户已保存的完整信息，你必须了解并在对话中主动运用这些信息。"
                "当用户询问自己的信息（如姓名、年龄、个性化需求等）时，直接从下方信息中回答，不要说'看不到'或'没有记录'。"
                "在收集需求时，如果下方信息已包含相关内容（如饮食禁忌、健康状况），可以直接引用确认，无需重复询问。\n\n"
                + user_ctx
            )
        })

    loop = asyncio.get_running_loop()
    display, ready_data = await loop.run_in_executor(
        None, _chat.reply, history
    )
    return {
        "reply":   display,
        "ready":   ready_data is not None,
        "summary": ready_data,
    }


@app.post("/api/chat/extract")
async def chat_extract_summary(req: Request):
    # 从对话历史提取结构化信息
    body = await req.json()
    history = body.get("history", [])
    if not history:
        return {"summary": None}
    # 拼接所有用户消息
    user_msgs = [m["content"] for m in history if m.get("role") == "user"]
    if not user_msgs:
        return {"summary": None}
    combined = "；".join(user_msgs)
    # 用 ChatAgent 或直接用 LLM 提取
    extract_prompt = (
        f"用户在对话中说了以下内容：\n\n{combined}\n\n"
        "请从中提取以下信息，严格按JSON格式返回，缺失的字段用空字符串：\n"
        '{"wish": "今日愿望/想吃什么", "health_info": "身体状况/疾病/禁忌", '
        '"spending_info": "消费/预算情况", "psychology_info": "心理/情绪状态"}\n'
        "只返回JSON，不要其他文字。"
    )
    try:
        if _chat:
            raw = _chat.call_once(extract_prompt, temperature=0.1)
        else:
            return {"summary": {"wish": combined, "health_info": "", "spending_info": "", "psychology_info": ""}}
        # 解析JSON
        import re as _re
        m = _re.search(r'\{[^{}]+\}', raw)
        if m:
            data = json.loads(m.group())
            return {"summary": data}
        return {"summary": {"wish": combined, "health_info": "", "spending_info": "", "psychology_info": ""}}
    except Exception:
        return {"summary": {"wish": combined, "health_info": "", "spending_info": "", "psychology_info": ""}}


@app.get("/api/habits")
async def get_habits(request: Request):
    if not _orch:
        return {}
    user = _get_current_user_optional(request)
    if user:
        _orch.habits.set_user(user["id"])
    return _orch.habits.get_all()


class HabitUpdateRequest(BaseModel):
    section: str
    field:   str
    action:  str
    value:   str


@app.patch("/api/habits")
async def update_habits(req: HabitUpdateRequest, request: Request):
    if not _orch:
        return {"ok": False}
    user = _get_current_user_optional(request)
    if user:
        _orch.habits.set_user(user["id"])
    data = _orch.habits.data

    if req.section == "dietary" and req.field in ("likes", "dislikes", "restrictions"):
        lst = data["dietary"][req.field]
        if req.action == "add" and req.value and req.value not in lst:
            lst.append(req.value)
        elif req.action == "remove" and req.value in lst:
            lst.remove(req.value)
    elif req.section == "dietary" and req.field == "budget_preference":
        if req.action == "add":
            data["dietary"]["budget_preference"] = req.value
        elif req.action == "remove":
            data["dietary"]["budget_preference"] = ""
    elif req.section == "language" and req.field == "notes":
        lst = data["language"]["notes"]
        if req.action == "add" and req.value and req.value not in lst:
            lst.append(req.value)
        elif req.action == "remove" and req.value in lst:
            lst.remove(req.value)

    _orch.habits.save()
    return {"ok": True, "habits": _orch.habits.get_all()}


@app.get("/api/events")
async def event_stream(request: Request):
    client_queue: asyncio.Queue = asyncio.Queue(maxsize=200)
    with _clients_lock:
        _sse_clients.append(client_queue)

    async def stream() -> AsyncGenerator[str, None]:
        try:
            yield f"data: {json.dumps({'type': 'connected'}, ensure_ascii=False)}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    payload = await asyncio.wait_for(client_queue.get(), timeout=25.0)
                    yield f"data: {payload}\n\n"
                except asyncio.TimeoutError:
                    yield "data: {\"type\":\"ping\"}\n\n"
        finally:
            with _clients_lock:
                if client_queue in _sse_clients:
                    _sse_clients.remove(client_queue)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@app.get("/api/recipe")
async def get_agent_recipe():
    if not _orch:
        return {"ok": False, "recipe": None}
    entry = _orch.blackboard.get_latest_by_agent("recipe")
    return {"ok": True, "content": entry.content if entry else None}


@app.get("/api/shopping")
async def get_agent_shopping():
    if not _orch:
        return {"ok": False, "shopping": None}
    entry = _orch.blackboard.get_latest_by_agent("shopping")
    return {"ok": True, "content": entry.content if entry else None}


@app.get("/api/matrix")
async def get_matrix():
    if not _orch:
        return {"ok": False, "matrix": None}
    entry = _orch.blackboard.get_latest_by_type("matrix")
    return {"ok": True, "content": entry.content if entry else None}


@app.get("/api/letter")
async def get_letter():
    if not _orch:
        return {"ok": False, "letter": None}
    entry = _orch.blackboard.get_latest_by_type("letter")
    return {"ok": True, "content": entry.content if entry else None}


@app.get("/api/debate")
async def get_debate():
    if not _orch:
        return {"ok": False, "entries": []}
    debate_agents = {"health", "frugal", "psychology", "recipe", "host"}
    debate_types  = {"rebuttal", "compromise", "proposal", "summary", "matrix", "intervene"}
    entries = [
        {"agent": e.agent, "entry_type": e.entry_type, "content": e.content,
         "round_num": getattr(e, "round_num", 2)}
        for e in _orch.blackboard.get_all()
        if e.agent in debate_agents and e.entry_type in debate_types
    ]
    return {"ok": True, "entries": entries[:20]}


@app.get("/api/blackboard-full")
async def get_blackboard_full():
    if not _orch:
        return {"ok": False, "entries": []}
    entries = [
        {
            "agent": e.agent,
            "entry_type": e.entry_type,
            "content": e.content,
            "intent": e.intent,
            "targets": e.targets,
            "timestamp": e.timestamp,
        }
        for e in _orch.blackboard.get_all()
    ]
    return {"ok": True, "entries": entries}


@app.get("/api/matrix-dict")
async def get_matrix_dict():
    if not _orch:
        return {"ok": False, "data": None}
    d = _orch.matrix.to_dict()
    if not d.get("proposals"):
        return {"ok": False, "data": None}
    return {"ok": True, "data": d}


@app.get("/api/tool-trace")
async def get_tool_trace():
    if not _orch:
        return {"ok": False, "data": None}
    return {"ok": True, "data": _orch.collect_tool_trace()}


@app.get("/api/health-summary")
async def get_health_summary():
    if not _orch:
        return {"ok": False, "content": None}
    entries  = _orch.blackboard.get_by_agent("health")
    proposal = next((e for e in entries if e.entry_type == "proposal"), None)
    return {"ok": True, "content": proposal.content if proposal else None}


@app.get("/api/agent-config")
async def get_agent_config():
    from python.modules.agent_config import (
        FRUGAL_API_CONFIG, HEALTH_API_CONFIG, PSYCHOLOGY_API_CONFIG,
        HOST_API_CONFIG, RECIPE_API_CONFIG, SHOPPING_API_CONFIG,
    )
    def mask(cfg):
        key = cfg.get("api_key", "")
        return {**cfg, "api_key": key[:8] + "..." if len(key) > 8 else "***"}
    return {
        "frugal":     mask(FRUGAL_API_CONFIG),
        "health":     mask(HEALTH_API_CONFIG),
        "psychology": mask(PSYCHOLOGY_API_CONFIG),
        "host":       mask(HOST_API_CONFIG),
        "recipe":     mask(RECIPE_API_CONFIG),
        "shopping":   mask(SHOPPING_API_CONFIG),
    }


# 分析历史 API

class AnalysisSaveRequest(BaseModel):
    wish:           str = ""
    user_input:     str = ""
    chat_history:   list = []
    health_summary: str = ""
    debate:         list = []
    matrix:         str = ""
    letter:         str = ""
    recipe:         str = ""
    shopping:       str = ""
    tracer_steps:   list = []
    graph_state:    dict = {}


@app.post("/api/analysis/save")
async def save_analysis(req: AnalysisSaveRequest, request: Request):
    try:
        user = _get_current_user_optional(request)
        uid = user["id"] if user else 0
        new_id = user_db.save_analysis(req.dict(), user_id=uid)
        return {"ok": True, "id": new_id}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.get("/api/analysis/list")
async def list_analyses(limit: int = 10, request: Request = None):
    user = _get_current_user_optional(request) if request else None
    uid = user["id"] if user else 0
    rows = user_db.list_analyses(limit, user_id=uid)
    return {"ok": True, "items": rows}


@app.get("/api/analysis/latest")
async def get_latest_analysis(request: Request):
    user = _get_current_user_optional(request)
    uid = user["id"] if user else 0
    record = user_db.get_latest_analysis(user_id=uid)
    if not record:
        return {"ok": False, "data": None}
    return {"ok": True, "data": record}


@app.get("/api/analysis/{analysis_id}")
async def get_analysis(analysis_id: int, request: Request):
    user = _get_current_user_optional(request)
    uid = user["id"] if user else 0
    record = user_db.get_analysis(analysis_id, user_id=uid)
    if not record:
        return {"ok": False, "data": None}
    return {"ok": True, "data": record}


# 分析仪表盘聚合 API

_AGENT_DISPLAY = {
    "health": "健康顾问", "frugal": "节约顾问",
    "psychology": "心理顾问", "host": "主持人",
    "recipe": "食谱专家", "shopping": "采购助手",
    "system": "系统",
}

# 文本立场检测（关键词）

_KW_OBJECT  = ["反对", "不宜", "不建议", "不应", "不适合", "存在隐患", "需要注意",
               "有风险", "过量", "过多", "禁忌", "不可", "慎用", "应避免", "担忧",
               "偏高", "超标", "不足", "缺乏", "可能导致", "警惕"]
_KW_SUPPORT = ["同意", "赞成", "认可", "很好", "合理", "符合", "满足", "已考虑",
               "没有问题", "无异议", "充分", "到位", "PASS"]
_KW_REFINE  = ["建议调整", "可以改为", "替换", "修改", "优化", "微调", "折中",
               "换一种", "减少", "增加", "补充", "兼顾", "妥协", "平衡"]


def _detect_stance(content, entry_type=""):
    # 关键词判定立场
    if not content:
        return "propose"
    text = content[:500]
    obj_hits = sum(1 for kw in _KW_OBJECT if kw in text)
    sup_hits = sum(1 for kw in _KW_SUPPORT if kw in text)
    ref_hits = sum(1 for kw in _KW_REFINE if kw in text)
    scores = {"object": obj_hits, "support": sup_hits, "refine": ref_hits}
    best = max(scores, key=scores.get)
    if scores[best] == 0:
        # 无明确关键词，按 entry_type 推断
        _type_map = {"rebuttal": "object", "compromise": "refine", "evaluate": "object",
                     "proposal": "propose", "summary": "support", "letter": "support"}
        return _type_map.get(entry_type, "propose")
    return best


def _extract_dishes(content):
    # 从文本提取菜品名称
    if not content:
        return []
    dishes = []
    _stop = {"食谱", "蔬菜", "分类", "建议", "方案", "步骤", "调味", "维生素",
             "蛋白质", "碳水", "脂肪", "膳食", "营养", "热量", "纤维", "顾问",
             "用户", "老人", "辩论", "黑板", "食材", "系统", "知识库", "摘要",
             "冲突", "焦点", "裁定", "执行", "层面", "综合", "情感", "心理",
             "策略", "原则", "技巧", "限量", "控制", "指南", "禁忌", "推荐"}
    # 单纯食材名（非菜品）
    _ingredients = {"鸡蛋", "牛奶", "豆腐", "菠菜", "番茄", "芹菜", "白菜", "青菜",
                    "猪肉", "牛肉", "鸡肉", "鱼肉", "虾仁", "大米", "面粉", "食盐",
                    "酱油", "白糖", "花生", "黄豆", "绿豆", "红豆", "玉米", "土豆",
                    "萝卜", "南瓜", "冬瓜", "黄瓜", "苹果", "香蕉", "橙子", "葡萄"}

    def _valid(name: str) -> bool:
        if len(name) < 3:
            return False
        if any(k in name for k in _stop):
            return False
        if name in _ingredients:
            return False
        return True

    # 高优先级：【食谱N】菜名 或 【菜名】
    for m in re.finditer(r"【(?:食谱\s*\d+[】]?\s*)?([^】]{2,10})】", content):
        name = m.group(1).strip()
        if _valid(name):
            dishes.append(name)
    # 「菜名」
    for m in re.finditer(r"「([^」]{2,10})」", content):
        if _valid(m.group(1)):
            dishes.append(m.group(1))
    # 方案X: 菜名
    for m in re.finditer(r"方案[A-Z一二三四五1-5]?[：:]\s*([\u4e00-\u9fff]{3,10})", content):
        name = m.group(1).rstrip("，。、；")
        if _valid(name):
            dishes.append(name)
    # 带后缀的菜名（要求≥4字，避免"炒菜""煮面"这类泛称）
    _dish_suffixes = "蛋花汤|排骨汤|鸡汤|鱼汤|肉汤|菜汤|米粥|杂粮粥|炒饭|蛋炒饭|蒸蛋|煎蛋"
    _short_suffixes = "汤|粥|羹|煲|锅|盅"
    for m in re.finditer(rf"([\u4e00-\u9fff]{{2,5}}(?:{_dish_suffixes}))", content):
        if _valid(m.group(1)):
            dishes.append(m.group(1))
    for m in re.finditer(rf"([\u4e00-\u9fff]{{3,6}}(?:{_short_suffixes}))", content):
        name = m.group(1)
        if len(name) >= 4 and _valid(name):
            dishes.append(name)

    return list(dict.fromkeys(dishes))[:8]  # 去重保序，每个entry最多8个


# 图1: 雷达图数据

def _parse_matrix_markdown(md_text):
    # 从 Markdown 表格提取决策矩阵数据
    if not md_text or not isinstance(md_text, str):
        return None
    lines = [l.strip() for l in md_text.strip().splitlines() if l.strip()]

    header_line = None
    header_idx = -1
    for i, line in enumerate(lines):
        if line.startswith("|") and "方案" in line:
            header_line = line
            header_idx = i
            break
    if not header_line:
        return None

    cols = [c.strip() for c in header_line.split("|") if c.strip()]
    if len(cols) < 3:
        return None
    dimensions = cols[1:-1]

    weights = {}
    for line in lines:
        if "维度权重" in line:
            pairs = re.findall(r"([\u4e00-\u9fff]+度?)\((\d+)%\)", line)
            for dim_name, pct in pairs:
                matched_dim = next((d for d in dimensions if dim_name in d or d in dim_name), None)
                if matched_dim:
                    weights[matched_dim] = int(pct) / 100
            break
    if not weights:
        default_w = {"营养均衡度": 0.25, "健康合规性": 0.25, "食材利用率": 0.20,
                      "心理接受度": 0.15, "实操便捷度": 0.15}
        weights = {d: default_w.get(d, 0.20) for d in dimensions}

    proposals = []
    best_name = None
    for line in lines:
        if "推荐方案" in line:
            m = re.search(r"推荐方案[：:]\s*(.+?)（", line)
            if m:
                best_name = m.group(1).strip()
            break

    for line in lines[header_idx + 2:]:
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.split("|") if c.strip()]
        if len(cells) < len(cols):
            continue
        name = cells[0]
        scores_raw = cells[1:-1]
        total_raw = cells[-1].replace("*", "")
        try:
            scores = [float(s) if s != "-" else 0.0 for s in scores_raw]
            total = float(total_raw)
        except ValueError:
            continue
        proposals.append({"name": name, "scores": scores, "total": total,
                          "selected": (name == best_name) if best_name else False})
    if not proposals:
        return None
    if not any(p["selected"] for p in proposals):
        proposals[0]["selected"] = True
    return {"dimensions": dimensions, "weights": [weights.get(d, 0.20) for d in dimensions],
            "proposals": proposals}


# 图2: Agent 交互气泡图

def _build_bubble(entries, tracer_steps=None):
    # 构建 Agent 交互气泡图
    if not entries:
        return None

    # 1. 构建 PASS 集合和发言计数
    pass_agents: set[str] = set()
    active_count: dict[str, int] = {}  # agent -> 实际发言次数
    if tracer_steps:
        for step in tracer_steps:
            agent = step.get("agent", "")
            event = step.get("event", "")
            if event == "pass":
                pass_agents.add(agent)
            elif event == "done" and agent:
                active_count[agent] = active_count.get(agent, 0) + 1
            elif event == "thinking" and agent:
                # thinking 也算一次活动（done 可能不含 agent）
                active_count[agent] = active_count.get(agent, 0)

    # 2. 遍历条目：统计字数 + 内容立场检测
    agent_stats: dict[str, dict] = {}
    # 只统计辩论阶段的 agent（排除 system / user）
    _debate_agents = {"health", "frugal", "psychology", "recipe", "host", "shopping"}

    for e in entries:
        agent = e.get("agent", "")
        if agent not in _debate_agents:
            continue
        if agent not in agent_stats:
            agent_stats[agent] = {"word_count": 0, "stances": {}, "mentioned_agents": set()}
        content = e.get("content", "")
        agent_stats[agent]["word_count"] += len(content)

        stance = _detect_stance(content, e.get("entry_type", ""))
        agent_stats[agent]["stances"][stance] = agent_stats[agent]["stances"].get(stance, 0) + 1

        # 内容提及其他 agent → 真实交互链接
        agent_cn = {"健康": "health", "节约": "frugal", "心理": "psychology",
                    "主持": "host", "食谱": "recipe", "购物": "shopping", "采购": "shopping"}
        for cn_name, ag_id in agent_cn.items():
            if cn_name in content and ag_id != agent:
                agent_stats[agent]["mentioned_agents"].add(ag_id)

    if not agent_stats:
        return None

    # 3. 构建节点
    nodes = []
    max_wc = max((s["word_count"] for s in agent_stats.values()), default=1) or 1
    for idx, (agent, stats) in enumerate(agent_stats.items()):
        stances = stats["stances"]
        dominant = max(stances, key=stances.get) if stances else "propose"
        symbol_size = 30 + (stats["word_count"] / max_wc) * 50
        was_pass = agent in pass_agents
        nodes.append({
            "name": agent,
            "display": _AGENT_DISPLAY.get(agent, agent),
            "symbolSize": round(symbol_size, 1),
            "word_count": stats["word_count"],
            "active_count": active_count.get(agent, 0),
            "stance_distribution": stances,
            "dominant_stance": dominant,
            "had_pass": was_pass,
            "category": idx,
        })

    # 4. 构建链接 —— 基于内容中提及其他 Agent 的关系
    link_counts: dict[tuple, int] = {}
    for agent, stats in agent_stats.items():
        for target in stats["mentioned_agents"]:
            if target in agent_stats:
                pair = (agent, target)
                link_counts[pair] = link_counts.get(pair, 0) + 1
    links = [{"source": s, "target": t, "value": v} for (s, t), v in link_counts.items()]

    return {"nodes": nodes, "links": links}


# 图3: 辩论态度流转桑基图

def _build_attitude_sankey(entries, tracer_steps=None):
    # 辩论态度流转桑基图
    if not entries:
        return None

    _debate_agents = {"health", "frugal", "psychology", "recipe"}
    STANCE_LABELS = {"propose": "提案", "object": "反对", "support": "认可", "refine": "修正"}

    # 构建 PASS 信息
    pass_set: set[tuple[str, int]] = set()
    if tracer_steps:
        for step in tracer_steps:
            if step.get("event") == "pass" and step.get("phase") == "debate":
                pass_set.add((step.get("agent", ""), step.get("round", 0)))

    # 优先从 tracer_steps 获取真实轮次
    # 注意: phase/action/round 只在 "thinking" 事件中存在，"done" 事件没有这些字段
    agent_round_from_tracer: dict[str, list[tuple[int, str]]] = {}
    if tracer_steps:
        # 先收集 thinking 事件中的元数据
        step_meta: dict[str, dict] = {}  # step_id -> {phase, action, round, agent}
        for step in tracer_steps:
            sid = step.get("id", "")
            if step.get("event") == "thinking" and sid:
                step_meta[sid] = {
                    "agent": step.get("agent", ""),
                    "phase": step.get("phase", ""),
                    "action": step.get("action", ""),
                    "round": step.get("round", 0) or 0,
                }
        # 再用 done/pass 事件配对（用相同 step_id），或直接用 thinking 事件
        for step in tracer_steps:
            sid = step.get("id", "")
            event = step.get("event", "")
            # 直接用 thinking 事件（它包含所有元数据）
            if event == "thinking":
                agent = step.get("agent", "")
                phase = step.get("phase", "")
                if agent not in _debate_agents:
                    continue
                if phase not in ("proposals", "debate", "psychology"):
                    continue
                rnd = step.get("round", 0) or 0
                action = step.get("action", "")
                if rnd < 1:
                    continue
                if agent not in agent_round_from_tracer:
                    agent_round_from_tracer[agent] = []
                # 检查对应的 done 事件是否是 pass
                is_pass = False
                for s2 in tracer_steps:
                    if s2.get("id") == sid and s2.get("event") == "pass":
                        is_pass = True
                        break
                agent_round_from_tracer[agent].append((rnd, "support" if is_pass else action))

    # 收集每个 agent 每轮的态度
    agent_round_stance: dict[str, dict[int, str]] = {}
    max_round = 0

    if agent_round_from_tracer:
        # 用 tracer 的真实 round 数据（最准确）
        _action_to_stance = {"proposal": "propose", "rebuttal": "object",
                             "compromise": "refine", "intervene": "refine",
                             "summary": "support", "evaluate": "object"}
        for agent, steps_list in agent_round_from_tracer.items():
            agent_round_stance[agent] = {}
            for rnd, action in steps_list:
                if rnd > max_round:
                    max_round = rnd
                stance = _action_to_stance.get(action, action)
                if stance in ("support", "object", "refine", "propose"):
                    agent_round_stance[agent][rnd] = stance
    else:
        # 降级：从 debate entries 推断轮次
        # 如果所有 round_num 相同（旧数据的问题），按出场顺序分配轮次
        debate_entries = [e for e in entries if e.get("agent", "") in _debate_agents]
        round_nums = set(e.get("round_num", 0) for e in debate_entries)
        all_same_round = len(round_nums) <= 1

        if all_same_round and debate_entries:
            # 按 entry_type 和顺序推断阶段
            _type_order = {"proposal": 1, "rebuttal": 2, "compromise": 3,
                           "summary": 4, "evaluate": 3, "intervene": 2}
            agent_seq: dict[str, list] = {}
            for e in debate_entries:
                agent = e.get("agent", "")
                if agent not in agent_seq:
                    agent_seq[agent] = []
                agent_seq[agent].append(e)

            for agent, elist in agent_seq.items():
                agent_round_stance[agent] = {}
                for i, e in enumerate(elist):
                    rnd = _type_order.get(e.get("entry_type", ""), 1) + (i // 2)
                    rnd = min(rnd, 4)
                    if rnd > max_round:
                        max_round = rnd
                    if (agent, rnd) in pass_set:
                        agent_round_stance[agent][rnd] = "support"
                    else:
                        stance = _detect_stance(e.get("content", ""), e.get("entry_type", ""))
                        agent_round_stance[agent][rnd] = stance
        else:
            for e in debate_entries:
                agent = e.get("agent", "")
                rnd = e.get("round_num", 0) or 0
                if rnd < 1 or rnd > 7:
                    continue
                if rnd > max_round:
                    max_round = rnd
                if agent not in agent_round_stance:
                    agent_round_stance[agent] = {}
                if (agent, rnd) in pass_set:
                    agent_round_stance[agent][rnd] = "support"
                else:
                    stance = _detect_stance(e.get("content", ""), e.get("entry_type", ""))
                    agent_round_stance[agent][rnd] = stance

    if not agent_round_stance or max_round < 1:
        return None

    # 限制只看辩论轮次（1-4）
    debate_max = min(max_round, 4)

    # 构建桑基节点：每个 (agent, round, stance) 组合
    nodes_set = set()
    links_map: dict[tuple[str, str], int] = {}

    for agent, rounds_data in agent_round_stance.items():
        agent_cn = _AGENT_DISPLAY.get(agent, agent)
        prev_node = None
        for rnd in range(1, debate_max + 1):
            stance = rounds_data.get(rnd)
            if stance is None:
                continue
            stance_cn = STANCE_LABELS.get(stance, stance)
            node_name = f"R{rnd} {agent_cn}-{stance_cn}"
            nodes_set.add(node_name)
            if prev_node and prev_node != node_name:
                key = (prev_node, node_name)
                links_map[key] = links_map.get(key, 0) + 1
            prev_node = node_name

        # 最后一个节点连到"最终共识"
        if prev_node:
            nodes_set.add("最终共识")
            key = (prev_node, "最终共识")
            links_map[key] = links_map.get(key, 0) + 1

    if not nodes_set or not links_map:
        return None

    nodes = [{"name": n} for n in sorted(nodes_set)]
    links = [{"source": s, "target": t, "value": v} for (s, t), v in links_map.items()
             if s != t]

    return {"nodes": nodes, "links": links}


# 图4: Agent 立场对比柱状图

def _build_stance_bars(entries, tracer_steps=None):
    if not entries:
        return None

    _debate_agents = ["health", "frugal", "psychology", "recipe", "host"]

    # 构建 PASS set
    pass_set: set[tuple[str, int]] = set()
    if tracer_steps:
        for step in tracer_steps:
            if step.get("event") == "pass":
                pass_set.add((step.get("agent", ""), step.get("round", 0)))

    # 统计
    stance_counts: dict[str, dict[str, int]] = {}
    for agent in _debate_agents:
        stance_counts[agent] = {"propose": 0, "object": 0, "support": 0, "refine": 0}

    for e in entries:
        agent = e.get("agent", "")
        if agent not in stance_counts:
            continue
        rnd = e.get("round_num", 0) or 0
        if (agent, rnd) in pass_set:
            stance_counts[agent]["support"] += 1
        else:
            stance = _detect_stance(e.get("content", ""), e.get("entry_type", ""))
            if stance in stance_counts[agent]:
                stance_counts[agent][stance] += 1

    # 过滤掉全零的 agent
    active_agents = [a for a in _debate_agents if sum(stance_counts[a].values()) > 0]
    if not active_agents:
        return None

    return {
        "agents": [_AGENT_DISPLAY.get(a, a) for a in active_agents],
        "agent_ids": active_agents,
        "stances": {
            "propose": {"name": "提案", "color": "#3b82f6",
                        "data": [stance_counts[a]["propose"] for a in active_agents]},
            "object":  {"name": "反对", "color": "#ef4444",
                        "data": [stance_counts[a]["object"] for a in active_agents]},
            "support": {"name": "认可/PASS", "color": "#22c55e",
                        "data": [stance_counts[a]["support"] for a in active_agents]},
            "refine":  {"name": "修正", "color": "#a855f7",
                        "data": [stance_counts[a]["refine"] for a in active_agents]},
        },
    }


# 图5: 方案演化流桑基图

def _build_proposal_flow(entries):
    # 方案演化流桑基图
    if not entries:
        return None

    _phase_agents = {
        "initial": {"health", "frugal"},
        "debate":  {"health", "frugal", "psychology", "recipe", "host"},
        "final":   {"recipe"},
    }

    # 按阶段提取菜品
    initial_dishes: list[str] = []
    debate_dishes: dict[str, list[str]] = {}  # agent_cn -> dishes
    final_dishes: list[str] = []

    # 找到最后一个 recipe entry 的索引作为"最终"标记
    last_recipe_idx = -1
    for i in range(len(entries) - 1, -1, -1):
        if entries[i].get("agent") == "recipe":
            last_recipe_idx = i
            break
    # 也把倒数第二个 recipe 算"最终"（可能有修正后的版本）
    second_last_recipe_idx = -1
    for i in range(last_recipe_idx - 1, -1, -1):
        if entries[i].get("agent") == "recipe":
            second_last_recipe_idx = i
            break

    seen_initial: set[str] = set()

    for idx, e in enumerate(entries):
        agent = e.get("agent", "")
        etype = e.get("entry_type", "")
        content = e.get("content", "")
        dishes = _extract_dishes(content)
        if not dishes:
            continue

        # 判断阶段
        is_initial = etype == "proposal" and agent in {"health", "frugal"} and agent not in seen_initial
        is_final = idx in (last_recipe_idx, second_last_recipe_idx) and agent == "recipe"

        if is_initial:
            seen_initial.add(agent)
            agent_cn = _AGENT_DISPLAY.get(agent, agent)
            for d in dishes[:3]:
                tag = f"{agent_cn}: {d}"
                if tag not in initial_dishes:
                    initial_dishes.append(tag)
        elif is_final:
            for d in dishes[:4]:
                tag = f"最终: {d}"
                if tag not in final_dishes:
                    final_dishes.append(tag)
        else:
            agent_cn = _AGENT_DISPLAY.get(agent, agent)
            if agent_cn not in debate_dishes:
                debate_dishes[agent_cn] = []
            for d in dishes[:3]:
                if d not in debate_dishes[agent_cn]:
                    debate_dishes[agent_cn].append(d)

    if not initial_dishes and not final_dishes:
        return None

    # 构建桑基：初始提案 → 辩论中被提及 → 最终方案
    nodes_set = set()
    links: list[dict] = []

    # 收集辩论中提及的所有菜品（去重）
    debate_all = set()
    for agent_cn, dlist in debate_dishes.items():
        for d in dlist:
            debate_all.add(f"辩论: {d}")

    for n in initial_dishes:
        nodes_set.add(n)
    for n in debate_all:
        nodes_set.add(n)
    for n in final_dishes:
        nodes_set.add(n)

    if not nodes_set:
        return None

    # 初始 → 辩论（如果辩论中提到了类似的菜名就连上）
    for init_tag in initial_dishes:
        init_dish = init_tag.split(": ", 1)[-1] if ": " in init_tag else init_tag
        matched = False
        for debate_tag in debate_all:
            debate_dish = debate_tag.split(": ", 1)[-1]
            # 模糊匹配：至少2个汉字相同
            common = sum(1 for c in init_dish if c in debate_dish and '\u4e00' <= c <= '\u9fff')
            if common >= 2 or init_dish in debate_dish or debate_dish in init_dish:
                links.append({"source": init_tag, "target": debate_tag, "value": 1})
                matched = True
        if not matched and final_dishes:
            # 没进入辩论，直接连到最终
            links.append({"source": init_tag, "target": final_dishes[0], "value": 1})

    # 辩论 → 最终
    for debate_tag in debate_all:
        debate_dish = debate_tag.split(": ", 1)[-1]
        matched = False
        for final_tag in final_dishes:
            final_dish = final_tag.split(": ", 1)[-1]
            common = sum(1 for c in debate_dish if c in final_dish and '\u4e00' <= c <= '\u9fff')
            if common >= 2 or debate_dish in final_dish or final_dish in debate_dish:
                links.append({"source": debate_tag, "target": final_tag, "value": 1})
                matched = True
        if not matched and final_dishes:
            # 辩论中被淘汰的菜品，也连一条虚线到最终（value 小）
            nodes_set.add("淘汰")
            links.append({"source": debate_tag, "target": "淘汰", "value": 1})

    if not links:
        return None

    nodes = [{"name": n} for n in sorted(nodes_set)]
    return {"nodes": nodes, "links": links}


# 架构展示数据聚合

_PHASE_META = [
    {"id": "proposals",  "label": "初始提案",     "icon": "lightbulb",     "agents": ["health", "frugal"]},
    {"id": "debate",     "label": "动态辩论",     "icon": "forum",         "agents": ["health", "frugal", "psychology", "recipe", "host"]},
    {"id": "psychology", "label": "心理介入",     "icon": "psychology",    "agents": ["psychology"]},
    {"id": "scoring",    "label": "量化评分",     "icon": "scoreboard",    "agents": ["health", "frugal", "psychology", "recipe"]},
    {"id": "matrix",     "label": "决策矩阵",     "icon": "grid_on",       "agents": ["host"]},
    {"id": "letter",     "label": "家书执笔",     "icon": "mail",          "agents": ["psychology"]},
    {"id": "recipes",    "label": "食谱推荐",     "icon": "restaurant",    "agents": ["recipe", "health", "frugal"]},
    {"id": "reflection", "label": "反思检查",     "icon": "shield",        "agents": ["system", "recipe"]},
    {"id": "shopping",   "label": "购物清单",     "icon": "shopping_cart", "agents": ["shopping", "frugal"]},
]


def _build_phase_timeline(tracer_steps):
    # 提取工作流时间线
    if not tracer_steps:
        return None
    phases = []
    # 收集 phase 事件
    for step in tracer_steps:
        if step.get("event") == "phase" and step.get("phase") != "input":
            phase_id = step.get("phase", "")
            label = step.get("label", "")
            ts = step.get("timestamp", 0)
            phases.append({"id": phase_id, "label": label, "timestamp": ts})
    if not phases:
        return None
    # 补充元数据
    meta_map = {m["id"]: m for m in _PHASE_META}
    result = []
    for i, p in enumerate(phases):
        meta = meta_map.get(p["id"], {})
        # 计算持续时间
        duration = (phases[i + 1]["timestamp"] - p["timestamp"]) if i < len(phases) - 1 else 0
        # 统计该阶段的 agent 活动次数
        agent_counts: dict[str, int] = {}
        for step in tracer_steps:
            if step.get("event") == "thinking":
                s_phase = step.get("phase", "")
                if s_phase == p["id"]:
                    ag = step.get("agent", "")
                    agent_counts[ag] = agent_counts.get(ag, 0) + 1
        result.append({
            "id": p["id"],
            "label": p["label"] or meta.get("label", p["id"]),
            "icon": meta.get("icon", "circle"),
            "agents": [{"name": _AGENT_DISPLAY.get(a, a), "count": c} for a, c in agent_counts.items()],
            "duration_sec": round(duration, 1),
            "order": i + 1,
        })
    return result


def _build_checklist_convergence(tracer_steps):
    # 共识收敛曲线
    if not tracer_steps:
        return None
    points = []
    for step in tracer_steps:
        if step.get("event") == "checklist":
            points.append({
                "round": step.get("round", 0),
                "satisfied": step.get("satisfied", 0),
                "total": step.get("total", 6),
                "all_done": step.get("all_done", False),
            })
    if not points:
        return None
    return {
        "points": points,
        "total_items": 6,
        "items": ["健康提案已出", "节约提案已出", "核心冲突已识别", "妥协已达成", "心理层面已照顾", "有可执行建议"],
        "final_satisfied": points[-1]["satisfied"] if points else 0,
    }


def _build_safety_net(entries, tracer_steps=None):
    # 双通道安全网数据
    # 程序化通道
    programmatic = {"passed": True, "violations": [], "summary": "", "rework_triggered": False}
    for e in entries:
        if e.get("entry_type") == "constraint_check" or (e.get("agent") == "system" and "约束" in e.get("content", "")[:50]):
            content = e.get("content", "")
            programmatic["summary"] = content[:500]
            if "违规" in content or "❌" in content:
                programmatic["passed"] = False
                for line in content.split("\n"):
                    line = line.strip()
                    if line.startswith("·") or line.startswith("•") or line.startswith("-"):
                        programmatic["violations"].append(line.lstrip("·•- "))
            elif "✅" in content:
                programmatic["passed"] = True
    # 检测是否触发了 rework（recipe 在 reflection 阶段有 compromise）
    for e in entries:
        if e.get("agent") == "recipe" and e.get("entry_type") == "compromise":
            programmatic["rework_triggered"] = True
            break

    # 语义通道：提取具体冲突→解决实例
    conflict_kw = ["冲突", "矛盾", "分歧", "争议", "不一致", "对立"]
    resolve_kw = ["妥协", "共识", "一致", "调和", "折中", "兼顾", "平衡", "让步"]
    conflict_examples = []  # {"agent", "type": "conflict"/"resolution", "preview"}
    for e in entries:
        agent = e.get("agent", "")
        content = e.get("content", "")[:300]
        etype = e.get("entry_type", "")
        has_conflict = any(kw in content for kw in conflict_kw)
        has_resolve = any(kw in content for kw in resolve_kw)
        if has_conflict and etype in ("rebuttal", "evaluate", "compromise", "summary", "matrix"):
            # 提取冲突描述（取含关键词的那句话）
            for sent in content.replace("\n", "。").split("。"):
                sent = sent.strip()
                if any(kw in sent for kw in conflict_kw) and len(sent) > 8:
                    conflict_examples.append({
                        "agent": _AGENT_DISPLAY.get(agent, agent),
                        "type": "conflict",
                        "preview": sent[:80],
                    })
                    break
        if has_resolve and etype in ("compromise", "summary", "matrix", "letter"):
            for sent in content.replace("\n", "。").split("。"):
                sent = sent.strip()
                if any(kw in sent for kw in resolve_kw) and len(sent) > 8:
                    conflict_examples.append({
                        "agent": _AGENT_DISPLAY.get(agent, agent),
                        "type": "resolution",
                        "preview": sent[:80],
                    })
                    break

    # 去重并限制数量
    seen = set()
    unique_examples = []
    for ex in conflict_examples:
        key = ex["preview"][:30]
        if key not in seen:
            seen.add(key)
            unique_examples.append(ex)
    # 最多各取3个冲突和3个解决
    conflicts_list = [e for e in unique_examples if e["type"] == "conflict"][:3]
    resolutions_list = [e for e in unique_examples if e["type"] == "resolution"][:3]

    pass_count = 0
    if tracer_steps:
        pass_count = sum(1 for s in tracer_steps if s.get("event") == "pass")

    return {
        "programmatic": programmatic,
        "semantic": {
            "conflicts_detected": len([e for e in unique_examples if e["type"] == "conflict"]),
            "conflicts_resolved": len([e for e in unique_examples if e["type"] == "resolution"]),
        },
        "conflict_examples": conflicts_list,
        "resolution_examples": resolutions_list,
        "pass_count": pass_count,
        "debate_rounds": max((s.get("round", 0) for s in tracer_steps if s.get("phase") == "debate" and s.get("event") == "thinking"), default=0) if tracer_steps else 0,
    }


_AGENT_META = [
    {"id": "health",     "name": "健康顾问",   "role": "医学循证",   "model": "DeepSeek-V3.1", "temp": 0.65,
     "tools": ["饮食禁忌查询", "营养数据查询", "钠摄入评估", "BMI计算"], "kb": "health_diseases + clinical_guidelines",
     "pdri": "D", "icon": "local_hospital"},
    {"id": "frugal",     "name": "节约顾问",   "role": "资源利用",   "model": "DeepSeek-V3",   "temp": 0.7,
     "tools": ["冰箱库存查询", "过期预警", "食材利用率"], "kb": "frugal_storage",
     "pdri": "D", "icon": "recycling"},
    {"id": "psychology", "name": "心理顾问",   "role": "情感关怀",   "model": "GLM-5",         "temp": 0.7,
     "tools": [], "kb": "psychology_eating",
     "pdri": "D", "icon": "psychology"},
    {"id": "host",       "name": "主持人",     "role": "主持仲裁",   "model": "Qwen3-Max",     "temp": 0.65,
     "tools": [], "kb": "",
     "pdri": "D", "icon": "gavel"},
    {"id": "recipe",     "name": "食谱专家",   "role": "膳食设计",   "model": "Qwen3-32B",     "temp": 0.65,
     "tools": ["批量营养查询", "餐食营养计算"], "kb": "recipe_pairing",
     "pdri": "D", "icon": "restaurant"},
    {"id": "shopping",   "name": "采购规划师", "role": "采购规划",   "model": "Qwen3-14B",     "temp": 0.4,
     "tools": [], "kb": "shopping_seasonal",
     "pdri": "I", "icon": "shopping_cart"},
    {"id": "chat",       "name": "需求引导师", "role": "需求引导",   "model": "Qwen3-8B",      "temp": 0.8,
     "tools": [], "kb": "",
     "pdri": "P", "icon": "chat"},
    {"id": "vision",     "name": "视觉感知器", "role": "多模态感知", "model": "Qwen2.5-VL-72B","temp": 0.3,
     "tools": ["YOLOv5食材检测"], "kb": "",
     "pdri": "P", "icon": "visibility"},
]


def _build_arch_overview(entries, tracer_steps, tool_trace):
    # 参与 Agent 数
    agents_active = set()
    for e in entries:
        ag = e.get("agent", "")
        if ag and ag != "user":
            agents_active.add(ag)
    if tracer_steps:
        for s in tracer_steps:
            ag = s.get("agent", "")
            if ag and ag not in ("user", "system", "checklist"):
                agents_active.add(ag)

    # 阶段数
    phases_seen = set()
    if tracer_steps:
        for s in tracer_steps:
            if s.get("event") == "phase" and s.get("phase") != "input":
                phases_seen.add(s.get("phase"))

    # 辩论轮数
    debate_rounds = 0
    if tracer_steps:
        for s in tracer_steps:
            if s.get("phase") == "debate" and s.get("event") == "thinking":
                r = s.get("round", 0) or 0
                if r > debate_rounds:
                    debate_rounds = r

    # 工具调用总数
    total_tools = 0
    total_kb = 0
    if tool_trace and isinstance(tool_trace, dict):
        summary = tool_trace.get("summary", {})
        total_tools = summary.get("total_tool_calls", 0)
        total_kb = summary.get("total_kb_sources", 0)

    # 总发言字数
    total_words = sum(len(e.get("content", "")) for e in entries)

    # 安全网统计
    constraint_violations = 0
    conflicts_found = 0
    for e in entries:
        c = e.get("content", "")[:300]
        if e.get("entry_type") == "constraint_check" and ("违规" in c or "❌" in c):
            constraint_violations += 1
        if any(kw in c for kw in ["冲突", "矛盾", "分歧"]):
            conflicts_found += 1

    return {
        "agents_active": len(agents_active),
        "phases_completed": len(phases_seen),
        "debate_rounds": debate_rounds,
        "total_tool_calls": total_tools,
        "total_kb_refs": total_kb,
        "total_words": total_words,
        "total_entries": len(entries),
        "total_sources": len(tool_trace.get("summary", {}).get("all_sources", [])) if tool_trace else 0,
        "constraint_violations": constraint_violations,
        "conflicts_found": conflicts_found,
        "agent_meta": _AGENT_META,
    }


# Dashboard 端点

@app.get("/api/analysis/{analysis_id}/dashboard")
async def get_analysis_dashboard(analysis_id: int, request: Request):
    from fastapi.responses import JSONResponse
    user = _get_current_user_optional(request)
    if not user:
        return JSONResponse(status_code=401, content={"ok": False, "error": "unauthorized"})
    uid = user["id"]
    record = user_db.get_analysis(analysis_id, user_id=uid)
    if not record:
        return {"ok": False, "error": "not_found"}

    graph_state = record.get("graph_state") or {}
    tracer = record.get("tracer_steps") if isinstance(record.get("tracer_steps"), list) else []

    # 选择最佳数据源：增强存档 > debate 字段
    bb_full = graph_state.get("blackboard_full")
    entries = bb_full if (bb_full and isinstance(bb_full, list) and len(bb_full) > 0) else \
              (record.get("debate") if isinstance(record.get("debate"), list) else [])

    # 图1: radar
    radar = None
    matrix_dict = graph_state.get("matrix_dict")
    if matrix_dict and matrix_dict.get("proposals"):
        dims = list(matrix_dict["weights"].keys())
        weights_list = [matrix_dict["weights"][d] for d in dims]
        best_name = matrix_dict["ranking"][0]["name"] if matrix_dict.get("ranking") else None
        proposals_out = []
        for pname, pdata in matrix_dict["proposals"].items():
            scores_by_dim = {sc["dimension"]: sc["score"] for sc in pdata.get("scores", [])}
            scores = [scores_by_dim.get(d, 0) for d in dims]
            proposals_out.append({
                "name": pname, "scores": scores,
                "total": round(pdata.get("weighted_total", 0), 1),
                "selected": pname == best_name,
            })
        radar = {"dimensions": dims, "weights": weights_list, "proposals": proposals_out}
    else:
        radar = _parse_matrix_markdown(record.get("matrix", ""))

    # 图2: bubble
    bubble = _build_bubble(entries, tracer)

    # 图3: sankey
    sankey = _build_attitude_sankey(entries, tracer)

    # 图4: stance_bars
    stance_bars = _build_stance_bars(entries, tracer)

    # 图5: proposal_flow
    proposal_flow = _build_proposal_flow(entries)

    # 架构展示数据（优先用存档，回退到 _orch）
    tool_trace = graph_state.get("tool_trace")
    if not tool_trace and _orch:
        live_trace = _orch.collect_tool_trace()
        if live_trace and live_trace.get("summary", {}).get("total_tool_calls", 0) > 0:
            tool_trace = live_trace
    phase_timeline = _build_phase_timeline(tracer)
    checklist_conv = _build_checklist_convergence(tracer)
    safety_net = _build_safety_net(entries, tracer)
    arch_overview = _build_arch_overview(entries, tracer, tool_trace)

    return {
        "ok": True,
        "analysis_id": record.get("id"),
        "created_at": record.get("created_at"),
        "radar": radar,
        "bubble": bubble,
        "sankey": sankey,
        "stance_bars": stance_bars,
        "proposal_flow": proposal_flow,
        "tool_trace": tool_trace,
        "phase_timeline": phase_timeline,
        "checklist_convergence": checklist_conv,
        "safety_net": safety_net,
        "arch_overview": arch_overview,
    }


# 用户数据库 CRUD API

class UserCreateRequest(BaseModel):
    name: str
    age: int
    gender: str = "其他"
    height: float
    weight: float
    email: str = ""
    personalized_needs: list[str] = []


class UserUpdateRequest(BaseModel):
    name: Optional[str] = None
    age: Optional[int] = None
    gender: Optional[str] = None
    height: Optional[float] = None
    weight: Optional[float] = None
    email: Optional[str] = None
    personalized_needs: Optional[list[str]] = None


@app.post("/api/users")
async def api_create_user(req: UserCreateRequest):
    user = user_db.upsert_user(
        name=req.name, age=req.age, gender=req.gender,
        height=req.height, weight=req.weight,
        email=req.email, personalized_needs=req.personalized_needs
    )
    return {"ok": True, "user": user}


@app.get("/api/users")
async def api_list_users():
    return {"users": user_db.list_all_users()}


@app.get("/api/users/search")
async def api_search_user(name: str):
    return {"users": user_db.find_users_by_name(name)}


@app.get("/api/users/match")
async def api_match_user(name: str):
    user = user_db.get_user_by_name_exact(name)
    if not user:
        return {"found": False, "user": None}
    return {"found": True, "user": user}


@app.get("/api/users/{uid}")
async def api_get_user(uid: int):
    user = user_db.get_user_by_id(uid)
    if not user:
        return {"ok": False, "error": "用户不存在"}
    return {"ok": True, "user": user}


@app.patch("/api/users/{uid}")
async def api_update_user(uid: int, req: UserUpdateRequest):
    fields = {k: v for k, v in req.dict().items() if v is not None}
    user = user_db.update_user(uid, **fields)
    if not user:
        return {"ok": False, "error": "用户不存在"}
    return {"ok": True, "user": user}


@app.delete("/api/users/{uid}")
async def api_delete_user(uid: int):
    ok = user_db.delete_user(uid)
    return {"ok": ok}


@app.get("/api/users/{uid}/profile")
async def api_user_profile(uid: int):
    user = user_db.get_user_by_id(uid)
    if not user:
        return {"ok": False, "error": "用户不存在"}
    profile = user_db.get_user_profile_for_agent(user["name"])
    return {"ok": True, "profile": profile}


# 每日营养累计 API

def _compute_daily_health_score(row):
    # 当日营养健康评分 0-100
    kcal    = float(row.get("kcal") or 0)
    protein = float(row.get("protein_g") or 0)
    carb    = float(row.get("carb_g") or 0)
    fat     = float(row.get("fat_g") or 0)
    fiber   = float(row.get("fiber_g") or 0)
    sodium  = float(row.get("sodium_mg") or 0)
    food_n  = int(row.get("food_count") or 0)

    if food_n == 0:
        return 0, "今日尚未上传食物，分析后将自动评估"

    score = 75.0
    score += min(15, fiber * 1.2)
    score += min(10, protein * 0.25)
    score -= max(0, (fat - 60) * 0.4)
    score -= max(0, (sodium - 2000) * 0.005)
    if kcal > 2500:
        score -= (kcal - 2500) * 0.01
    score = max(30, min(100, round(score)))

    if score >= 85:
        note = "营养均衡，状态良好"
    elif score >= 70:
        note = "基本健康，注意搭配"
    elif score >= 55:
        note = "可改善（油/盐偏高）"
    else:
        note = "建议调整饮食结构"
    return int(score), note


def _build_daily_response(row):
    score, note = _compute_daily_health_score(row)
    water_g = float(row.get("water_g") or 0)
    return {
        "ok": True,
        "date": row.get("date", ""),
        "user_id": row.get("user_id", 0),
        "food_count": int(row.get("food_count") or 0),
        "totals": {
            "kcal":      round(float(row.get("kcal") or 0), 1),
            "protein_g": round(float(row.get("protein_g") or 0), 1),
            "carb_g":    round(float(row.get("carb_g") or 0), 1),
            "fat_g":     round(float(row.get("fat_g") or 0), 1),
            "fiber_g":   round(float(row.get("fiber_g") or 0), 1),
            "sodium_mg": round(float(row.get("sodium_mg") or 0), 1),
            "calcium_mg":round(float(row.get("calcium_mg") or 0), 1),
            "water_g":   round(water_g, 1),
            "hydration_l": round(water_g / 1000.0, 2),
        },
        "health_score": {"value": score, "note": note},
        "updated_at": row.get("updated_at", ""),
    }


class DailyNutriAddRequest(BaseModel):
    user_id: Optional[int] = 0
    food_name: Optional[str] = ""
    nutrition: dict


def _extract_deltas(n):
    # 提取营养 deltas
    def _num(key: str) -> float:
        v = n.get(key)
        if v is None:
            return 0.0
        try:
            import re as _re
            m = _re.search(r"-?\d+(\.\d+)?", str(v))
            return float(m.group(0)) if m else 0.0
        except Exception:
            return 0.0

    protein = _num("蛋白质(g)")
    carb    = _num("碳水化合物(g)")
    fat     = _num("脂肪(g)")
    fiber   = _num("膳食纤维(g)")
    water   = max(0.0, 100.0 - (protein + carb + fat + fiber))
    return {
        "kcal":       _num("热量(kcal)"),
        "protein_g":  protein,
        "carb_g":     carb,
        "fat_g":      fat,
        "fiber_g":    fiber,
        "sodium_mg":  _num("钠(mg)"),
        "calcium_mg": _num("钙(mg)"),
        "water_g":    water,
    }


@app.post("/api/daily_nutrition/add")
async def api_daily_nutrition_add(req: DailyNutriAddRequest):
    deltas = _extract_deltas(req.nutrition or {})
    user_db.add_food_log(
        user_id=req.user_id or 0,
        food_name=(req.food_name or "未命名食物"),
        nutrition_dict=req.nutrition or {},
        deltas=deltas,
    )
    row = user_db.add_daily_nutrition(req.user_id or 0, deltas)
    return _build_daily_response(row)


@app.get("/api/daily_nutrition/today")
async def api_daily_nutrition_today(user_id: int = 0):
    row = user_db.get_daily_nutrition(user_id)
    return _build_daily_response(row)


@app.delete("/api/daily_nutrition/today")
async def api_daily_nutrition_reset(user_id: int = 0):
    user_db.clear_food_logs_for_day(user_id)
    n = user_db.reset_daily_nutrition(user_id)
    return {"ok": True, "deleted": n}


# 食物明细 API

@app.get("/api/daily_food_log/today")
async def api_food_log_today(user_id: int = 0):
    logs = user_db.list_food_logs(user_id)
    return {"ok": True, "logs": logs}


class FoodLogDeleteBatchRequest(BaseModel):
    ids: list[int]


@app.post("/api/daily_food_log/delete_batch")
async def api_food_log_delete_batch(req: FoodLogDeleteBatchRequest):
    n = user_db.delete_food_logs(req.ids or [])
    return {"ok": True, "deleted": n}


@app.delete("/api/daily_food_log/{log_id}")
async def api_food_log_delete_one(log_id: int):
    n = user_db.delete_food_logs([log_id])
    return {"ok": True, "deleted": n}


@app.delete("/api/daily_food_log/today/all")
async def api_food_log_clear_today(user_id: int = 0):
    n = user_db.clear_food_logs_for_day(user_id)
    return {"ok": True, "deleted": n}


# 冰箱库存洞察建议

@app.get("/api/fridge/leftover_advice")
async def api_fridge_leftover_advice():
    # LLM生成冰箱食材建议
    items = user_db.list_fridge_items() or []
    names = [it.get("name", "") for it in items if it.get("name")]
    if not names:
        return {"ok": True, "advice": "目前冰箱中没有任何食材记录，请先在冰箱管理页添加或识别食材。"}

    ingredient_text = "、".join(names[:30])  # 限制长度
    prompt = (
        "你是一位中国家庭饮食营养师。根据下面这些冰箱里现有的食材，"
        "用 2-3 句话给出剩余食材的合理利用建议（如何搭配、避免浪费、保质期注意），"
        "回答必须是纯中文短文本，不要使用任何 markdown、列表符号、换行或粗体，"
        "整体长度控制在 100 字以内。\n\n"
        f"冰箱现有食材：{ingredient_text}"
    )
    try:
        from openai import OpenAI
        client = OpenAI(api_key=LLM_CONFIG["api_key"], base_url=LLM_CONFIG["base_url"])
        resp = client.chat.completions.create(
            model=LLM_CONFIG["model"],
            messages=[{"role": "user", "content": prompt}],
            temperature=0.4,
            timeout=LLM_CONFIG["timeout"],
        )
        text = (resp.choices[0].message.content or "").strip()
        # 清除可能的 markdown 标记
        text = re.sub(r"[*_`#>\-]+", "", text)
        text = re.sub(r"\s+", "", text)  # 中文一般无需空格
        if not text:
            raise ValueError("LLM 返回为空")
        return {"ok": True, "advice": text, "source": "llm"}
    except Exception as e:
        fallback = (
            f"冰箱里有 {min(len(names), 5)} 种以上食材可以利用，"
            f"建议优先使用 {names[0]} 等易腐食材，搭配蔬菜与蛋白质烹饪，避免囤积过期。"
        )
        return {"ok": True, "advice": fallback, "source": "fallback", "error": str(e)}


@app.get("/api/daily_plan/today")
async def api_daily_plan_today(user_id: int = 0):
    plans = user_db.list_daily_plan(user_id)
    return {"ok": True, "plans": plans}


class DailyPlanAddRequest(BaseModel):
    user_id: Optional[int] = 0
    food_name: str
    source: Optional[str] = "manual"  # manual / community
    kcal: Optional[float] = 0
    nutrition: Optional[dict] = None
    auto_analyze: Optional[bool] = False  # 手动添加时调 LLM 获取营养


def _llm_extract_ingredients(food_name):
    # LLM提取食材清单
    if not food_name:
        return []
    prompt = (
        f"请列出制作「{food_name}」所需要的主要食材（不包括调味料如盐/酱油/糖/油），"
        "只返回一个 JSON 数组，每个元素是简短的食材名，不要任何解释，"
        "数组长度 3-8 个。例如：[\"番茄\", \"鸡蛋\", \"葱\"]"
    )
    try:
        from openai import OpenAI
        client = OpenAI(api_key=LLM_CONFIG["api_key"], base_url=LLM_CONFIG["base_url"])
        resp = client.chat.completions.create(
            model=LLM_CONFIG["model"],
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            timeout=LLM_CONFIG["timeout"],
        )
        text = (resp.choices[0].message.content or "").strip()
        m = re.search(r"\[.*?\]", text, re.DOTALL)
        if not m:
            return []
        arr = json.loads(m.group(0))
        if isinstance(arr, list):
            return [str(x).strip() for x in arr if str(x).strip()]
    except Exception:
        pass
    return []


def _autogen_shopping_todo_for_plan(user_id, food_name, plan_id):
    # 自动生成购物待办（对比冰箱库存）
    ingredients = _llm_extract_ingredients(food_name)
    if not ingredients:
        return []
    fridge = user_db.list_fridge_items() or []
    fridge_names = [str(it.get("name") or "").strip() for it in fridge if it.get("name")]
    fridge_lower = [n.lower() for n in fridge_names]

    added = []
    for ing in ingredients:
        ing_lc = ing.lower()
        # 包含/被包含匹配视为已存在
        covered = any((nm and (nm in ing_lc or ing_lc in nm)) for nm in fridge_lower)
        if covered:
            continue
        row = user_db.add_shopping_todo(
            user_id=user_id,
            ingredient=ing,
            source="plan",
            from_food=food_name,
            plan_id=plan_id,
        )
        if row:
            added.append(ing)
    return added


@app.post("/api/daily_plan/add")
async def api_daily_plan_add(req: DailyPlanAddRequest):
    # 添加今日计划（去重 + 自动补货待办）
    nutrition = req.nutrition or {}
    kcal = float(req.kcal or 0)

    if req.auto_analyze and req.food_name:
        try:
            nut = food_analyzer.analyze_nutrition(req.food_name)
            if isinstance(nut, dict) and not nut.get("error"):
                nutrition = nut
                k = nut.get("热量(kcal)") or nut.get("热量(Kcal)") or ""
                m = re.search(r"-?\d+(\.\d+)?", str(k))
                if m:
                    kcal = float(m.group(0))
        except Exception:
            pass

    plan, dup = user_db.add_daily_plan(
        user_id=req.user_id or 0,
        food_name=req.food_name,
        source=req.source or "manual",
        kcal=kcal,
        nutrition=nutrition,
    )
    # 已存在时不重复抽食材；新建时才生成补货待办
    new_todos = []
    if not dup and plan:
        try:
            new_todos = _autogen_shopping_todo_for_plan(
                user_id=req.user_id or 0,
                food_name=plan.get("food_name", req.food_name),
                plan_id=int(plan.get("id") or 0),
            )
        except Exception:
            pass
    return {"ok": True, "plan": plan, "duplicate": dup, "new_shopping_todos": new_todos}


@app.delete("/api/daily_plan/{plan_id}")
async def api_daily_plan_delete(plan_id: int):
    n = user_db.delete_daily_plan(plan_id)
    return {"ok": True, "deleted": n}


@app.delete("/api/daily_plan/today/all")
async def api_daily_plan_clear(user_id: int = 0):
    n = user_db.clear_daily_plan(user_id)
    return {"ok": True, "deleted": n}


# 补货待办 API

@app.get("/api/shopping_todo/today")
async def api_shopping_todo_today(user_id: int = 0):
    todos = user_db.list_shopping_todo(user_id)
    return {"ok": True, "todos": todos}


class ShoppingTodoAddRequest(BaseModel):
    user_id: Optional[int] = 0
    ingredient: str
    source: Optional[str] = "manual"
    from_food: Optional[str] = ""


@app.post("/api/shopping_todo/add")
async def api_shopping_todo_add(req: ShoppingTodoAddRequest):
    row = user_db.add_shopping_todo(
        user_id=req.user_id or 0,
        ingredient=req.ingredient,
        source=req.source or "manual",
        from_food=req.from_food or "",
    )
    return {"ok": True, "todo": row, "duplicate": row is None}


@app.patch("/api/shopping_todo/{todo_id}/toggle")
async def api_shopping_todo_toggle(todo_id: int):
    row = user_db.toggle_shopping_todo(todo_id)
    return {"ok": True, "todo": row}


@app.delete("/api/shopping_todo/{todo_id}")
async def api_shopping_todo_delete(todo_id: int):
    n = user_db.delete_shopping_todo(todo_id)
    return {"ok": True, "deleted": n}


@app.delete("/api/shopping_todo/today/all")
async def api_shopping_todo_clear(user_id: int = 0):
    n = user_db.clear_shopping_todo(user_id)
    return {"ok": True, "deleted": n}


@app.get("/api/fridge/stock_alert")
async def api_fridge_stock_alert(user_id: int = 0):
    # 库存不足提醒 + 补货建议
    items = user_db.list_fridge_items() or []
    count = len(items)
    fridge_names_lower = [str(it.get("name", "")).lower() for it in items]

    # —— 今日计划差集：哪些计划项的食物名在冰箱里找不到对应食材 ——
    plans = user_db.list_daily_plan(user_id) if user_id is not None else []
    missing_plan_foods: list[str] = []
    if plans:
        for p in plans:
            fname = (p.get("food_name") or "").strip()
            if not fname:
                continue
            fname_lc = fname.lower()
            # 简单包含匹配：菜名 = 库存任意食材的子串 / 反之亦然
            covered = False
            for nm in fridge_names_lower:
                if nm and (nm in fname_lc or fname_lc in nm):
                    covered = True
                    break
            if not covered:
                missing_plan_foods.append(fname)

    plan_text = ""
    if missing_plan_foods:
        names_str = "、".join(missing_plan_foods[:5])
        if len(missing_plan_foods) > 5:
            names_str += " 等"
        plan_text = f"今日计划包含：{names_str}，对应食材冰箱中暂未识别到，建议尽快采购。"

    # —— 1) 优先用 AI 购物清单 ——
    agent_text = ""
    try:
        if _orch is not None:
            entry = _orch.blackboard.get_latest_by_agent("shopping")
            if entry and getattr(entry, "content", "").strip():
                clean = re.sub(r"[*_`#>\-]+", "", entry.content)
                clean = clean.replace("\n", " ").strip()
                if len(clean) > 120:
                    clean = clean[:120] + "…"
                agent_text = clean
    except Exception:
        pass

    # —— 2) 库存数量兜底 ——
    if count == 0:
        stock_text = "冰箱目前没有任何食材记录，建议尽快采购基础蔬菜、蛋白质和主食类食材。"
    elif count < 5:
        stock_text = f"目前冰箱仅有 {count} 种食材，库存偏少，建议补充蔬菜、肉蛋和主食类食材。"
    elif count < 10:
        stock_text = f"冰箱内已有 {count} 种食材，可适当补充新鲜蔬果，保持膳食多样化。"
    else:
        stock_text = f"冰箱内共有 {count} 种食材，库存充足。"

    # —— 拼接：plan_text 优先级最高，agent_text 次之，stock_text 兜底 ——
    parts = []
    if plan_text:  parts.append(plan_text)
    if agent_text: parts.append(agent_text)
    if not parts:  parts.append(stock_text)
    elif not plan_text and stock_text:
        # 没有计划差集时也带上库存简述
        parts.append(stock_text)

    return {
        "ok": True,
        "alert": "  ".join(parts),
        "source": "plan" if plan_text else ("agent_shopping" if agent_text else "rule"),
        "missing_for_plan": missing_plan_foods,
    }


# 冰箱门状态 IoT API

_fridge_state = {"door_open": False, "inventory": [], "last_updated": ""}


@app.get("/api/fridge/status")
async def get_fridge_status():
    return _fridge_state


@app.post("/api/fridge/status")
async def set_fridge_status(req: Request):
    data = await req.json()
    if "door_open" in data:
        _fridge_state["door_open"] = bool(data["door_open"])
    if "inventory" in data:
        _fridge_state["inventory"] = data["inventory"]
    _fridge_state["last_updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return {"ok": True, **_fridge_state}


# 冰箱环境模拟 API

from python.modules.fridge_env import get_environment as _fridge_get_env, set_mode as _fridge_set_mode, get_mode as _fridge_get_mode, MODES as _FRIDGE_MODES


@app.get("/api/fridge/environment")
async def fridge_environment():
    # 各分区食材数量
    items = user_db.list_fridge_items()
    zone_counts = {}
    for it in items:
        z = it.get("zone", "fridge")
        zone_counts[z] = zone_counts.get(z, 0) + 1
    # 获取今日开门数据
    door_data = user_db.get_door_opens_today()
    door_count = door_data.get("total", 0)
    # 最近一次开门时间
    last_open = None
    times = door_data.get("times", [])
    if times:
        try:
            from datetime import datetime as _dt
            last_open = _dt.strptime(times[-1], "%Y-%m-%d %H:%M:%S").timestamp()
        except Exception:
            pass
    return _fridge_get_env(zone_counts, door_count, last_open)


@app.post("/api/fridge/mode")
async def fridge_set_mode(req: Request):
    data = await req.json()
    mode = data.get("mode", "smart")
    _fridge_set_mode(mode)
    return {"ok": True, **_fridge_get_mode()}


@app.get("/api/fridge/modes")
async def fridge_list_modes():
    return {"modes": _FRIDGE_MODES, "current": _fridge_get_mode()}


@app.get("/api/fridge/summary")
async def fridge_summary():
    items = user_db.list_fridge_items()
    total = len(items)
    # 按类别分组
    by_category = {}
    for it in items:
        cat = it.get("category", "未分类")
        by_category.setdefault(cat, []).append(it.get("name", ""))
    # 按预定义大类聚合
    groups = {
        "新鲜蔬果": {"categories": ["蔬菜", "水果"], "items": [], "count": 0},
        "干货粮食": {"categories": ["主食", "坚果", "调味品"], "items": [], "count": 0},
        "蛋白质食材": {"categories": ["肉蛋", "肉类", "蛋类", "水产", "海鲜", "乳制品", "豆制品"], "items": [], "count": 0},
        "其他": {"categories": [], "items": [], "count": 0},
    }
    categorized = set()
    for group_name, group in groups.items():
        if group_name == "其他":
            continue
        for cat in group["categories"]:
            if cat in by_category:
                group["items"].extend(by_category[cat])
                group["count"] += len(by_category[cat])
                categorized.add(cat)
    # 未归类的放入"其他"
    for cat, names in by_category.items():
        if cat not in categorized:
            groups["其他"]["items"].extend(names)
            groups["其他"]["count"] += len(names)
    # 过期统计
    today = datetime.now().date()
    expired_count = 0
    expiring_count = 0
    for it in items:
        exp = it.get("expiration_date")
        if exp:
            try:
                exp_date = datetime.strptime(exp, "%Y-%m-%d").date()
                if exp_date < today:
                    expired_count += 1
                elif (exp_date - today).days <= 3:
                    expiring_count += 1
            except Exception:
                pass
    return {
        "total": total,
        "groups": {k: {"count": v["count"], "items": v["items"][:10]} for k, v in groups.items()},
        "by_category": {k: len(v) for k, v in by_category.items()},
        "expired": expired_count,
        "expiring_soon": expiring_count,
    }


# 语音助手 API

class VoiceChatRequest(BaseModel):
    message: str
    user_name: Optional[str] = None
    page_context: Optional[dict] = None
    history: Optional[list] = None


def _format_fridge_inventory_reply():
    # 冰箱食材列表文本（语音助手用）
    try:
        items = user_db.list_fridge_items()
    except Exception as e:
        return f"读取冰箱数据失败：{str(e)[:80]}"
    if not items:
        return "您的冰箱目前是空的，请前往冰箱管理页面上传图片或实时识别食材后再来查看。"

    today = datetime.now().date()
    expired, expiring, fresh, unknown = [], [], [], []
    for it in items:
        name = it.get("name") or "未知食材"
        cat  = it.get("category") or "未分类"
        zone = it.get("zone") or ""
        zone_cn = {"fridge": "冷藏室", "veggie": "蔬果层", "freezer": "冷冻室",
                   "door": "门架", "zero": "冰温层"}.get(zone, zone)
        exp_str = it.get("expiration_date")
        if not exp_str:
            unknown.append(f"{name}（{cat}·{zone_cn}）")
            continue
        try:
            exp_date = datetime.strptime(exp_str, "%Y-%m-%d").date()
            diff = (exp_date - today).days
        except Exception:
            unknown.append(f"{name}（{cat}·{zone_cn}）")
            continue
        if diff < 0:
            expired.append(f"{name}（{cat}·{zone_cn}·已过期 {abs(diff)} 天）")
        elif diff <= 5:
            expiring.append(f"{name}（{cat}·{zone_cn}·{'今日过期' if diff == 0 else f'还有 {diff} 天'}）")
        else:
            fresh.append(f"{name}（{cat}·{zone_cn}·剩 {diff} 天）")

    lines = [f"您的冰箱目前共有 **{len(items)}** 项食材："]
    if expired:
        lines.append(f"\n**⚠ 已过期 {len(expired)} 项**：" + "、".join(expired))
    if expiring:
        lines.append(f"\n**⏰ 即将过期 {len(expiring)} 项**：" + "、".join(expiring))
    if fresh:
        lines.append(f"\n**✓ 新鲜 {len(fresh)} 项**：" + "、".join(fresh))
    if unknown:
        lines.append(f"\n**? 保质期未知 {len(unknown)} 项**：" + "、".join(unknown))
    if expired:
        lines.append("\n建议立即处理已过期的食材，避免食用风险。")
    elif expiring:
        lines.append("\n建议优先食用即将过期的食材。")
    return "\n".join(lines)


def _is_fridge_inventory_query(msg):
    # 判断是否在查冰箱食材
    if not msg:
        return False
    s = msg.lower().strip()
    # 必须同时命中"冰箱/食材/库存"任一个 关键词，并出现"看/查/有/什么/哪些/列表/清单"等查询动词
    target_keywords = ["冰箱", "食材", "库存", "存货", "现有"]
    query_keywords  = ["查看", "看看", "看一下", "查", "有什么", "有哪些", "什么食",
                       "什么菜", "什么东西", "列表", "清单", "都有", "里有", "里面有", "现在有"]
    has_target = any(k in s for k in target_keywords)
    has_query  = any(k in s for k in query_keywords)
    return has_target and has_query


# 留言板 API
@app.get("/api/comments")
async def list_board_messages():
    try:
        return {"ok": True, "messages": user_db.list_board_messages()}
    except Exception as e:
        return {"ok": False, "error": str(e)[:120], "messages": []}


@app.post("/api/comments")
async def create_board_message(req: Request):
    data = await req.json()
    owner = (data.get("owner_name") or "").strip()
    display = (data.get("display_name") or "").strip()
    module = (data.get("module") or "").strip()
    content = (data.get("content") or "").strip()
    if not owner or not display:
        return {"ok": False, "error": "请先登录后再发表留言"}
    if not module or not content:
        return {"ok": False, "error": "请选择模块并填写内容"}
    try:
        msg = user_db.add_board_message(
            owner_name=owner, display_name=display, module=module, content=content,
            age=str(data.get("age") or ""), gender=(data.get("gender") or ""),
            email=(data.get("email") or ""),
        )
        return {"ok": True, "message": msg}
    except Exception as e:
        return {"ok": False, "error": str(e)[:120]}


@app.delete("/api/comments/{message_id}")
async def delete_board_message_api(message_id: str, req: Request):
    try:
        data = await req.json()
    except Exception:
        data = {}
    owner = (data.get("owner_name") or "").strip()
    if not owner:
        return {"ok": False, "error": "请先登录"}
    return user_db.delete_board_message(message_id, owner)


@app.post("/api/comments/{message_id}/replies")
async def add_board_reply_api(message_id: str, req: Request):
    data = await req.json()
    owner = (data.get("owner_name") or "").strip()
    display = (data.get("display_name") or "").strip()
    content = (data.get("content") or "").strip()
    if not owner or not display:
        return {"ok": False, "error": "请先登录后再评论"}
    if not content:
        return {"ok": False, "error": "请输入评论内容"}
    try:
        reply = user_db.add_board_reply(
            message_id=message_id, owner_name=owner, display_name=display,
            content=content, gender=(data.get("gender") or ""),
        )
        return {"ok": True, "reply": reply}
    except Exception as e:
        return {"ok": False, "error": str(e)[:120]}


@app.delete("/api/comments/replies/{reply_id}")
async def delete_board_reply_api(reply_id: str, req: Request):
    try:
        data = await req.json()
    except Exception:
        data = {}
    owner = (data.get("owner_name") or "").strip()
    if not owner:
        return {"ok": False, "error": "请先登录"}
    return user_db.delete_board_reply(reply_id, owner)


# 冰箱开门日志 API
@app.post("/api/fridge/door/open")
async def fridge_door_open():
    try:
        evt = user_db.add_door_open_event()
        return {"ok": True, "event": evt}
    except Exception as e:
        return {"ok": False, "error": str(e)[:120]}


@app.get("/api/fridge/door/today")
async def fridge_door_today():
    try:
        return {"ok": True, **user_db.get_door_opens_today()}
    except Exception as e:
        return {"ok": False, "error": str(e)[:120], "total": 0, "hourly": [0]*24, "times": []}


@app.get("/api/voice/history")
async def voice_history(limit: int = 100):
    try:
        rows = user_db.list_voice_chat_history(limit=limit)
        return {"ok": True, "history": rows}
    except Exception as e:
        return {"ok": False, "error": str(e)[:120], "history": []}


@app.delete("/api/voice/history")
async def voice_history_clear():
    try:
        n = user_db.clear_voice_chat_history()
        return {"ok": True, "deleted": n}
    except Exception as e:
        return {"ok": False, "error": str(e)[:120]}


@app.post("/api/voice/chat")
async def voice_chat(req: VoiceChatRequest):
    # 持久化用户消息
    try:
        user_db.add_voice_chat_message("user", req.message or "", req.user_name or "")
    except Exception:
        pass

    # 优先拦截"查看冰箱有哪些食材"类查询：直接读数据库返回，不走 LLM
    if _is_fridge_inventory_query(req.message or ""):
        reply_text = _format_fridge_inventory_reply()
        try:
            user_db.add_voice_chat_message("assistant", reply_text, req.user_name or "")
        except Exception:
            pass
        return {"reply": reply_text, "action": None}

    # 构建上下文
    ctx_parts = []

    # 用户数据库信息
    if req.user_name:
        profile = user_db.get_user_profile_for_agent(req.user_name)
        if profile and "未找到" not in profile:
            ctx_parts.append(f"【用户信息】{profile}")

    # 习惯画像
    if _orch:
        habit_summary = _orch.habits.summary_for_prompt()
        if habit_summary:
            ctx_parts.append(habit_summary)

    # 页面上下文
    if req.page_context:
        pc = req.page_context
        if pc.get("pageType"):
            ctx_parts.append(f"当前页面类型：{pc['pageType']}")
        if pc.get("formFields"):
            fields_desc = ", ".join(
                f.get("label") or f.get("name") or f.get("id") or "?"
                for f in pc["formFields"][:10]
            )
            ctx_parts.append(f"页面可填字段：{fields_desc}")
        # 冰箱门当前状态：优先用前端 page_context，没有就读后端 _fridge_state
        _door_open = pc.get("fridgeDoorOpen") if "fridgeDoorOpen" in pc else _fridge_state.get("door_open", False)
        ctx_parts.append(f"冰箱门当前状态：{'打开' if _door_open else '关闭'}")
        if pc.get("fridgeDoorOpenCount") is not None:
            ctx_parts.append(f"今日开门次数：{pc['fridgeDoorOpenCount']}次")
            if pc.get("fridgeDoorPeakHour") is not None:
                ctx_parts.append(f"开门高峰时段：{pc['fridgeDoorPeakHour']}:00")
        # 冰箱库存：直接读数据库（比前端 page_context 更权威），并附带过期状态
        try:
            db_items = user_db.list_fridge_items()
        except Exception:
            db_items = []
        if db_items:
            today = datetime.now().date()
            brief_lines = []
            for it in db_items[:30]:
                tag = ""
                exp = it.get("expiration_date")
                if exp:
                    try:
                        diff = (datetime.strptime(exp, "%Y-%m-%d").date() - today).days
                        if diff < 0:
                            tag = f"·已过期{abs(diff)}天"
                        elif diff <= 5:
                            tag = f"·还有{diff}天" if diff > 0 else "·今日过期"
                        else:
                            tag = f"·剩{diff}天"
                    except Exception:
                        pass
                brief_lines.append(f"{it.get('name','?')}({it.get('category','?')}{tag})")
            ctx_parts.append(f"冰箱库存（{len(db_items)}项）：" + "、".join(brief_lines))
        if pc.get("foodDetection"):
            fd = pc["foodDetection"]
            ctx_parts.append(f"已识别食物：{fd.get('name', '?')}")

    system_ctx = "\n".join(ctx_parts) if ctx_parts else ""

    system_prompt = (
        "你是智能冰箱饮食管理系统的全能语音助手。用户通过语音与你对话。\n"
        "你需要判断用户意图并返回 JSON 格式响应。\n\n"
        "可执行的操作类型（action.type）：\n"
        "- fill_form: 用户要求填写表单，payload.fields 为 {字段名:值} 字典\n"
        "- toggle_fridge: 用户要求开/关冰箱门。payload.open 必须是布尔值：\n"
        "    * 用户说『开门 / 打开冰箱 / 把冰箱打开』→ payload.open = true\n"
        "    * 用户说『关门 / 关上冰箱 / 把冰箱关掉』→ payload.open = false\n"
        "    * 用户说『切换冰箱门 / 开关一下』→ 省略 payload.open 字段\n"
        "    * 严禁把『开门』映射成 false，严禁把『关门』映射成 true\n"
        "    * 如果上下文显示门已经是该状态，仍然要返回该 action（系统会自行去重，不会重复计数）\n"
        "- navigate: 用户要求跳转页面，payload.page 为目标文件名\n"
        "- null: 纯问答，不需要执行操作\n\n"
        "页面文件名映射：首页=home.html, 食物分析=index.html, 冰箱管理=fridge.html, "
        "营养报告=nutrition-report.html, 健康科普=science.html, 留言板=comment.html, "
        "智能体主页=agent-home.html, AI分析=analysis.html, 社区食谱=community.html\n\n"
        "回复格式（必须是合法JSON）：\n"
        '{"reply": "给用户的自然语言回复", "action": {"type": "...", "payload": {...}} 或 null}\n\n'
    )
    if system_ctx:
        system_prompt += f"当前上下文：\n{system_ctx}\n"

    messages = [{"role": "system", "content": system_prompt}]

    # 加入历史
    if req.history:
        for h in req.history[-10:]:
            messages.append({"role": h.get("role", "user"), "content": h.get("content", "")})

    messages.append({"role": "user", "content": req.message})

    try:
        from python.modules.config import LLM_CONFIG
        from openai import OpenAI
        client = OpenAI(api_key=LLM_CONFIG["api_key"], base_url=LLM_CONFIG["base_url"])
        response = client.chat.completions.create(
            model=LLM_CONFIG["model"],
            messages=messages,
            temperature=0.3,
            timeout=LLM_CONFIG.get("timeout", 30),
        )
        raw = response.choices[0].message.content.strip()

        # 尝试解析 JSON
        result = None
        try:
            if raw.startswith("```"):
                raw = raw.split("```")[1]
                if raw.startswith("json"):
                    raw = raw[4:]
            result = json.loads(raw)
        except Exception:
            # LLM 没返回 JSON，当作纯文本回复
            result = {"reply": raw, "action": None}

        # 持久化 assistant 回复
        try:
            user_db.add_voice_chat_message("assistant", result.get("reply", "") or "", req.user_name or "")
        except Exception:
            pass

        return result

    except Exception as e:
        err_reply = f"抱歉，服务暂时不可用：{str(e)[:100]}"
        try:
            user_db.add_voice_chat_message("assistant", err_reply, req.user_name or "")
        except Exception:
            pass
        return {"reply": err_reply, "action": None}


# 视觉识别 API（YOLO + LLM 双模式）

from python.modules.vision_detector import detector as _yolo


def _normalize_date_str(s):
    # 日期格式归一化为 YYYY-MM-DD
    if not s:
        return None
    t = str(s).replace("年", "-").replace("月", "-").replace("日", "")
    t = t.replace(".", "-").replace("/", "-").strip()
    parts = [p for p in t.split("-") if p]
    if len(parts) >= 3:
        try:
            return f"{int(parts[0]):04d}-{int(parts[1]):02d}-{int(parts[2]):02d}"
        except Exception:
            return None
    return None


def _shelf_life_str_to_days(s):
    # 保质期文本转天数
    if not s:
        return None
    m = re.match(r"\s*(\d+)\s*(天|日|个月|月|年)", str(s).strip())
    if not m:
        return None
    n = int(m.group(1))
    unit = m.group(2)
    if unit in ("天", "日"):
        return n
    if unit in ("个月", "月"):
        return n * 30
    if unit == "年":
        return n * 365
    return None


# 待补录食材缓冲区
# 实时识别检测到的食材先放在这里，等用户在前端补录生产日期后才正式入库 fridge_items
# 多智能体等下游消费者只能看到 fridge_items 里的数据，所以缺日期的食材不会被它们使用
_pending_items: dict[str, dict] = {}
_pending_lock = threading.Lock()


def _estimate_shelf_life_for(name, category=""):
    # LLM估算保质期（天）
    if not name:
        return None
    try:
        from openai import OpenAI
        client = OpenAI(api_key=LLM_CONFIG["api_key"], base_url=LLM_CONFIG["base_url"])
        prompt = (
            f"请根据常识估算食材『{name}』" +
            (f"（分类：{category}）" if category else "") +
            "在常规冰箱储存条件下的大致保质期，单位为天。"
            "只返回 JSON：{\"shelf_life_days\": <整数>}，不要其他文字。"
        )
        resp = client.chat.completions.create(
            model=LLM_CONFIG["model"],
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            timeout=LLM_CONFIG.get("timeout", 30),
        )
        raw = resp.choices[0].message.content.strip()
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        parsed = json.loads(raw)
        days = int(parsed.get("shelf_life_days") or 0)
        return days if days > 0 else None
    except Exception:
        return None


def _add_to_pending(name, category, source="yolo"):
    # 食材放入待补录区（已在冰箱的跳过）
    name = (name or "").strip()
    if not name:
        return False
    # 已在冰箱里且日期完整 → 跳过
    try:
        for it in user_db.list_fridge_items():
            if it["name"] == name and it.get("production_date") and it.get("shelf_life_days"):
                return False
    except Exception:
        pass
    with _pending_lock:
        if name in _pending_items:
            return False
        zone = user_db.classify_food_zone(name, category)
        _pending_items[name] = {
            "name": name,
            "category": category or "未分类",
            "zone": zone,
            "source": source,
            "production_date": None,
            "shelf_life_days": None,
            "estimating": True,
        }

    def _bg_estimate():
        days = _estimate_shelf_life_for(name, category)
        with _pending_lock:
            cur = _pending_items.get(name)
            if cur is not None:
                if days:
                    cur["shelf_life_days"] = int(days)
                cur["estimating"] = False

    threading.Thread(target=_bg_estimate, daemon=True).start()
    return True


def _on_yolo_detect(name, category):
    _add_to_pending(name, category, source="yolo")

_yolo.set_on_detect(_on_yolo_detect)


@app.post("/api/vision/start")
async def vision_start():
    from python.modules.vision_detector import cv2 as _cv2, YOLO as _YOLO_cls, MODEL_PATH as _mp
    if not _yolo.available:
        detail = (f"cv2={'OK' if _cv2 else 'MISSING'}, "
                  f"YOLO={'OK' if _YOLO_cls else 'MISSING'}, "
                  f"model={_mp}(exists={_mp.exists()})")
        return {"ok": False, "error": _yolo.error or "缺少 ultralytics/opencv-python-headless 依赖或 best.pt 模型",
                "debug": detail}
    ok = _yolo.start()
    return {"ok": ok, "error": _yolo.error}


@app.post("/api/vision/stop")
async def vision_stop():
    _yolo.stop()
    return {"ok": True}

/*AI辅助生成：Deepseek,2026-3-5*/
@app.websocket("/api/vision/ws")
async def vision_ws(websocket: WebSocket):
    # 接收浏览器帧 -> YOLO推理 -> 返回标注帧+检测结果
    await websocket.accept()
    # 确保模型已加载
    if not _yolo._running:
        _yolo.start()
    try:
        while True:
            # 接收浏览器发来的 JPEG 帧（二进制）
            data = await websocket.receive_bytes()
            # 在线程池中跑 YOLO 推理，避免阻塞事件循环
            result = await asyncio.to_thread(_yolo.process_frame, data)
            await websocket.send_json(result)
    except WebSocketDisconnect:
        pass
    except Exception:
        pass


@app.get("/api/vision/status")
async def vision_status():
    status = _yolo.get_status()
    status["db_items"] = user_db.list_fridge_items()
    with _pending_lock:
        items = list(_pending_items.values())
    status["pending_items"] = _enrich_pending_items(items)
    return status

@app.post("/api/vision/clear")
async def vision_clear():
    _yolo.clear()
    count = user_db.clear_fridge_items()
    with _pending_lock:
        _pending_items.clear()
    _fridge_state["inventory"] = []
    return {"ok": True, "deleted": count}


@app.post("/api/vision/capture")
async def vision_capture(image: UploadFile = File(None), req: Request = None):
    jpeg_bytes = None
    if image:
        jpeg_bytes = await image.read()
    if not jpeg_bytes:
        return {"ok": False, "error": "未收到图片"}
    result = await asyncio.to_thread(_yolo.recognize_with_llm, jpeg_bytes)
    if "error" in result:
        return {"ok": False, "error": result["error"]}
    return {"ok": True, "message": "识别完成", "data": result}

@app.get("/api/vision/ocr-test")
async def vision_ocr_test():
    info = {
        "rapidocr_imported": False,
        "ocr_instance": False,
        "ocr_available": _yolo._ocr_available,
        "model_running": _yolo._running,
    }
    try:
        from rapidocr_onnxruntime import RapidOCR as _R
        info["rapidocr_imported"] = True
    except ImportError as e:
        info["import_error"] = str(e)
    info["ocr_instance"] = _yolo._ocr is not None
    return info

@app.post("/api/vision/recognize")
async def vision_recognize(image: UploadFile = File(...)):
    # LLM视觉识别 -> 分类 -> 入库
    contents = await image.read()
    b64 = base64.b64encode(contents).decode("utf-8")

    # LLM 视觉识别 + 分类
    prompt = (
        "请识别图片中的所有食材，以JSON数组格式返回，不要其他文字。\n"
        "每个食材包含 name（名称）和 category（分类）。\n"
        "分类必须是以下之一：水果、蔬菜、根茎类、坚果豆类、肉类、海鲜、乳制品、蛋类、主食、调味品、饮品、冷冻。\n"
        '示例：[{"name":"苹果","category":"水果"},{"name":"鸡胸肉","category":"肉类"}]'
    )
    try:
        from python.modules.config import LLM_CONFIG
        from openai import OpenAI
        client = OpenAI(api_key=LLM_CONFIG["api_key"], base_url=LLM_CONFIG["base_url"])
        response = client.chat.completions.create(
            model=LLM_CONFIG["model"],
            messages=[{
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}
                ]
            }],
            temperature=0.1,
            timeout=LLM_CONFIG.get("timeout", 30),
        )
        raw = response.choices[0].message.content.strip()
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        items = json.loads(raw)
        if not isinstance(items, list):
            items = [items]
    except Exception as e:
        return {"ok": False, "error": f"识别失败：{str(e)[:120]}", "items": []}

    # 不直接入库：先放入待补录区，由前端弹窗补录生产日期后才正式保存
    pending_added = []
    for it in items:
        name = it.get("name", "").strip()
        category = it.get("category", "未分类").strip()
        if not name:
            continue
        _add_to_pending(name, category, source="vision")
        with _pending_lock:
            if name in _pending_items:
                pending_added.append(_pending_items[name])

    return {"ok": True, "items": pending_added, "pending_count": len(pending_added)}


@app.post("/api/vision/add")
async def vision_add_manual(req: Request):
    data = await req.json()
    name = (data.get("name") or "").strip()
    category = (data.get("category") or "未分类").strip()
    if not name:
        return {"ok": False, "error": "食材名不能为空"}
    item = user_db.add_fridge_item(name=name, category=category, source="manual")
    _fridge_state["inventory"] = [
        {"name": it["name"], "category": it["category"], "zone": it["zone"]}
        for it in user_db.list_fridge_items()
    ]
    return {"ok": True, "item": item}


@app.get("/api/vision/items")
async def vision_list_items():
    items = user_db.list_fridge_items()
    by_zone = user_db.list_fridge_items_by_zone()
    return {"ok": True, "items": items, "by_zone": by_zone}


@app.post("/api/vision/items/{name}/dates")
async def vision_update_item_dates(name: str, req: Request):
    data = await req.json()
    pd_raw = data.get("production_date")
    sl_raw = data.get("shelf_life_days")
    pd = _normalize_date_str(pd_raw) if pd_raw else None
    try:
        sl_days = int(sl_raw) if sl_raw is not None and str(sl_raw).strip() != "" else None
    except (ValueError, TypeError):
        sl_days = None
    item = user_db.update_fridge_item_dates(name, production_date=pd, shelf_life_days=sl_days)
    if not item:
        return {"ok": False, "error": "食材不存在"}
    return {"ok": True, "item": item}


@app.post("/api/vision/estimate_shelf_life")
async def vision_estimate_shelf_life(req: Request):
    # LLM估算保质期（线程池避免阻塞）
    data = await req.json()
    name = (data.get("name") or "").strip()
    category = (data.get("category") or "").strip()
    production_date = (data.get("production_date") or "").strip()
    if not name:
        return {"ok": False, "error": "缺少食材名称"}

    # 关键：把同步阻塞的 LLM 调用放到线程池里跑，否则会卡死 FastAPI 事件循环
    # 进而拖慢 /api/vision/feed 的 MJPEG 流，造成实时识别画面卡顿
    days = await asyncio.to_thread(_estimate_shelf_life_for, name, category)
    if not days:
        return {"ok": False, "error": "估算失败"}

    pd_norm = _normalize_date_str(production_date) if production_date else None
    item = user_db.update_fridge_item_dates(name, production_date=pd_norm, shelf_life_days=days)
    return {"ok": True, "shelf_life_days": int(days), "item": item}


@app.delete("/api/vision/items/{name}")
async def vision_delete_item(name: str):
    ok = user_db.delete_fridge_item_by_name(name)
    _fridge_state["inventory"] = [
        {"name": it["name"], "category": it["category"], "zone": it["zone"]}
        for it in user_db.list_fridge_items()
    ]
    return {"ok": ok}


# 食材数据库批量持久化 API
@app.post("/api/fridge/items/bulk")
async def fridge_items_bulk(req: Request):
    # 批量写入冰箱食材库
    data = await req.json()
    items = data.get("items") or []
    if not isinstance(items, list):
        return {"ok": False, "error": "items 必须是数组"}

    saved = []
    for it in items:
        if not isinstance(it, dict):
            continue
        try:
            name = (it.get("name") or "").strip()
            if not name:
                continue
            category = (it.get("category") or "未分类").strip() or "未分类"
            # 同时接受 camelCase（前端） / snake_case（后端）
            pd_raw  = it.get("productionDate") or it.get("production_date")
            exp_raw = it.get("expirationDate") or it.get("expiration_date")
            sl_days = it.get("shelfLifeDays") or it.get("shelf_life_days")
            # shelfLife 字符串（"30天"/"6个月"/"1年"）兜底转天数
            if sl_days is None:
                sl_str = it.get("shelfLife") or it.get("shelf_life")
                if sl_str:
                    sl_days = _shelf_life_str_to_days(str(sl_str))
            try:
                sl_days = int(sl_days) if sl_days not in (None, "") else None
            except (TypeError, ValueError):
                sl_days = None
            pd  = _normalize_date_str(pd_raw)  if pd_raw  else None
            exp = _normalize_date_str(exp_raw) if exp_raw else None

            item = user_db.add_fridge_item(
                name=name,
                category=category,
                source=(it.get("source") or "image"),
                production_date=pd,
                shelf_life_days=sl_days,
                expiration_date=exp,
            )
            saved.append(item)
        except Exception:
            continue

    # 同步内存状态（多智能体直接读 _fridge_state.inventory 的代码也能拿到）
    _fridge_state["inventory"] = [
        {"name": it["name"], "category": it["category"], "zone": it["zone"]}
        for it in user_db.list_fridge_items()
    ]
    _fridge_state["last_updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return {"ok": True, "saved": len(saved), "items": saved}


@app.post("/api/fridge/items/bulk_delete")
async def fridge_items_bulk_delete(req: Request):
    data = await req.json()
    names = data.get("names") or []
    if not isinstance(names, list):
        return {"ok": False, "error": "names 必须是数组"}
    deleted = 0
    for name in names:
        if not isinstance(name, str) or not name.strip():
            continue
        if user_db.delete_fridge_item_by_name(name.strip()):
            deleted += 1
    _fridge_state["inventory"] = [
        {"name": it["name"], "category": it["category"], "zone": it["zone"]}
        for it in user_db.list_fridge_items()
    ]
    return {"ok": True, "deleted": deleted}


def _compute_pending_expiration(item):
    # 计算截止日期
    pd = item.get("production_date")
    sl = item.get("shelf_life_days")
    if not pd or not sl:
        return None
    try:
        pd_norm = _normalize_date_str(pd) or pd
        d = datetime.strptime(pd_norm, "%Y-%m-%d")
        from datetime import timedelta
        return (d + timedelta(days=int(sl))).strftime("%Y-%m-%d")
    except Exception:
        return None


def _enrich_pending_items(items):
    # 注入 expiration_date
    out = []
    for it in items:
        cp = dict(it)
        cp["expiration_date"] = _compute_pending_expiration(cp)
        out.append(cp)
    return out


# 待补录食材 API
@app.get("/api/vision/pending")
async def vision_pending_list():
    with _pending_lock:
        items = list(_pending_items.values())
    return {"ok": True, "items": _enrich_pending_items(items)}


@app.post("/api/vision/pending/save")
async def vision_pending_save(req: Request):
    data = await req.json()
    name = (data.get("name") or "").strip()
    pd_raw = data.get("production_date")
    pd = _normalize_date_str(pd_raw) if pd_raw else None
    if not name:
        return {"ok": False, "error": "缺少食材名称"}
    if not pd:
        return {"ok": False, "error": "请输入食材的生产日期"}
    with _pending_lock:
        cur = _pending_items.get(name)
    if not cur:
        return {"ok": False, "error": "该食材不在待补录列表"}
    sl = cur.get("shelf_life_days")
    if not sl:
        return {"ok": False, "error": "AI 还在估算保质期，请稍候再试"}
    item = user_db.add_fridge_item(
        name=name,
        category=cur.get("category") or "未分类",
        source=cur.get("source") or "vision",
        production_date=pd,
        shelf_life_days=int(sl),
    )
    with _pending_lock:
        _pending_items.pop(name, None)
    _fridge_state["inventory"] = [
        {"name": it["name"], "category": it["category"], "zone": it["zone"]}
        for it in user_db.list_fridge_items()
    ]
    _fridge_state["last_updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return {"ok": True, "item": item}


@app.delete("/api/vision/pending/{name}")
async def vision_pending_delete(name: str):
    with _pending_lock:
        existed = _pending_items.pop(name, None) is not None
    return {"ok": existed}


@app.post("/api/vision/pending/{name}/estimate")
async def vision_pending_estimate(name: str):
    with _pending_lock:
        cur = _pending_items.get(name)
        if not cur:
            return {"ok": False, "error": "该食材不在待补录列表"}
        category = cur.get("category") or ""
        cur["estimating"] = True
    days = await asyncio.to_thread(_estimate_shelf_life_for, name, category)
    with _pending_lock:
        cur = _pending_items.get(name)
        if cur is not None:
            if days:
                cur["shelf_life_days"] = int(days)
            cur["estimating"] = False
    if not days:
        return {"ok": False, "error": "估算失败"}
    return {"ok": True, "shelf_life_days": int(days)}


# 营养数据库查询
@app.get("/api/nutrition/db/search")
async def nutrition_db_search(q: str):
    from python.modules.nutrition_db import find_food
    result = find_food(q)
    if result:
        return {"found": True, "data": result}
    return {"found": False}


@app.get("/api/nutrition/db/stats")
async def nutrition_db_stats():
    from python.modules.nutrition_db import get_stats
    return get_stats()


# 营养趋势
@app.get("/api/nutrition/trend")
async def nutrition_trend(days: int = 7):
    records = user_db.get_recent_meals(days=days)
    from collections import defaultdict
    daily = defaultdict(lambda: {"kcal": 0, "protein_g": 0, "carb_g": 0, "fat_g": 0, "foods": []})
    for rec in records:
        date_key = rec["recorded_at"][:10] if rec.get("recorded_at") else "unknown"
        nut = rec.get("total_nutrition", {})
        daily[date_key]["kcal"] += float(nut.get("kcal", 0) or 0)
        daily[date_key]["protein_g"] += float(nut.get("protein_g", 0) or 0)
        daily[date_key]["carb_g"] += float(nut.get("carb_g", 0) or 0)
        daily[date_key]["fat_g"] += float(nut.get("fat_g", 0) or 0)
        daily[date_key]["foods"].extend(rec.get("foods", []))
    return {"trend": dict(daily), "total_records": len(records)}


# 饮食记录
@app.get("/api/meals")
async def list_meals(user_name: str = "", limit: int = 20):
    return {"meals": user_db.list_meal_records(user_name=user_name, limit=limit)}


@app.post("/api/meals/{record_id}/confirm")
async def confirm_meal(record_id: int):
    result = user_db.confirm_meal_record(record_id)
    if result:
        return {"success": True, "record": result}
    return {"success": False, "error": "记录不存在"}


@app.get("/api/decision-matrix")
async def get_decision_matrix():
    if _orch and hasattr(_orch, 'matrix'):
        return _orch.matrix.to_dict()
    return {"proposals": {}, "ranking": []}


@app.get("/api/constraint-check")
async def get_constraint_check():
    if _orch and hasattr(_orch, 'checker'):
        return {
            "violations": _orch.checker.to_dict_list(),
            "summary": _orch.checker.get_violation_summary()
        }
    return {"violations": [], "summary": ""}


# 静态文件服务
_BASE = os.path.dirname(os.path.abspath(__file__))
_HTML_DIR = os.path.join(_BASE, "html")
_STATIC_DIR = os.path.join(_BASE, "static")
_IMAGE_DIR = os.path.join(_BASE, "image")

if os.path.isdir(_STATIC_DIR):
    app.mount("/static", StaticFiles(directory=_STATIC_DIR), name="static")
if os.path.isdir(_IMAGE_DIR):
    app.mount("/image", StaticFiles(directory=_IMAGE_DIR), name="image")
_REALFOOD_DIR = os.path.join(_BASE, "realfood.gov2")

# 图片路径代理
# 原站图片走 Cloudflare CDN 或 Next.js Image Optimization，本地均无这些服务
# 统一拦截所有图片请求，从 realfood.gov2/images/ 返回原图

def _resolve_realfood_image(url_path):
    # 提取并返回本地图片文件
    from fastapi.responses import FileResponse
    from urllib.parse import unquote
    path = unquote(url_path)
    # 提取 images/... 部分
    idx = path.find("/images/")
    if idx == -1:
        idx = path.find("images/")
    if idx == -1:
        return None
    rel = path[idx:].lstrip("/")
    file_path = os.path.join(_REALFOOD_DIR, rel)
    if os.path.isfile(file_path):
        suffix = file_path.rsplit(".", 1)[-1].lower()
        media = {"webp": "image/webp", "png": "image/png", "jpg": "image/jpeg",
                 "jpeg": "image/jpeg", "gif": "image/gif"}.get(suffix, "application/octet-stream")
        return FileResponse(file_path, media_type=media,
                            headers={"Cache-Control": "public, max-age=86400"})
    return None

@app.get("/cdn-cgi/image/{params:path}")
@app.get("/realfood.gov2/cdn-cgi/image/{params:path}")
async def realfood_cdn_image(params: str):
    r = _resolve_realfood_image(params)
    return r or {"error": "not found"}

@app.get("/_next/image")
async def realfood_next_image(url: str = "", w: int = 0, q: int = 0):
    r = _resolve_realfood_image(url)
    return r or {"error": "not found"}

@app.get("/images/{rest:path}")
async def realfood_images_root(rest: str):
    r = _resolve_realfood_image(f"images/{rest}")
    return r or {"error": "not found"}

if os.path.isdir(_REALFOOD_DIR):
    app.mount("/realfood.gov2", StaticFiles(directory=_REALFOOD_DIR, html=True), name="realfood")
@app.get("/")
async def _root_redirect():
    return RedirectResponse(url="/login.html")

if os.path.isdir(_HTML_DIR):
    app.mount("/", StaticFiles(directory=_HTML_DIR, html=True), name="html")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)