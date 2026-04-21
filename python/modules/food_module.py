from openai import OpenAI
from python.modules.config import LLM_CONFIG, NUTRITION_KEYS


class FoodAnalyzer:
    def __init__(self):
        self.client = OpenAI(
            api_key=LLM_CONFIG["api_key"],
            base_url=LLM_CONFIG["base_url"]
        )

    def recognize_food(self, food_input: str) -> str:
        prompt = f"""
        请根据以下描述，精准识别食物名称（仅返回食物名称，不要多余内容）：
        描述：{food_input}
        """
        try:
            response = self.client.chat.completions.create(
                model=LLM_CONFIG["model"],
                messages=[{"role": "user", "content": prompt}],
                temperature=LLM_CONFIG["temperature"],
                timeout=LLM_CONFIG["timeout"]
            )
            return response.choices[0].message.content.strip()
        except Exception as e:
            return f"识别失败：{str(e)}"

    # 分析食物营养成分（优先查本地数据库，回退LLM估算）
    def analyze_nutrition(self, food_name):
        # 优先查本地营养数据库（中国食物成分表第6版）
        try:
            from python.modules.nutrition_db import find_food
            local = find_food(food_name)
            if local and local.get("per_100g"):
                result = dict(local["per_100g"])
                # 补充前端兼容字段
                vitamins = []
                minerals = []
                for k, v in result.items():
                    if "维生素" in k:
                        vitamins.append(f"{k.split('(')[0]}:{v}{k.split('(')[1].rstrip(')')}" if '(' in k else f"{k}:{v}")
                    if any(m in k for m in ("钠", "钙", "铁", "锌", "镁", "钾")):
                        minerals.append(f"{k.split('(')[0]}:{v}{k.split('(')[1].rstrip(')')}" if '(' in k else f"{k}:{v}")
                result.setdefault("维生素", ", ".join(vitamins[:3]) if vitamins else "详见各维生素字段")
                result.setdefault("矿物质", ", ".join(minerals[:3]) if minerals else "详见各矿物质字段")
                result["_source"] = "CFCT-6th"
                result["_source_label"] = "中国食物成分表第6版"
                return result
        except Exception:
            pass

        # 本地未匹配，回退LLM估算
        prompt = f"""
        请分析以下食物【每100克可食用部分】的营养成分，严格按要求输出：
        食物名称：{food_name}
        分析维度：{', '.join(NUTRITION_KEYS)}
        输出规则：
        1. 必须返回标准JSON格式，不要任何说明、代码块或额外文字
        2. 每个维度必须给出具体数值，禁止填"未知"或留空。若食物本身几乎不含某营养素，给出 "0" 或一个非常小的常识值即可
        3. 数值保留1位小数，单位严格匹配键名括号里的单位（mg / μg / g / kcal）
        4. 矿物质（钠/钙/铁/锌/镁/钾）和维生素（A/C/E）必须作为**独立键**给出对应数字，而不是写在 "维生素" / "矿物质" 字段里
        5. "维生素" / "矿物质" 这两个汇总字段为兼容旧前端，可以写主要种类及含量的简短描述
        6. 无论食物名称包含几种食物，只返回一个扁平的JSON对象（不允许嵌套），数值为各食物的平均值
        7. 键名必须使用半角括号，如"热量(kcal)"，不要用全角括号
        示例输出：{{
          "热量(kcal)":"52.0","蛋白质(g)":"0.3","碳水化合物(g)":"14.0","脂肪(g)":"0.2","膳食纤维(g)":"2.4",
          "钠(mg)":"1.0","钙(mg)":"6.0","铁(mg)":"0.1","锌(mg)":"0.04","镁(mg)":"5.0","钾(mg)":"119.0",
          "维生素A(μg)":"3.0","维生素C(mg)":"4.6","维生素E(mg)":"0.2",
          "维生素":"维生素C:4.6mg","矿物质":"钾:119mg, 钙:6mg"
        }}
        """
        try:
            response = self.client.chat.completions.create(
                model=LLM_CONFIG["model"],
                messages=[{"role": "user", "content": prompt}],
                temperature=0.05,
                timeout=LLM_CONFIG["timeout"]
            )
            content = response.choices[0].message.content.strip()
            if content.startswith("```json") and content.endswith("```"):
                content = content[7:-3].strip()
            elif content.startswith("```") and content.endswith("```"):
                content = content[3:-3].strip()
            import json
            result = json.loads(content)
            result["_source"] = "ai_estimated"
            result["_source_label"] = "AI估算"
            return result
        except Exception as e:
            return {"error": f"分析失败：{str(e)}"}

    def personalized_suggestion(self, user_info, food_name: str) -> str:
        prompt = f"""
        请结合以下用户信息，为其食用{food_name}给出个性化饮食建议（简洁明了，100字以内）：
        用户信息：
        年龄：{user_info.age}，性别：{user_info.gender}，身高：{user_info.height}cm，体重：{user_info.weight}kg
        个性化需求：{user_info.personalized_needs or '无'}
        """
        try:
            response = self.client.chat.completions.create(
                model=LLM_CONFIG["model"],
                messages=[{"role": "user", "content": prompt}],
                temperature=0.5,
                timeout=LLM_CONFIG["timeout"]
            )
            return response.choices[0].message.content.strip()
        except Exception as e:
            return f"建议生成失败：{str(e)}"
    
    def recognize_food_image(self, image_path: str) -> str:
        try:
            # 读取图片文件
            with open(image_path, "rb") as f:
                image_data = f.read()
            
            # 将图片数据转换为base64编码
            import base64
            base64_image = base64.b64encode(image_data).decode('utf-8')
            
            # 调用豆包的视觉API识别食物
            response = self.client.chat.completions.create(
                model=LLM_CONFIG["model"],
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": "请识别图片中的食物，仅返回食物名称，不要多余内容"},
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/jpeg;base64,{base64_image}"
                                }
                            }
                        ]
                    }
                ],
                temperature=LLM_CONFIG["temperature"],
                timeout=LLM_CONFIG["timeout"]
            )
            return response.choices[0].message.content.strip()
        except Exception as e:
            return f"识别失败：{str(e)}"