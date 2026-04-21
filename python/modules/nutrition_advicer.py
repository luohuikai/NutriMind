from python.modules.food_module import FoodAnalyzer
from python.modules.nutrition_visualization import NutritionVisualization
from python.modules.nutrition_reporter import NutritionReporter
import os


class NutritionAdvicer:
    
    def __init__(self):
        self.food_analyzer = FoodAnalyzer()
        self.visualizer = NutritionVisualization()
        self.reporter = NutritionReporter()
        
        # 富含各种营养的食物推荐列表
        self.nutrient_foods = {
            "蛋白质(g)": ["鸡蛋", "牛奶", "鸡胸肉", "鱼类", "豆类", "坚果"],
            "碳水化合物(g)": ["米饭", "面条", "面包", "土豆", "玉米", "燕麦"],
            "脂肪(g)": ["橄榄油", "坚果", "牛油果", "三文鱼", "奶酪", "蛋黄"],
            "膳食纤维(g)": ["蔬菜", "水果", "全谷物", "豆类", "坚果", "种子"],
            "维生素": ["橙子", "柠檬", "草莓", "猕猴桃", "菠菜", "胡萝卜"],
            "矿物质": ["牛奶", "酸奶", "豆制品", "绿叶蔬菜", "坚果", "海鲜"]
        }
    
    def detect_deficient_nutrients(self, nutrition_data):
        deficient = []
        
        for nutrient, value in nutrition_data.items():
            if nutrient in self.reporter.recommended_values:
                recommended = self.reporter.recommended_values[nutrient]
                # 如果摄入量低于推荐值的70%，则认为缺乏
                if value < recommended * 0.7:
                    deficient.append(nutrient)
        
        return deficient
    
    def recommend_foods_for_nutrient(self, nutrient):
        # 如果是具体的维生素或矿物质，提取主要类型
        if nutrient == "维生素":
            return self.nutrient_foods.get("维生素", [])
        elif nutrient == "矿物质":
            return self.nutrient_foods.get("矿物质", [])
        else:
            return self.nutrient_foods.get(nutrient, [])
    
    def generate_nutrition_advice(self, nutrition_data):
        # 检测缺乏的营养
        deficient_nutrients = self.detect_deficient_nutrients(nutrition_data)
        
        # 生成推荐食物
        recommendations = {}
        for nutrient in deficient_nutrients:
            recommendations[nutrient] = self.recommend_foods_for_nutrient(nutrient)
        
        return {
            "deficient_nutrients": deficient_nutrients,
            "food_recommendations": recommendations
        }
    
    def generate_complete_report(self, food_name, nutrition_data,
                               save_dir="./reports", include_charts=True):
        # 确保保存目录存在
        os.makedirs(save_dir, exist_ok=True)
        
        # 生成基础营养建议
        advice = self.generate_nutrition_advice(nutrition_data)
        
        # 生成文本报告（Markdown，可直接插入图表）
        report_text = self._generate_text_report(food_name, nutrition_data, advice)
        report_path = os.path.join(save_dir, f"{food_name}_营养报告.md")
        
        # 生成并保存图表
        if include_charts:
            # 提取主要营养成分（碳水、蛋白质、脂肪）
            main_nutrients = {}
            for key in ["碳水化合物(g)", "蛋白质(g)", "脂肪(g)"]:
                if key in nutrition_data:
                    main_nutrients[key] = nutrition_data[key]
            
            # 生成折线图
            line_path = os.path.join(save_dir, f"{food_name}_三大营养素折线图.png")
            self.visualizer.generate_macro_line_chart(main_nutrients, save_path=line_path)

            # 生成柱状图
            bar_path = os.path.join(save_dir, f"{food_name}_三大营养素柱状图.png")
            self.visualizer.generate_macro_bar_chart(main_nutrients, save_path=bar_path)

            # 在报告中插入图表
            report_text += "\n\n## 营养成分图表\n"
            report_text += f"### 折线图\n![折线图]({line_path})\n\n"
            report_text += f"### 柱状图\n![柱状图]({bar_path})\n"

        # 最后统一写入报告
        with open(report_path, 'w', encoding='utf-8') as f:
            f.write(report_text)
        
        return report_path
    
    def _generate_text_report(self, food_name, nutrition_data, advice):
        report = f"# {food_name} 营养分析报告\n\n"
        
        # 基本信息
        report += "## 基本信息\n"
        report += f"食物名称：{food_name}\n"
        report += f"分析日期：{self._get_current_date()}\n\n"
        
        # 营养成分详情
        report += "## 营养成分详情\n"
        for key, value in nutrition_data.items():
            report += f"{key}：{value}\n"
        
        # 营养成分配比
        report += "\n## 营养成分配比\n"
        carbs = nutrition_data.get("碳水化合物(g)", 0)
        protein = nutrition_data.get("蛋白质(g)", 0)
        fat = nutrition_data.get("脂肪(g)", 0)
        total = carbs + protein + fat
        
        if total > 0:
            report += f"碳水化合物：{round(carbs/total*100, 1)}%\n"
            report += f"蛋白质：{round(protein/total*100, 1)}%\n"
            report += f"脂肪：{round(fat/total*100, 1)}%\n"
        
        # 营养缺乏提醒
        report += "\n## 营养缺乏提醒\n"
        if advice["deficient_nutrients"]:
            report += "检测到以下营养成分摄入不足：\n"
            for nutrient in advice["deficient_nutrients"]:
                report += f"- {nutrient}\n"
        else:
            report += "所有营养成分摄入基本达标，继续保持良好的饮食习惯！\n"
        
        # 食物推荐
        report += "\n## 食物推荐\n"
        if advice["food_recommendations"]:
            for nutrient, foods in advice["food_recommendations"].items():
                report += f"为补充{nutrient}，建议多食用：{', '.join(foods)}\n"
        
        # 健康建议
        report += "\n## 健康建议\n"
        report += "1. 保持饮食多样性，摄入各类食物以确保营养均衡\n"
        report += "2. 控制总热量摄入，避免过度饮食\n"
        report += "3. 减少加工食品和高糖食物的摄入\n"
        report += "4. 增加蔬菜和水果的摄入量\n"
        report += "5. 保持适量的水分摄入\n"
        report += "6. 结合适量运动，维持健康体重\n"
        
        report += "\n---"
        
        return report

    def generate_period_summary_reports(self, daily_data, save_dir="./reports"):
        os.makedirs(save_dir, exist_ok=True)
        periodic_reports = self.reporter.generate_periodic_reports(daily_data)
        path_map = {}

        period_name_map = {
            "weekly": "周",
            "monthly": "月",
            "quarterly": "季度",
            "annual": "年度",
        }

        for key, report in periodic_reports.items():
            report_text = self.reporter.generate_text_report(report)
            path = os.path.join(save_dir, f"{period_name_map[key]}营养汇总报告.txt")
            with open(path, "w", encoding="utf-8") as f:
                f.write(report_text)
            path_map[key] = path

        return path_map
    
    def _get_current_date(self):
        from datetime import datetime
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    def analyze_food_and_generate_report(self, food_name, save_dir="./reports", include_charts=True):
        # 分析食物营养成分
        nutrition_data = self.food_analyzer.analyze_nutrition(food_name)
        
        # 如果分析失败，返回错误信息
        if "error" in nutrition_data:
            raise Exception(nutrition_data["error"])
        
        # 转换营养数据为数值类型
        numeric_nutrition = {}
        for key, value in nutrition_data.items():
            try:
                # 处理维生素和矿物质（非数值类型）
                if key in ["维生素", "矿物质"]:
                    numeric_nutrition[key] = value
                else:
                    numeric_nutrition[key] = float(value)
            except ValueError:
                numeric_nutrition[key] = 0.0
        
        # 生成完整报告
        return self.generate_complete_report(food_name, numeric_nutrition, save_dir, include_charts)
