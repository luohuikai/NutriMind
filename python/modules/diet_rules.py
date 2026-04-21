# 疾病-饮食禁忌知识库（基于中国权威临床指南）

DISEASE_DIET_RULES = {
    "高血压": {
        "restrict": ["高钠食物(腌制品、咸菜、酱油重调味)", "高脂肪食物", "酒精"],
        "recommend": ["高钾食物(香蕉、菠菜、土豆)", "深海鱼", "全谷物", "低钠盐"],
        "limits": {"钠(mg)": 2000, "脂肪(g)": 60},
        "reference": "中国高血压防治指南2024"
    },
    "糖尿病": {
        "restrict": ["高GI食物(白米饭、白面包)", "含糖饮料", "蜜饯", "精制碳水"],
        "recommend": ["全谷物(燕麦、糙米)", "低GI蔬菜(西蓝花、黄瓜)", "优质蛋白"],
        "limits": {"碳水化合物(g)": 250, "热量(kcal)": 1800},
        "reference": "中国2型糖尿病防治指南2020"
    },
    "高血脂": {
        "restrict": ["动物内脏", "油炸食品", "反式脂肪酸", "蛋黄(每周<3个)"],
        "recommend": ["深海鱼(DHA/EPA)", "燕麦(β-葡聚糖)", "坚果(适量)", "大豆制品"],
        "limits": {"脂肪(g)": 50, "热量(kcal)": 1800},
        "reference": "中国成人血脂异常防治指南2023"
    },
    "痛风": {
        "restrict": ["动物内脏", "浓肉汤", "部分海鲜(沙丁鱼、凤尾鱼)", "啤酒"],
        "recommend": ["低脂奶", "鸡蛋", "新鲜蔬菜(非菠菜)", "樱桃"],
        "limits": {},
        "reference": "中国高尿酸血症与痛风诊疗指南2019"
    },
    "骨质疏松": {
        "restrict": ["高磷食物(碳酸饮料)", "过量咖啡因", "高盐饮食"],
        "recommend": ["高钙食物(牛奶、豆腐、芝麻)", "维生素D(蛋黄、三文鱼)", "深绿叶菜"],
        "limits": {"钙(mg)": 1000},
        "reference": "原发性骨质疏松症诊疗指南2022"
    },
    "冠心病": {
        "restrict": ["高胆固醇食物", "高饱和脂肪", "油炸食品", "高盐"],
        "recommend": ["omega-3脂肪酸(深海鱼)", "全谷物", "蔬菜水果", "橄榄油"],
        "limits": {"钠(mg)": 2000, "脂肪(g)": 50},
        "reference": "冠心病二级预防指南"
    },
    "成长发育": {
        "restrict": [],
        "recommend": ["高钙(牛奶、虾皮)", "高锌(牡蛎、牛肉)", "优质蛋白",
                      "铁(红肉、菠菜)", "维生素A(胡萝卜、动物肝脏)"],
        "limits": {"钙(mg)": 1200, "蛋白质(g)": 75},
        "reference": "中国居民膳食指南2022·学龄儿童篇"
    },
    "2型糖尿病": {
        "restrict": ["高GI食物(白米饭、白面包)", "含糖饮料", "蜜饯", "精制碳水"],
        "recommend": ["全谷物(燕麦、糙米)", "低GI蔬菜(西蓝花、黄瓜)", "优质蛋白"],
        "limits": {"碳水化合物(g)": 250, "热量(kcal)": 1800},
        "reference": "中国2型糖尿病防治指南2020"
    },
    "控糖": {
        "restrict": ["高GI食物", "含糖饮料", "精制碳水"],
        "recommend": ["全谷物", "低GI蔬菜", "优质蛋白", "膳食纤维"],
        "limits": {"碳水化合物(g)": 250},
        "reference": "中国居民膳食指南2022"
    },
    "控盐": {
        "restrict": ["腌制品", "咸菜", "酱油重调味", "加工肉制品"],
        "recommend": ["新鲜食材", "低钠盐", "香辛料代替盐调味"],
        "limits": {"钠(mg)": 2000},
        "reference": "中国居民膳食指南2022"
    },
    "补钙": {
        "restrict": ["高磷食物(碳酸饮料)", "过量咖啡因"],
        "recommend": ["牛奶", "豆腐", "芝麻", "虾皮", "深绿叶菜"],
        "limits": {"钙(mg)": 1000},
        "reference": "中国居民膳食指南2022"
    },
    "补锌": {
        "restrict": [],
        "recommend": ["牡蛎", "牛肉", "猪瘦肉", "坚果", "全谷物"],
        "limits": {"锌(mg)": 12},
        "reference": "中国居民膳食指南2022"
    },
}


def match_user_conditions(personalized_needs: list) -> list[tuple[str, dict]]:
    matched = []
    needs_str = " ".join(str(n) for n in personalized_needs)
    seen = set()
    for disease, rules in DISEASE_DIET_RULES.items():
        if disease in needs_str:
            ref = rules["reference"]
            if ref not in seen:
                seen.add(ref)
                matched.append((disease, rules))
    return matched


def check_food_against_rules(food_name: str, matched_rules: list) -> dict:
    warnings = []
    recommendations = []
    for disease, rules in matched_rules:
        for r in rules["restrict"]:
            if food_name in r or any(food_name in part for part in r.split("(")):
                warnings.append(f"{disease}：{r}（{rules['reference']}）")
        for r in rules["recommend"]:
            if food_name in r:
                recommendations.append(f"{disease}推荐：{r}")
    return {"warnings": warnings, "recommendations": recommendations}
