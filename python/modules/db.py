# SQLite 用户信息数据库模块（全站通用）

import sqlite3
import os
import json
import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Optional

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "data", "data.db")



def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    conn = _get_conn()
    /*AI辅助生成：Deepseek ,2026-2-28*/
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT    NOT NULL,
            age         INTEGER NOT NULL,
            gender      TEXT    NOT NULL DEFAULT '其他',
            height      REAL    NOT NULL,
            weight      REAL    NOT NULL,
            email       TEXT    DEFAULT '',
            personalized_needs TEXT DEFAULT '[]',
            created_at  TEXT    NOT NULL,
            updated_at  TEXT    NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_users_name ON users(name);

        /* 会话令牌表 */
        CREATE TABLE IF NOT EXISTS sessions (
            token       TEXT    PRIMARY KEY,
            user_id     INTEGER NOT NULL,
            created_at  TEXT    NOT NULL,
            expires_at  TEXT    NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
        CREATE INDEX IF NOT EXISTS idx_sessions_expires ON sessions(expires_at);

        /* 邮箱验证码表 */
        CREATE TABLE IF NOT EXISTS email_codes (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            email       TEXT    NOT NULL,
            code        TEXT    NOT NULL,
            purpose     TEXT    NOT NULL DEFAULT 'reset',
            created_at  TEXT    NOT NULL,
            expires_at  TEXT    NOT NULL,
            used        INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_email_codes_email ON email_codes(email);

        CREATE TABLE IF NOT EXISTS fridge_items (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            name             TEXT    NOT NULL,
            category         TEXT    NOT NULL DEFAULT '未分类',
            zone             TEXT    NOT NULL DEFAULT 'fridge',
            confidence       REAL    DEFAULT 1.0,
            source           TEXT    DEFAULT 'manual',
            production_date  TEXT,
            shelf_life_days  INTEGER,
            expiration_date  TEXT,
            created_at       TEXT    NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_fridge_name ON fridge_items(name);

        CREATE TABLE IF NOT EXISTS voice_chat_history (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            role        TEXT    NOT NULL,
            content     TEXT    NOT NULL,
            user_name   TEXT    DEFAULT '',
            created_at  TEXT    NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_voice_chat_created ON voice_chat_history(created_at);

        CREATE TABLE IF NOT EXISTS door_open_log (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            opened_at   TEXT    NOT NULL,
            date_key    TEXT    NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_door_log_date ON door_open_log(date_key);

        /* 留言板 */
        CREATE TABLE IF NOT EXISTS board_messages (
            id            TEXT PRIMARY KEY,
            owner_name    TEXT NOT NULL,         -- 数据库 users.name；用于权限校验，seed 数据为 "_seed_xxx" 永不被任何登录用户拥有
            display_name  TEXT NOT NULL,         -- 卡片上显示的名字，例如 "张先生"
            age           TEXT DEFAULT '',
            gender        TEXT DEFAULT '',
            module        TEXT NOT NULL,
            email         TEXT DEFAULT '',
            content       TEXT NOT NULL,
            created_at    INTEGER NOT NULL       -- 毫秒时间戳
        );
        CREATE INDEX IF NOT EXISTS idx_board_msg_module ON board_messages(module);
        CREATE INDEX IF NOT EXISTS idx_board_msg_created ON board_messages(created_at);

        CREATE TABLE IF NOT EXISTS board_replies (
            id            TEXT PRIMARY KEY,
            message_id    TEXT NOT NULL,
            owner_name    TEXT NOT NULL,
            display_name  TEXT NOT NULL,
            gender        TEXT DEFAULT '',
            content       TEXT NOT NULL,
            created_at    INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_board_reply_msg ON board_replies(message_id);

        /* 多智能体分析历史：完整存档每次分析的全部结果 */
        CREATE TABLE IF NOT EXISTS analysis_history (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at      TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
            wish            TEXT    DEFAULT '',
            user_input      TEXT    DEFAULT '',
            chat_history    TEXT    DEFAULT '[]',
            health_summary  TEXT    DEFAULT '',
            debate          TEXT    DEFAULT '[]',
            matrix          TEXT    DEFAULT '',
            letter          TEXT    DEFAULT '',
            recipe          TEXT    DEFAULT '',
            shopping        TEXT    DEFAULT '',
            tracer_steps    TEXT    DEFAULT '[]',
            graph_state     TEXT    DEFAULT '{}'
        );
        CREATE INDEX IF NOT EXISTS idx_analysis_created ON analysis_history(created_at);

        /* 每日营养累计：按 (user_id, date) 唯一；零点后会写到新的一行，
           因此"每天归零"是隐式的——查询 today 没行就返回零 */
        CREATE TABLE IF NOT EXISTS daily_nutrition (
            user_id     INTEGER NOT NULL,
            date        TEXT    NOT NULL,
            kcal        REAL    NOT NULL DEFAULT 0,
            protein_g   REAL    NOT NULL DEFAULT 0,
            carb_g      REAL    NOT NULL DEFAULT 0,
            fat_g       REAL    NOT NULL DEFAULT 0,
            fiber_g     REAL    NOT NULL DEFAULT 0,
            sodium_mg   REAL    NOT NULL DEFAULT 0,
            calcium_mg  REAL    NOT NULL DEFAULT 0,
            water_g     REAL    NOT NULL DEFAULT 0,
            food_count  INTEGER NOT NULL DEFAULT 0,
            updated_at  TEXT    NOT NULL,
            PRIMARY KEY (user_id, date)
        );
        CREATE INDEX IF NOT EXISTS idx_daily_nutrition_date ON daily_nutrition(date);

        /* 每日食物日志：每次食物分析记录一行，作为 daily_nutrition 的明细来源 */
        CREATE TABLE IF NOT EXISTS daily_food_log (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER NOT NULL,
            date        TEXT    NOT NULL,
            food_name   TEXT    NOT NULL,
            nutrition   TEXT    NOT NULL DEFAULT '{}',
            kcal        REAL    NOT NULL DEFAULT 0,
            protein_g   REAL    NOT NULL DEFAULT 0,
            carb_g      REAL    NOT NULL DEFAULT 0,
            fat_g       REAL    NOT NULL DEFAULT 0,
            fiber_g     REAL    NOT NULL DEFAULT 0,
            sodium_mg   REAL    NOT NULL DEFAULT 0,
            calcium_mg  REAL    NOT NULL DEFAULT 0,
            water_g     REAL    NOT NULL DEFAULT 0,
            created_at  TEXT    NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_food_log_user_date ON daily_food_log(user_id, date);

        /* 今日计划：用户主动添加的待吃食物（来自社区食谱"加入今日计划"或手动输入） */
        CREATE TABLE IF NOT EXISTS daily_plan (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER NOT NULL,
            date        TEXT    NOT NULL,
            food_name   TEXT    NOT NULL,
            source      TEXT    NOT NULL DEFAULT 'manual',  -- manual / community
            kcal        REAL    DEFAULT 0,
            nutrition   TEXT    DEFAULT '{}',
            created_at  TEXT    NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_daily_plan_user_date ON daily_plan(user_id, date);
        CREATE UNIQUE INDEX IF NOT EXISTS uniq_daily_plan_user_date_name ON daily_plan(user_id, date, food_name);

        /* 补货待办：从今日计划与冰箱差集自动生成 */
        CREATE TABLE IF NOT EXISTS shopping_todo (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER NOT NULL,
            date        TEXT    NOT NULL,
            ingredient  TEXT    NOT NULL,
            source      TEXT    NOT NULL DEFAULT 'plan',  -- plan / manual / agent
            from_food   TEXT    DEFAULT '',                -- 来自哪个计划食物
            plan_id     INTEGER DEFAULT 0,
            done        INTEGER NOT NULL DEFAULT 0,
            created_at  TEXT    NOT NULL
        );
        CREATE UNIQUE INDEX IF NOT EXISTS uniq_shopping_todo_user_date_ing ON shopping_todo(user_id, date, ingredient);
        CREATE INDEX IF NOT EXISTS idx_shopping_todo_user_date ON shopping_todo(user_id, date);

        /* 饮食记录：Agent推荐食谱 → 用户确认 → 营养追踪闭环 */
        CREATE TABLE IF NOT EXISTS meal_records (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            user_name     TEXT    NOT NULL,
            meal_type     TEXT    NOT NULL DEFAULT 'lunch',
            foods         TEXT    NOT NULL DEFAULT '[]',
            total_nutrition TEXT  DEFAULT '{}',
            source        TEXT    DEFAULT 'agent',
            status        TEXT    DEFAULT 'planned',
            recorded_at   TEXT    NOT NULL,
            confirmed_at  TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_meal_user_date ON meal_records(user_name, recorded_at);
    """)
    # 旧库迁移：为已存在的表补字段
    def _migrate_table(table, col_defs):
        cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        for col, ddl in col_defs:
            if col not in cols:
                conn.execute(ddl)

    _migrate_table("fridge_items", [
        ("production_date", "ALTER TABLE fridge_items ADD COLUMN production_date TEXT"),
        ("shelf_life_days", "ALTER TABLE fridge_items ADD COLUMN shelf_life_days INTEGER"),
        ("expiration_date", "ALTER TABLE fridge_items ADD COLUMN expiration_date TEXT"),
        ("user_id", "ALTER TABLE fridge_items ADD COLUMN user_id INTEGER NOT NULL DEFAULT 0"),
    ])
    _migrate_table("users", [
        ("password_hash", "ALTER TABLE users ADD COLUMN password_hash TEXT DEFAULT ''"),
    ])
    _migrate_table("voice_chat_history", [
        ("user_id", "ALTER TABLE voice_chat_history ADD COLUMN user_id INTEGER NOT NULL DEFAULT 0"),
    ])
    _migrate_table("meal_records", [
        ("user_id", "ALTER TABLE meal_records ADD COLUMN user_id INTEGER NOT NULL DEFAULT 0"),
    ])
    _migrate_table("analysis_history", [
        ("user_id", "ALTER TABLE analysis_history ADD COLUMN user_id INTEGER NOT NULL DEFAULT 0"),
    ])
    _migrate_table("door_open_log", [
        ("user_id", "ALTER TABLE door_open_log ADD COLUMN user_id INTEGER NOT NULL DEFAULT 0"),
    ])
    conn.commit()
    conn.close()


# CRUD

def create_user(name: str, age: int, gender: str, height: float,
                weight: float, email: str = "",
                personalized_needs: list[str] | None = None) -> dict:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    needs_json = json.dumps(personalized_needs or [], ensure_ascii=False)
    conn = _get_conn()
    cur = conn.execute(
        """INSERT INTO users (name,age,gender,height,weight,email,personalized_needs,created_at,updated_at)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (name, age, gender, height, weight, email, needs_json, now, now)
    )
    conn.commit()
    user = get_user_by_id(cur.lastrowid, conn)
    conn.close()
    return user


def get_user_by_id(uid: int, conn: sqlite3.Connection | None = None) -> dict | None:
    close = conn is None
    if close:
        conn = _get_conn()
    row = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if close:
        conn.close()
    return _row_to_dict(row) if row else None


def find_users_by_name(name: str) -> list[dict]:
    conn = _get_conn()
    rows = conn.execute(
        "SELECT * FROM users WHERE name LIKE ? ORDER BY updated_at DESC",
        (f"%{name}%",)
    ).fetchall()
    conn.close()
    return [_row_to_dict(r) for r in rows]


def get_user_by_name_exact(name: str) -> dict | None:
    conn = _get_conn()
    row = conn.execute(
        "SELECT * FROM users WHERE name=? ORDER BY updated_at DESC LIMIT 1",
        (name,)
    ).fetchone()
    conn.close()
    return _row_to_dict(row) if row else None


def list_all_users() -> list[dict]:
    conn = _get_conn()
    rows = conn.execute("SELECT * FROM users ORDER BY updated_at DESC").fetchall()
    conn.close()
    return [_row_to_dict(r) for r in rows]


def update_user(uid: int, **fields) -> dict | None:
    if not fields:
        return get_user_by_id(uid)
    if "personalized_needs" in fields and isinstance(fields["personalized_needs"], list):
        fields["personalized_needs"] = json.dumps(fields["personalized_needs"], ensure_ascii=False)
    fields["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    set_clause = ", ".join(f"{k}=?" for k in fields)
    values = list(fields.values()) + [uid]
    conn = _get_conn()
    conn.execute(f"UPDATE users SET {set_clause} WHERE id=?", values)
    conn.commit()
    user = get_user_by_id(uid, conn)
    conn.close()
    return user


def delete_user(uid: int) -> bool:
    conn = _get_conn()
    cur = conn.execute("DELETE FROM users WHERE id=?", (uid,))
    conn.commit()
    conn.close()
    return cur.rowcount > 0

def delete_user_by_name(name: str) -> bool:
    conn = _get_conn()
    cur = conn.execute("DELETE FROM users WHERE name = ?", (name,))
    conn.commit()
    conn.close()
    return cur.rowcount > 0


def upsert_user(name: str, age: int, gender: str, height: float,
                weight: float, email: str = "",
                personalized_needs: list[str] | None = None) -> dict:
    # 按姓名精确匹配：存在则更新，不存在则创建
    existing = get_user_by_name_exact(name)
    if existing:
        return update_user(
            existing["id"],
            age=age, gender=gender, height=height, weight=weight,
            email=email, personalized_needs=personalized_needs or []
        )
    return create_user(name, age, gender, height, weight, email, personalized_needs)


# 工具函数

def _row_to_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
    try:
        d["personalized_needs"] = json.loads(d.get("personalized_needs", "[]"))
    except (json.JSONDecodeError, TypeError):
        d["personalized_needs"] = []
    return d


def get_user_profile_for_agent(name: str) -> str:
    # 返回用户画像的自然语言摘要，供智能体调用
    user = get_user_by_name_exact(name)
    if not user:
        return f"未找到名为「{name}」的用户信息。"
    needs = "、".join(user["personalized_needs"]) if user["personalized_needs"] else "无"
    bmi = user["weight"] / ((user["height"] / 100) ** 2)
    return (
        f"用户：{user['name']}，{user['gender']}，{user['age']}岁，"
        f"身高{user['height']}cm，体重{user['weight']}kg，BMI={bmi:.1f}，"
        f"邮箱：{user['email'] or '未填写'}，"
        f"个性化需求：{needs}。"
    )


# 用户角色分类（供多智能体根据当前用户年龄定位主体）
def classify_user_role(age: int | None) -> dict:
    # 根据年龄分为 child / adult / elderly，返回提示词本地化字段
    try:
        age_val = int(age) if age is not None else 30
    except (TypeError, ValueError):
        age_val = 30

    if age_val < 14:
        return {
            "role":              "child",
            "age":               age_val,
            "subject":           "小朋友",          # 主体称呼
            "subject_address":   "小朋友",          # 第二人称称呼
            "subject_descriptor": "儿童",            # 描述性词
            "family_word":       "家庭",
            "doctor_title":      "儿科营养主任医师",
            "doctor_specialty":  "儿童成长发育与营养管理",
            "chat_helper_title": "儿童营养小助手",
            "caretaker_relation": "哥哥姐姐",       # 心理顾问扮演的关系
            "relative_word":     "家长",
            "tone_note":         "语言要简单亲切、像哥哥姐姐对小朋友一样，多用鼓励，避免医学术语",
        }
    if age_val < 60:
        return {
            "role":              "adult",
            "age":               age_val,
            "subject":           "用户",
            "subject_address":   "您",
            "subject_descriptor": "成年用户",
            "family_word":       "家庭",
            "doctor_title":      "营养科主任医师",
            "doctor_specialty":  "成年人营养与慢性病预防",
            "chat_helper_title": "贴心生活助手",
            "caretaker_relation": "贴心朋友",
            "relative_word":     "朋友",
            "tone_note":         "成年人视角，平衡健康与生活品质，可以使用专业术语但要解释清楚",
        }
    return {
        "role":              "elderly",
        "age":               age_val,
        "subject":           "老人",
        "subject_address":   "爷爷/奶奶",
        "subject_descriptor": "老人",
        "family_word":       "家庭",
        "doctor_title":      "老年科主任医师",
        "doctor_specialty":  "老年人慢性病管理",
        "chat_helper_title": "养老辅助助手",
        "caretaker_relation": "孙辈",
        "relative_word":     "长辈",
        "tone_note":         "重点照顾慢性病和消化能力，语气温暖，像孙辈对长辈一样尊重",
    }


# 冰箱食材 CRUD

ZONE_RULES = {
    "水果": "veggie", "蔬菜": "veggie", "根茎类": "fridge",
    "坚果豆类": "door", "调味品": "door", "饮品": "door",
    "肉类": "freezer", "冷冻": "freezer", "海鲜": "freezer",
    "乳制品": "fridge", "蛋类": "fridge", "主食": "fridge",
}
FROZEN_KEYWORDS = ["鱼", "虾", "肉", "排骨", "鸡", "鸭", "冷冻", "冰淇淋", "牛排", "猪", "羊"]


def classify_food_zone(name: str, category: str) -> str:
    if any(k in name for k in FROZEN_KEYWORDS):
        return "freezer"
    return ZONE_RULES.get(category, "fridge")


def _compute_expiration(production_date: str | None, shelf_life_days: int | None) -> str | None:
    if not production_date or not shelf_life_days:
        return None
    try:
        from datetime import datetime as _dt, timedelta
        pd = _dt.strptime(production_date, "%Y-%m-%d")
        return (pd + timedelta(days=int(shelf_life_days))).strftime("%Y-%m-%d")
    except Exception:
        return None


def add_fridge_item(name: str, category: str = "未分类",
                    source: str = "manual", confidence: float = 1.0,
                    production_date: str | None = None,
                    shelf_life_days: int | None = None,
                    expiration_date: str | None = None) -> dict:
    zone = classify_food_zone(name, category)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if not expiration_date:
        expiration_date = _compute_expiration(production_date, shelf_life_days)
    conn = _get_conn()
    # 避免重复
    existing = conn.execute("SELECT * FROM fridge_items WHERE name=?", (name,)).fetchone()
    if existing:
        # 已有日期数据保留，缺的才用新值补
        ex = dict(existing)
        new_pd = ex.get("production_date") or production_date
        new_sl = ex.get("shelf_life_days") or shelf_life_days
        new_exp = ex.get("expiration_date") or expiration_date or _compute_expiration(new_pd, new_sl)
        conn.execute(
            "UPDATE fridge_items SET category=?,zone=?,confidence=?,source=?,"
            "production_date=?,shelf_life_days=?,expiration_date=?,created_at=? WHERE id=?",
            (category, zone, confidence, source, new_pd, new_sl, new_exp, now, existing["id"]))
        conn.commit()
        item = dict(conn.execute("SELECT * FROM fridge_items WHERE id=?", (existing["id"],)).fetchone())
        conn.close()
        return item
    cur = conn.execute(
        "INSERT INTO fridge_items (name,category,zone,confidence,source,"
        "production_date,shelf_life_days,expiration_date,created_at) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (name, category, zone, confidence, source,
         production_date, shelf_life_days, expiration_date, now))
    conn.commit()
    item = dict(conn.execute("SELECT * FROM fridge_items WHERE id=?", (cur.lastrowid,)).fetchone())
    conn.close()
    return item


def update_fridge_item_dates(name: str,
                              production_date: str | None = None,
                              shelf_life_days: int | None = None) -> dict | None:
    conn = _get_conn()
    row = conn.execute("SELECT * FROM fridge_items WHERE name=?", (name,)).fetchone()
    if not row:
        conn.close()
        return None
    cur_d = dict(row)
    pd = production_date if production_date is not None else cur_d.get("production_date")
    sl = shelf_life_days if shelf_life_days is not None else cur_d.get("shelf_life_days")
    exp = _compute_expiration(pd, sl)
    conn.execute(
        "UPDATE fridge_items SET production_date=?,shelf_life_days=?,expiration_date=? WHERE id=?",
        (pd, sl, exp, cur_d["id"]))
    conn.commit()
    item = dict(conn.execute("SELECT * FROM fridge_items WHERE id=?", (cur_d["id"],)).fetchone())
    conn.close()
    return item


def list_fridge_items() -> list[dict]:
    conn = _get_conn()
    rows = conn.execute("SELECT * FROM fridge_items ORDER BY created_at DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def list_fridge_items_by_zone() -> dict[str, list[dict]]:
    items = list_fridge_items()
    zones: dict[str, list[dict]] = {}
    for it in items:
        zones.setdefault(it["zone"], []).append(it)
    return zones


def delete_fridge_item(item_id: int) -> bool:
    conn = _get_conn()
    cur = conn.execute("DELETE FROM fridge_items WHERE id=?", (item_id,))
    conn.commit()
    conn.close()
    return cur.rowcount > 0


def delete_fridge_item_by_name(name: str) -> bool:
    conn = _get_conn()
    cur = conn.execute("DELETE FROM fridge_items WHERE name=?", (name,))
    conn.commit()
    conn.close()
    return cur.rowcount > 0


def clear_fridge_items() -> int:
    conn = _get_conn()
    cur = conn.execute("DELETE FROM fridge_items")
    conn.commit()
    conn.close()
    return cur.rowcount


# 语音助手聊天记录 CRUD
VOICE_CHAT_MAX_RECORDS = 100  # 单用户最多保留 100 条聊天记录，超出按时间最早的自动淘汰


def add_voice_chat_message(role: str, content: str, user_name: str = "") -> dict:
    role = (role or "").strip() or "user"
    content = (content or "").strip()
    if not content:
        return {}
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = _get_conn()
    cur = conn.execute(
        "INSERT INTO voice_chat_history (role, content, user_name, created_at) VALUES (?,?,?,?)",
        (role, content, user_name or "", now),
    )
    new_id = cur.lastrowid
    # LRU 淘汰：超过容量上限就按 id 删除最早的
    total = conn.execute("SELECT COUNT(*) FROM voice_chat_history").fetchone()[0]
    if total > VOICE_CHAT_MAX_RECORDS:
        excess = total - VOICE_CHAT_MAX_RECORDS
        conn.execute(
            "DELETE FROM voice_chat_history WHERE id IN ("
            "  SELECT id FROM voice_chat_history ORDER BY id ASC LIMIT ?"
            ")",
            (excess,),
        )
    conn.commit()
    row = conn.execute("SELECT * FROM voice_chat_history WHERE id=?", (new_id,)).fetchone()
    conn.close()
    return dict(row) if row else {}


def list_voice_chat_history(limit: int = VOICE_CHAT_MAX_RECORDS) -> list[dict]:
    conn = _get_conn()
    rows = conn.execute(
        "SELECT * FROM voice_chat_history ORDER BY id ASC LIMIT ?", (int(limit),)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def clear_voice_chat_history() -> int:
    conn = _get_conn()
    cur = conn.execute("DELETE FROM voice_chat_history")
    conn.commit()
    conn.close()
    return cur.rowcount


# 冰箱开门日志 CRUD（按天分组，零点自动归零）
def add_door_open_event() -> dict:
    now = datetime.now()
    conn = _get_conn()
    cur = conn.execute(
        "INSERT INTO door_open_log (opened_at, date_key) VALUES (?, ?)",
        (now.strftime("%Y-%m-%d %H:%M:%S"), now.strftime("%Y-%m-%d"))
    )
    conn.commit()
    new_id = cur.lastrowid
    conn.close()
    return {"id": new_id, "opened_at": now.strftime("%Y-%m-%d %H:%M:%S")}


def get_door_opens_today() -> dict:
    # 按小时聚合返回今天的开门事件
    today = datetime.now().strftime("%Y-%m-%d")
    conn = _get_conn()
    rows = conn.execute(
        "SELECT opened_at FROM door_open_log WHERE date_key=? ORDER BY opened_at",
        (today,)
    ).fetchall()
    conn.close()
    hourly = [0] * 24
    times: list[str] = []
    for r in rows:
        ts = r["opened_at"] if isinstance(r, sqlite3.Row) else r[0]
        times.append(ts)
        try:
            h = int(ts.split(" ")[1].split(":")[0])
            if 0 <= h < 24:
                hourly[h] += 1
        except Exception:
            continue
    return {"date": today, "total": len(rows), "hourly": hourly, "times": times}


# 留言板 CRUD
import time as _time

# seed 数据：6 条历史留言，启动时若 board_messages 为空就插入。
# owner_name 全部以 "_seed_" 开头，永远不会匹配到任何登录用户 → 这些 seed 留言对所有人都不可删除
_BOARD_SEED = [
    {
        "id": "msg1", "owner": "_seed_wei", "display": "魏先生", "age": "30", "gender": "男",
        "module": "饮食疑问互助解答", "email": "wei@example.com",
        "content": "请问每天应该摄入多少蛋白质才合适？我是一名健身爱好者，想了解一下专业的营养建议。",
        "offset_days": 3,
        "replies": [
            {"id": "comm1", "owner": "_seed_wang", "display": "营养小王", "gender": "",
             "content": "一般成年人每天每公斤体重需要0.8-1.0克蛋白质，健身爱好者可以增加到1.2-1.6克/公斤体重。",
             "offset_days": 2},
            {"id": "comm2", "owner": "_seed_coach", "display": "健身教练", "gender": "",
             "content": "除了蛋白质的量，还要注意蛋白质的质量，优质蛋白如鸡胸肉、鱼肉、鸡蛋、牛奶等都是不错的选择。",
             "offset_days": 2},
        ],
    },
    {
        "id": "msg2", "owner": "_seed_li", "display": "李女士", "age": "25", "gender": "女",
        "module": "饮食疑问互助解答", "email": "li@example.com",
        "content": "请问如何合理搭配素食饮食，确保营养均衡？",
        "offset_days": 4, "replies": [],
    },
    {
        "id": "msg3", "owner": "_seed_wang2", "display": "王女士", "age": "35", "gender": "女",
        "module": "食材挑选和避坑指南", "email": "wang@example.com",
        "content": "请问如何挑选新鲜的菠菜？有什么实用的辨别方法吗？",
        "offset_days": 5,
        "replies": [
            {"id": "comm3", "owner": "_seed_food_expert", "display": "食材专家", "gender": "",
             "content": "挑选菠菜时，应注意颜色鲜艳、叶片挺括、无虫蛀，轻轻按压有弹性。另外，新鲜菠菜通常带有自然的清香味。",
             "offset_days": 4},
            {"id": "comm4", "owner": "_seed_farmer", "display": "菜农", "gender": "",
             "content": "早晨刚采摘的蔬菜最新鲜，建议选择当地应季蔬菜，不仅新鲜而且营养成分更高。",
             "offset_days": 4},
        ],
    },
    {
        "id": "msg4", "owner": "_seed_zhao", "display": "赵先生", "age": "40", "gender": "男",
        "module": "食材挑选和避坑指南", "email": "zhao@example.com",
        "content": "如何辨别注水肉？有什么简单有效的方法吗？",
        "offset_days": 6, "replies": [],
    },
    {
        "id": "msg5", "owner": "_seed_chen", "display": "陈女士", "age": "45", "gender": "女",
        "module": "控糖控盐饮食心得", "email": "chen@example.com",
        "content": "有什么好的控糖方法吗？我最近血糖有点偏高，想通过饮食调整。",
        "offset_days": 7,
        "replies": [
            {"id": "comm5", "owner": "_seed_nutri_advisor", "display": "营养顾问", "gender": "",
             "content": "控糖建议：1.选择低GI食物，如全谷物、蔬菜；2.控制碳水化合物摄入量；3.增加膳食纤维；4.合理分配三餐；5.避免精制糖和加工食品。",
             "offset_days": 6},
            {"id": "comm6", "owner": "_seed_diabetic", "display": "糖尿病患者", "gender": "",
             "content": "我通过饮食控制成功降低了血糖，建议少吃多餐，避免饮食过饱，同时配合适量的运动。",
             "offset_days": 6},
        ],
    },
    {
        "id": "msg6", "owner": "_seed_sun", "display": "孙女士", "age": "50", "gender": "女",
        "module": "四季养生食材推荐", "email": "sun@example.com",
        "content": "春季适合吃什么食材养生？有什么推荐的食谱吗？",
        "offset_days": 8,
        "replies": [
            {"id": "comm7", "owner": "_seed_ys_expert", "display": "养生专家", "gender": "",
             "content": "春季养生食材推荐：1.春笋：清热解腻；2.菠菜：养血润燥；3.荠菜：健脾开胃；4.枸杞：养肝明目；5.山药：健脾补肺。推荐食谱：春笋炒肉片、菠菜汤、荠菜馄饨。",
             "offset_days": 7},
            {"id": "comm8", "owner": "_seed_tcm", "display": "中医", "gender": "",
             "content": "春季对应肝脏，建议多吃绿色蔬菜，有助于肝气疏泄。同时，应食用温补食物，如乌梅、山楂等，有助于收敛肝气。",
             "offset_days": 7},
        ],
    },
]

/**/

def seed_board_if_empty():
    conn = _get_conn()
    cnt = conn.execute("SELECT COUNT(*) FROM board_messages").fetchone()[0]
    if cnt > 0:
        conn.close()
        return
    now_ms = int(_time.time() * 1000)
    one_day = 86400000
    for m in _BOARD_SEED:
        conn.execute(
            "INSERT INTO board_messages (id, owner_name, display_name, age, gender, module, email, content, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (m["id"], m["owner"], m["display"], m["age"], m["gender"], m["module"], m["email"],
             m["content"], now_ms - m["offset_days"] * one_day),
        )
        for r in m["replies"]:
            conn.execute(
                "INSERT INTO board_replies (id, message_id, owner_name, display_name, gender, content, created_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (r["id"], m["id"], r["owner"], r["display"], r["gender"],
                 r["content"], now_ms - r["offset_days"] * one_day),
            )
    conn.commit()
    conn.close()


def list_board_messages() -> list[dict]:
    conn = _get_conn()
    msg_rows = conn.execute(
        "SELECT * FROM board_messages ORDER BY created_at DESC"
    ).fetchall()
    reply_rows = conn.execute(
        "SELECT * FROM board_replies ORDER BY created_at ASC"
    ).fetchall()
    conn.close()
    msgs = []
    by_id = {}
    for r in msg_rows:
        d = dict(r)
        d["replies"] = []
        msgs.append(d)
        by_id[d["id"]] = d
    for r in reply_rows:
        d = dict(r)
        if d["message_id"] in by_id:
            by_id[d["message_id"]]["replies"].append(d)
    return msgs


def add_board_message(owner_name: str, display_name: str, module: str, content: str,
                      age: str = "", gender: str = "", email: str = "") -> dict:
    if not owner_name or not display_name or not module or not content:
        raise ValueError("missing fields")
    new_id = "u_" + str(int(_time.time() * 1000)) + "_" + str(_time.time_ns() % 100000)
    now_ms = int(_time.time() * 1000)
    conn = _get_conn()
    conn.execute(
        "INSERT INTO board_messages (id, owner_name, display_name, age, gender, module, email, content, created_at) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (new_id, owner_name, display_name, age or "", gender or "", module, email or "", content, now_ms),
    )
    conn.commit()
    row = dict(conn.execute("SELECT * FROM board_messages WHERE id=?", (new_id,)).fetchone())
    row["replies"] = []
    conn.close()
    return row


def delete_board_message(message_id: str, owner_name: str) -> dict:
    conn = _get_conn()
    row = conn.execute("SELECT owner_name FROM board_messages WHERE id=?", (message_id,)).fetchone()
    if not row:
        conn.close()
        return {"ok": False, "error": "留言不存在"}
    if row["owner_name"] != owner_name:
        conn.close()
        return {"ok": False, "error": "您只能删除自己的留言"}
    conn.execute("DELETE FROM board_replies WHERE message_id=?", (message_id,))
    conn.execute("DELETE FROM board_messages WHERE id=?", (message_id,))
    conn.commit()
    conn.close()
    return {"ok": True}


def add_board_reply(message_id: str, owner_name: str, display_name: str, content: str, gender: str = "") -> dict:
    if not message_id or not owner_name or not display_name or not content:
        raise ValueError("missing fields")
    conn = _get_conn()
    parent = conn.execute("SELECT 1 FROM board_messages WHERE id=?", (message_id,)).fetchone()
    if not parent:
        conn.close()
        raise ValueError("parent not found")
    new_id = "r_" + str(int(_time.time() * 1000)) + "_" + str(_time.time_ns() % 100000)
    now_ms = int(_time.time() * 1000)
    conn.execute(
        "INSERT INTO board_replies (id, message_id, owner_name, display_name, gender, content, created_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (new_id, message_id, owner_name, display_name, gender or "", content, now_ms),
    )
    conn.commit()
    row = dict(conn.execute("SELECT * FROM board_replies WHERE id=?", (new_id,)).fetchone())
    conn.close()
    return row


def delete_board_reply(reply_id: str, owner_name: str) -> dict:
    conn = _get_conn()
    row = conn.execute("SELECT owner_name FROM board_replies WHERE id=?", (reply_id,)).fetchone()
    if not row:
        conn.close()
        return {"ok": False, "error": "评论不存在"}
    if row["owner_name"] != owner_name:
        conn.close()
        return {"ok": False, "error": "您只能删除自己的评论"}
    conn.execute("DELETE FROM board_replies WHERE id=?", (reply_id,))
    conn.commit()
    conn.close()
    return {"ok": True}


def cleanup_old_door_logs(keep_days: int = 30) -> int:
    from datetime import timedelta
    cutoff = (datetime.now() - timedelta(days=keep_days)).strftime("%Y-%m-%d")
    conn = _get_conn()
    cur = conn.execute("DELETE FROM door_open_log WHERE date_key < ?", (cutoff,))
    conn.commit()
    conn.close()
    return cur.rowcount


# 每日营养累计

def _today_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def add_daily_nutrition(user_id: int, deltas: dict, date_str: str | None = None) -> dict:
    # 把营养数据累加到 (user_id, today) 行，不存在则插入
    date_str = date_str or _today_str()
    user_id = int(user_id or 0)
    fields = ("kcal", "protein_g", "carb_g", "fat_g", "fiber_g",
              "sodium_mg", "calcium_mg", "water_g")
    safe = {k: float(deltas.get(k, 0) or 0) for k in fields}
    now = datetime.now().isoformat()

    conn = _get_conn()
    row = conn.execute(
        "SELECT * FROM daily_nutrition WHERE user_id=? AND date=?",
        (user_id, date_str)
    ).fetchone()

    if row:
        conn.execute(
            """UPDATE daily_nutrition SET
                 kcal       = kcal       + ?,
                 protein_g  = protein_g  + ?,
                 carb_g     = carb_g     + ?,
                 fat_g      = fat_g      + ?,
                 fiber_g    = fiber_g    + ?,
                 sodium_mg  = sodium_mg  + ?,
                 calcium_mg = calcium_mg + ?,
                 water_g    = water_g    + ?,
                 food_count = food_count + 1,
                 updated_at = ?
               WHERE user_id=? AND date=?""",
            (safe["kcal"], safe["protein_g"], safe["carb_g"], safe["fat_g"],
             safe["fiber_g"], safe["sodium_mg"], safe["calcium_mg"], safe["water_g"],
             now, user_id, date_str)
        )
    else:
        conn.execute(
            """INSERT INTO daily_nutrition
                 (user_id, date, kcal, protein_g, carb_g, fat_g, fiber_g,
                  sodium_mg, calcium_mg, water_g, food_count, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,1,?)""",
            (user_id, date_str, safe["kcal"], safe["protein_g"], safe["carb_g"],
             safe["fat_g"], safe["fiber_g"], safe["sodium_mg"], safe["calcium_mg"],
             safe["water_g"], now)
        )
    conn.commit()
    row = conn.execute(
        "SELECT * FROM daily_nutrition WHERE user_id=? AND date=?",
        (user_id, date_str)
    ).fetchone()
    conn.close()
    return dict(row) if row else {}


def get_daily_nutrition(user_id: int, date_str: str | None = None) -> dict:
    date_str = date_str or _today_str()
    user_id = int(user_id or 0)
    conn = _get_conn()
    row = conn.execute(
        "SELECT * FROM daily_nutrition WHERE user_id=? AND date=?",
        (user_id, date_str)
    ).fetchone()
    conn.close()
    if row:
        return dict(row)
    return {
        "user_id": user_id, "date": date_str,
        "kcal": 0, "protein_g": 0, "carb_g": 0, "fat_g": 0, "fiber_g": 0,
        "sodium_mg": 0, "calcium_mg": 0, "water_g": 0,
        "food_count": 0, "updated_at": "",
    }


def reset_daily_nutrition(user_id: int, date_str: str | None = None) -> int:
    date_str = date_str or _today_str()
    conn = _get_conn()
    cur = conn.execute(
        "DELETE FROM daily_nutrition WHERE user_id=? AND date=?",
        (int(user_id or 0), date_str)
    )
    conn.commit()
    conn.close()
    return cur.rowcount


# 食物日志（明细）

def add_food_log(user_id: int, food_name: str, nutrition_dict: dict,
                 deltas: dict, date_str: str | None = None) -> dict:
    date_str = date_str or _today_str()
    user_id = int(user_id or 0)
    fields = ("kcal", "protein_g", "carb_g", "fat_g", "fiber_g",
              "sodium_mg", "calcium_mg", "water_g")
    safe = {k: float(deltas.get(k, 0) or 0) for k in fields}
    now = datetime.now().isoformat()

    conn = _get_conn()
    cur = conn.execute(
        """INSERT INTO daily_food_log
             (user_id, date, food_name, nutrition,
              kcal, protein_g, carb_g, fat_g, fiber_g,
              sodium_mg, calcium_mg, water_g, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (user_id, date_str, food_name or "未命名食物", json.dumps(nutrition_dict, ensure_ascii=False),
         safe["kcal"], safe["protein_g"], safe["carb_g"], safe["fat_g"],
         safe["fiber_g"], safe["sodium_mg"], safe["calcium_mg"], safe["water_g"], now)
    )
    new_id = cur.lastrowid
    conn.commit()
    row = conn.execute("SELECT * FROM daily_food_log WHERE id=?", (new_id,)).fetchone()
    conn.close()
    if not row:
        return {}
    d = dict(row)
    try:
        d["nutrition"] = json.loads(d.get("nutrition") or "{}")
    except Exception:
        d["nutrition"] = {}
    return d


def list_food_logs(user_id: int, date_str: str | None = None) -> list[dict]:
    date_str = date_str or _today_str()
    conn = _get_conn()
    rows = conn.execute(
        "SELECT * FROM daily_food_log WHERE user_id=? AND date=? ORDER BY id ASC",
        (int(user_id or 0), date_str)
    ).fetchall()
    conn.close()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["nutrition"] = json.loads(d.get("nutrition") or "{}")
        except Exception:
            d["nutrition"] = {}
        out.append(d)
    return out


def delete_food_logs(log_ids: list[int]) -> int:
    if not log_ids:
        return 0
    conn = _get_conn()
    placeholders = ",".join("?" * len(log_ids))
    affected_rows = conn.execute(
        f"SELECT DISTINCT user_id, date FROM daily_food_log WHERE id IN ({placeholders})",
        log_ids
    ).fetchall()
    cur = conn.execute(
        f"DELETE FROM daily_food_log WHERE id IN ({placeholders})",
        log_ids
    )
    conn.commit()
    conn.close()
    # 同步重算受影响日期的 daily_nutrition
    for ar in affected_rows:
        recompute_daily_nutrition_from_logs(ar["user_id"], ar["date"])
    return cur.rowcount


def clear_food_logs_for_day(user_id: int, date_str: str | None = None) -> int:
    date_str = date_str or _today_str()
    conn = _get_conn()
    cur = conn.execute(
        "DELETE FROM daily_food_log WHERE user_id=? AND date=?",
        (int(user_id or 0), date_str)
    )
    conn.commit()
    conn.close()
    recompute_daily_nutrition_from_logs(user_id, date_str)
    return cur.rowcount


def recompute_daily_nutrition_from_logs(user_id: int, date_str: str) -> None:
    # 从 daily_food_log 重新汇总写回 daily_nutrition
    user_id = int(user_id or 0)
    conn = _get_conn()
    agg = conn.execute(
        """SELECT
              COALESCE(SUM(kcal),0)       AS kcal,
              COALESCE(SUM(protein_g),0)  AS protein_g,
              COALESCE(SUM(carb_g),0)     AS carb_g,
              COALESCE(SUM(fat_g),0)      AS fat_g,
              COALESCE(SUM(fiber_g),0)    AS fiber_g,
              COALESCE(SUM(sodium_mg),0)  AS sodium_mg,
              COALESCE(SUM(calcium_mg),0) AS calcium_mg,
              COALESCE(SUM(water_g),0)    AS water_g,
              COUNT(*)                    AS food_count
           FROM daily_food_log
           WHERE user_id=? AND date=?""",
        (user_id, date_str)
    ).fetchone()
    if not agg or agg["food_count"] == 0:
        conn.execute("DELETE FROM daily_nutrition WHERE user_id=? AND date=?",
                     (user_id, date_str))
        conn.commit()
        conn.close()
        return
    now = datetime.now().isoformat()
    exists = conn.execute(
        "SELECT 1 FROM daily_nutrition WHERE user_id=? AND date=?",
        (user_id, date_str)
    ).fetchone()
    if exists:
        conn.execute(
            """UPDATE daily_nutrition SET
                  kcal=?, protein_g=?, carb_g=?, fat_g=?, fiber_g=?,
                  sodium_mg=?, calcium_mg=?, water_g=?, food_count=?, updated_at=?
                WHERE user_id=? AND date=?""",
            (agg["kcal"], agg["protein_g"], agg["carb_g"], agg["fat_g"], agg["fiber_g"],
             agg["sodium_mg"], agg["calcium_mg"], agg["water_g"], agg["food_count"], now,
             user_id, date_str)
        )
    else:
        conn.execute(
            """INSERT INTO daily_nutrition
                 (user_id, date, kcal, protein_g, carb_g, fat_g, fiber_g,
                  sodium_mg, calcium_mg, water_g, food_count, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (user_id, date_str, agg["kcal"], agg["protein_g"], agg["carb_g"],
             agg["fat_g"], agg["fiber_g"], agg["sodium_mg"], agg["calcium_mg"],
             agg["water_g"], agg["food_count"], now)
        )
    conn.commit()
    conn.close()


# 今日计划

def add_daily_plan(user_id: int, food_name: str, source: str = "manual",
                   kcal: float = 0.0, nutrition: dict | None = None,
                   date_str: str | None = None) -> tuple[dict, bool]:
    date_str = date_str or _today_str()
    user_id = int(user_id or 0)
    food_name = (food_name or "未命名").strip() or "未命名"
    now = datetime.now().isoformat()
    conn = _get_conn()
    existing = conn.execute(
        "SELECT * FROM daily_plan WHERE user_id=? AND date=? AND food_name=?",
        (user_id, date_str, food_name)
    ).fetchone()
    if existing:
        conn.close()
        d = dict(existing)
        try:
            d["nutrition"] = json.loads(d.get("nutrition") or "{}")
        except Exception:
            d["nutrition"] = {}
        return d, True

    cur = conn.execute(
        """INSERT INTO daily_plan
             (user_id, date, food_name, source, kcal, nutrition, created_at)
           VALUES (?,?,?,?,?,?,?)""",
        (user_id, date_str, food_name, source or "manual",
         float(kcal or 0), json.dumps(nutrition or {}, ensure_ascii=False), now)
    )
    new_id = cur.lastrowid
    conn.commit()
    row = conn.execute("SELECT * FROM daily_plan WHERE id=?", (new_id,)).fetchone()
    conn.close()
    if not row:
        return {}, False
    d = dict(row)
    try:
        d["nutrition"] = json.loads(d.get("nutrition") or "{}")
    except Exception:
        d["nutrition"] = {}
    return d, False


# 补货待办

def add_shopping_todo(user_id: int, ingredient: str, source: str = "plan",
                      from_food: str = "", plan_id: int = 0,
                      date_str: str | None = None) -> dict | None:
    date_str = date_str or _today_str()
    user_id = int(user_id or 0)
    ingredient = (ingredient or "").strip()
    if not ingredient:
        return None
    conn = _get_conn()
    existing = conn.execute(
        "SELECT * FROM shopping_todo WHERE user_id=? AND date=? AND ingredient=?",
        (user_id, date_str, ingredient)
    ).fetchone()
    if existing:
        conn.close()
        return None
    now = datetime.now().isoformat()
    cur = conn.execute(
        """INSERT INTO shopping_todo
             (user_id, date, ingredient, source, from_food, plan_id, done, created_at)
           VALUES (?,?,?,?,?,?,0,?)""",
        (user_id, date_str, ingredient, source or "plan", from_food or "", int(plan_id or 0), now)
    )
    new_id = cur.lastrowid
    conn.commit()
    row = conn.execute("SELECT * FROM shopping_todo WHERE id=?", (new_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def list_shopping_todo(user_id: int, date_str: str | None = None) -> list[dict]:
    date_str = date_str or _today_str()
    conn = _get_conn()
    rows = conn.execute(
        "SELECT * FROM shopping_todo WHERE user_id=? AND date=? ORDER BY done ASC, id ASC",
        (int(user_id or 0), date_str)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def toggle_shopping_todo(todo_id: int) -> dict | None:
    conn = _get_conn()
    row = conn.execute("SELECT * FROM shopping_todo WHERE id=?", (int(todo_id),)).fetchone()
    if not row:
        conn.close()
        return None
    new_done = 0 if row["done"] else 1
    conn.execute("UPDATE shopping_todo SET done=? WHERE id=?", (new_done, int(todo_id)))
    conn.commit()
    row = conn.execute("SELECT * FROM shopping_todo WHERE id=?", (int(todo_id),)).fetchone()
    conn.close()
    return dict(row) if row else None


def delete_shopping_todo(todo_id: int) -> int:
    conn = _get_conn()
    cur = conn.execute("DELETE FROM shopping_todo WHERE id=?", (int(todo_id),))
    conn.commit()
    conn.close()
    return cur.rowcount


def clear_shopping_todo(user_id: int, date_str: str | None = None) -> int:
    date_str = date_str or _today_str()
    conn = _get_conn()
    cur = conn.execute(
        "DELETE FROM shopping_todo WHERE user_id=? AND date=?",
        (int(user_id or 0), date_str)
    )
    conn.commit()
    conn.close()
    return cur.rowcount


def list_daily_plan(user_id: int, date_str: str | None = None) -> list[dict]:
    date_str = date_str or _today_str()
    conn = _get_conn()
    rows = conn.execute(
        "SELECT * FROM daily_plan WHERE user_id=? AND date=? ORDER BY id ASC",
        (int(user_id or 0), date_str)
    ).fetchall()
    conn.close()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["nutrition"] = json.loads(d.get("nutrition") or "{}")
        except Exception:
            d["nutrition"] = {}
        out.append(d)
    return out


def delete_daily_plan(plan_id: int) -> int:
    # 删除计划，级联删除衍生的补货待办
    conn = _get_conn()
    # 先删衍生的待办
    conn.execute("DELETE FROM shopping_todo WHERE plan_id=?", (int(plan_id),))
    cur = conn.execute("DELETE FROM daily_plan WHERE id=?", (int(plan_id),))
    conn.commit()
    conn.close()
    return cur.rowcount


def clear_daily_plan(user_id: int, date_str: str | None = None) -> int:
    date_str = date_str or _today_str()
    user_id = int(user_id or 0)
    conn = _get_conn()
    # 找出当天该用户的所有 plan id
    plan_rows = conn.execute(
        "SELECT id FROM daily_plan WHERE user_id=? AND date=?",
        (user_id, date_str)
    ).fetchall()
    plan_ids = [r["id"] for r in plan_rows]
    if plan_ids:
        placeholders = ",".join("?" * len(plan_ids))
        conn.execute(
            f"DELETE FROM shopping_todo WHERE plan_id IN ({placeholders})",
            plan_ids
        )
    cur = conn.execute(
        "DELETE FROM daily_plan WHERE user_id=? AND date=?",
        (user_id, date_str)
    )
    conn.commit()
    conn.close()
    return cur.rowcount


# 分析历史 CRUD

_ANALYSIS_MAX = 10  # 最多保留 10 条历史，超出自动删最老的


def save_analysis(data: dict, user_id: int = 0) -> int:
    conn = _get_conn()
    cur = conn.execute(
        """INSERT INTO analysis_history
           (user_id, wish, user_input, chat_history, health_summary, debate,
            matrix, letter, recipe, shopping, tracer_steps, graph_state)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            user_id,
            data.get("wish", ""),
            data.get("user_input", ""),
            json.dumps(data.get("chat_history", []), ensure_ascii=False),
            data.get("health_summary", ""),
            json.dumps(data.get("debate", []), ensure_ascii=False),
            data.get("matrix", ""),
            data.get("letter", ""),
            data.get("recipe", ""),
            data.get("shopping", ""),
            json.dumps(data.get("tracer_steps", []), ensure_ascii=False),
            json.dumps(data.get("graph_state", {}), ensure_ascii=False),
        ),
    )
    new_id = cur.lastrowid
    # 滚动淘汰：每个用户只保留最新 _ANALYSIS_MAX 条
    conn.execute(
        """DELETE FROM analysis_history WHERE user_id=? AND id NOT IN
           (SELECT id FROM analysis_history WHERE user_id=? ORDER BY id DESC LIMIT ?)""",
        (user_id, user_id, _ANALYSIS_MAX),
    )
    conn.commit()
    conn.close()
    return new_id


def list_analyses(limit: int = 10, user_id: int = 0) -> list[dict]:
    conn = _get_conn()
    rows = conn.execute(
        "SELECT id, created_at, wish, user_id FROM analysis_history WHERE user_id=? ORDER BY id DESC LIMIT ?",
        (user_id, limit),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_analysis(analysis_id: int, user_id: int = 0) -> Optional[dict]:
    conn = _get_conn()
    row = conn.execute(
        "SELECT * FROM analysis_history WHERE id=? AND (user_id=? OR user_id=0)", (analysis_id, user_id)
    ).fetchone()
    conn.close()
    if not row:
        return None
    d = dict(row)
    for key in ("chat_history", "debate", "tracer_steps", "graph_state"):
        try:
            d[key] = json.loads(d[key])
        except Exception:
            pass
    return d


def get_latest_analysis(user_id: int = 0) -> Optional[dict]:
    conn = _get_conn()
    row = conn.execute(
        "SELECT * FROM analysis_history WHERE user_id=? ORDER BY id DESC LIMIT 1", (user_id,)
    ).fetchone()
    conn.close()
    if not row:
        return None
    d = dict(row)
    for key in ("chat_history", "debate", "tracer_steps", "graph_state"):
        try:
            d[key] = json.loads(d[key])
        except Exception:
            pass
    return d



# 饮食记录（meal_records）

def add_meal_record(user_name: str, meal_type: str = "lunch",
                    foods: str = "[]", total_nutrition: str = "{}",
                    source: str = "agent", status: str = "planned") -> dict:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = _get_conn()
    cur = conn.execute(
        """INSERT INTO meal_records
           (user_name, meal_type, foods, total_nutrition, source, status, recorded_at)
           VALUES (?,?,?,?,?,?,?)""",
        (user_name, meal_type, foods, total_nutrition, source, status, now)
    )
    new_id = cur.lastrowid
    conn.commit()
    row = conn.execute("SELECT * FROM meal_records WHERE id=?", (new_id,)).fetchone()
    conn.close()
    return dict(row) if row else {}


def confirm_meal_record(record_id: int) -> dict | None:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = _get_conn()
    conn.execute(
        "UPDATE meal_records SET status='confirmed', confirmed_at=? WHERE id=?",
        (now, record_id)
    )
    conn.commit()
    row = conn.execute("SELECT * FROM meal_records WHERE id=?", (record_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_recent_meals(days: int = 7) -> list[dict]:
    from datetime import timedelta
    cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    conn = _get_conn()
    rows = conn.execute(
        "SELECT * FROM meal_records WHERE recorded_at >= ? ORDER BY recorded_at DESC",
        (cutoff,)
    ).fetchall()
    conn.close()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["foods"] = json.loads(d.get("foods", "[]"))
        except Exception:
            d["foods"] = []
        try:
            d["total_nutrition"] = json.loads(d.get("total_nutrition", "{}"))
        except Exception:
            d["total_nutrition"] = {}
        out.append(d)
    return out


def list_meal_records(user_name: str = "", limit: int = 20) -> list[dict]:
    conn = _get_conn()
    if user_name:
        rows = conn.execute(
            "SELECT * FROM meal_records WHERE user_name=? ORDER BY recorded_at DESC LIMIT ?",
            (user_name, limit)
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM meal_records ORDER BY recorded_at DESC LIMIT ?",
            (limit,)
        ).fetchall()
    conn.close()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["foods"] = json.loads(d.get("foods", "[]"))
        except Exception:
            d["foods"] = []
        out.append(d)
    return out


# 认证相关

def _hash_password(password: str) -> str:
    salt = "fridge_ai_salt_2026"
    return hashlib.sha256(f"{salt}:{password}".encode()).hexdigest()


def register_user(name: str, password: str, age: int, gender: str,
                  height: float, weight: float, email: str = "",
                  personalized_needs: list[str] | None = None) -> dict:
    existing = get_user_by_name_exact(name)
    if existing:
        raise ValueError("用户名已存在")
    if email:
        conn = _get_conn()
        dup = conn.execute("SELECT id FROM users WHERE email=? AND email!=''", (email,)).fetchone()
        conn.close()
        if dup:
            raise ValueError("该邮箱已被注册")
    user = create_user(name, age, gender, height, weight, email, personalized_needs)
    update_user(user["id"], password_hash=_hash_password(password))
    return get_user_by_id(user["id"])


def verify_password(name: str, password: str) -> dict | None:
    user = get_user_by_name_exact(name)
    if not user:
        return None
    stored = user.get("password_hash", "")
    if not stored or stored != _hash_password(password):
        return None
    return user


def create_session(user_id: int, days: int = 30) -> str:
    token = secrets.token_hex(32)
    now = datetime.now()
    expires = now + timedelta(days=days)
    conn = _get_conn()
    conn.execute(
        "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?,?,?,?)",
        (token, user_id, now.strftime("%Y-%m-%d %H:%M:%S"), expires.strftime("%Y-%m-%d %H:%M:%S"))
    )
    conn.commit()
    conn.close()
    return token


def get_session_user(token: str) -> dict | None:
    if not token:
        return None
    conn = _get_conn()
    row = conn.execute("SELECT * FROM sessions WHERE token=?", (token,)).fetchone()
    if not row:
        conn.close()
        return None
    expires = datetime.strptime(row["expires_at"], "%Y-%m-%d %H:%M:%S")
    if datetime.now() > expires:
        conn.execute("DELETE FROM sessions WHERE token=?", (token,))
        conn.commit()
        conn.close()
        return None
    user = get_user_by_id(row["user_id"], conn)
    conn.close()
    return user


def delete_session(token: str) -> bool:
    conn = _get_conn()
    cur = conn.execute("DELETE FROM sessions WHERE token=?", (token,))
    conn.commit()
    conn.close()
    return cur.rowcount > 0


def delete_sessions_by_user(user_id: int) -> int:
    conn = _get_conn()
    cur = conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
    conn.commit()
    conn.close()
    return cur.rowcount


def cleanup_expired_sessions():
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = _get_conn()
    conn.execute("DELETE FROM sessions WHERE expires_at<?", (now,))
    conn.commit()
    conn.close()


# 邮箱验证码

def create_email_code(email: str, purpose: str = "reset") -> str:
    code = f"{secrets.randbelow(1000000):06d}"
    now = datetime.now()
    expires = now + timedelta(minutes=5)
    conn = _get_conn()
    # 使同邮箱旧验证码失效
    conn.execute("UPDATE email_codes SET used=1 WHERE email=? AND purpose=? AND used=0", (email, purpose))
    conn.execute(
        "INSERT INTO email_codes (email, code, purpose, created_at, expires_at) VALUES (?,?,?,?,?)",
        (email, code, purpose, now.strftime("%Y-%m-%d %H:%M:%S"), expires.strftime("%Y-%m-%d %H:%M:%S"))
    )
    conn.commit()
    conn.close()
    return code


def verify_email_code(email: str, code: str, purpose: str = "reset") -> bool:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = _get_conn()
    row = conn.execute(
        "SELECT id FROM email_codes WHERE email=? AND code=? AND purpose=? AND used=0 AND expires_at>?",
        (email, code, purpose, now)
    ).fetchone()
    if row:
        conn.execute("UPDATE email_codes SET used=1 WHERE id=?", (row["id"],))
        conn.commit()
        conn.close()
        return True
    conn.close()
    return False


def reset_password(user_id: int, new_password: str):
    update_user(user_id, password_hash=_hash_password(new_password))
    delete_sessions_by_user(user_id)


def verify_identity(name: str, email: str, age: int, height: float) -> dict | None:
    user = get_user_by_name_exact(name)
    if not user:
        return None
    if (user.get("email", "") == email and
        user.get("age") == age and
        abs(user.get("height", 0) - height) < 1):
        return user
    return None


# 启动时自动建表 + 留言板 seed
init_db()
try:
    seed_board_if_empty()
except Exception:
    pass
