import os
from dotenv import load_dotenv

# 加载环境变量（避免硬编码API密钥）
load_dotenv()

# 大模型配置（视觉模型：用于食物识别与营养分析）
# 优先使用豆包视觉模型，若无 ARK_API_KEY 则回退到硅基流动通道
_vision_key = os.getenv("ARK_API_KEY") or os.getenv("OPENAI_API_KEY") or os.getenv("AGENT_API_KEY", "")
_vision_base = os.getenv("OPENAI_BASE_URL") or (
    "https://ark.cn-beijing.volces.com/api/v3" if os.getenv("ARK_API_KEY") else
    os.getenv("AGENT_BASE_URL", "https://aihubmix.com/v1")
)
_vision_model = os.getenv("VISION_MODEL", "ep-20260320230755-5wlzb" if os.getenv("ARK_API_KEY") else "Qwen/Qwen2.5-VL-72B-Instruct")
# aihubmix 上也支持 Qwen/Qwen2.5-VL-72B-Instruct，无需修改模型名

LLM_CONFIG = {
    "api_key": _vision_key,
    "base_url": _vision_base,
    "model": _vision_model,
    "temperature": 0.1,
    "timeout": 30
}

# 营养分析关键词（可扩展）
# 拆开所有单项，每个都是独立的可解析数字字段，前端的 macro 卡片 / 雷达图就能精确取值
NUTRITION_KEYS = [
    # 宏量营养素
    "热量(kcal)",
    "蛋白质(g)",
    "碳水化合物(g)",
    "脂肪(g)",
    "膳食纤维(g)",
    # 主要矿物质（mg / μg）
    "钠(mg)",
    "钙(mg)",
    "铁(mg)",
    "锌(mg)",
    "镁(mg)",
    "钾(mg)",
    # 主要维生素
    "维生素A(μg)",
    "维生素C(mg)",
    "维生素E(mg)",
    # 兼容旧版前端：保留两个汇总字段
    "维生素",
    "矿物质",
]