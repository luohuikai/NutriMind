from datetime import datetime, timedelta
import json
import statistics


class NutritionReporter:
    
    def __init__(self):
        # 营养摄入推荐值（根据中国居民膳食指南2022）
        self.recommended_values = {
            "碳水化合物(g)": 300,  # 占总能量50-65%
            "蛋白质(g)": 60,      # 占总能量10-15%
            "脂肪(g)": 60,        # 占总能量20-30%
            "热量(kcal)": 2000,    # 基础代谢
            "膳食纤维(g)": 25     # 每日推荐摄入量
        }
    
    def generate_weekly_report(self, weekly_data):
        return self._generate_report(weekly_data, "周")
    
    def generate_monthly_report(self, monthly_data):
        return self._generate_report(monthly_data, "月")
    
    def generate_quarterly_report(self, quarterly_data):
        return self._generate_report(quarterly_data, "季度")
    
    def generate_annual_report(self, annual_data):
        return self._generate_report(annual_data, "年度")

    def generate_periodic_reports(self, daily_data):
        if not daily_data:
            raise ValueError("daily_data 不能为空")

        sorted_dates = sorted(daily_data.keys())
        week_slice = self._safe_slice(sorted_dates, 7)
        month_slice = self._safe_slice(sorted_dates, 30)
        quarter_slice = self._safe_slice(sorted_dates, 90)
        year_slice = self._safe_slice(sorted_dates, 365)

        return {
            "weekly": self.generate_weekly_report({d: daily_data[d] for d in week_slice}),
            "monthly": self.generate_monthly_report({d: daily_data[d] for d in month_slice}),
            "quarterly": self.generate_quarterly_report({d: daily_data[d] for d in quarter_slice}),
            "annual": self.generate_annual_report({d: daily_data[d] for d in year_slice}),
        }
    
    def _safe_slice(self, keys, max_count):
        if len(keys) <= max_count:
            return keys
        return keys[-max_count:]
    
    def _calculate_total_nutrition(self, data):
        total = {}
        
        for day_data in data.values():
            for nutrient, value in day_data.items():
                if nutrient not in total:
                    total[nutrient] = 0
                total[nutrient] += value
        
        return total
    
    def _calculate_average_nutrition(self, total, days):
        avg = {}
        
        for nutrient, value in total.items():
            avg[nutrient] = round(value / days, 1)
        
        return avg
    
    def _calculate_compliance_rates(self, avg_nutrition):
        rates = {}
        
        for nutrient, avg_value in avg_nutrition.items():
            if nutrient in self.recommended_values:
                recommended = self.recommended_values[nutrient]
                # 计算达标率，超过100%按100%计算
                rate = min(round((avg_value / recommended) * 100, 1), 100.0)
                rates[nutrient] = rate
        
        return rates
    
    def _generate_recommendations(self, compliance_rates):
        recommendations = []
        
        for nutrient, rate in compliance_rates.items():
            nutrient_name = nutrient.replace('(g)', '').replace('(kcal)', '')
            
            if rate < 70:
                recommendations.append(f"{nutrient_name}摄入量不足，建议增加富含该营养的食物摄入")
            elif rate > 120:
                recommendations.append(f"{nutrient_name}摄入量过高，建议适当控制")
            else:
                recommendations.append(f"{nutrient_name}摄入量适中，继续保持")
        
        return recommendations
    
    def save_report_to_json(self, report, file_path):
        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
    
    def load_report_from_json(self, file_path):
        with open(file_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    
    def analyze_nutrition_distribution(self, data):
        distribution = {}
        
        # 提取所有营养成分
        nutrients = set()
        for day_data in data.values():
            nutrients.update(day_data.keys())
        
        for nutrient in nutrients:
            values = [day_data.get(nutrient, 0) for day_data in data.values() if nutrient in day_data]
            if values:
                distribution[nutrient] = {
                    "mean": round(statistics.mean(values), 2),
                    "median": round(statistics.median(values), 2),
                    "std_dev": round(statistics.stdev(values), 2) if len(values) > 1 else 0,
                    "min": round(min(values), 2),
                    "max": round(max(values), 2),
                    "count": len(values)
                }
        
        return distribution
    
    def analyze_nutrition_trend(self, data):
        trend = {}
        
        # 提取所有营养成分
        nutrients = set()
        for day_data in data.values():
            nutrients.update(day_data.keys())
        
        # 排序日期
        sorted_dates = sorted(data.keys())
        
        for nutrient in nutrients:
            # 提取该营养成分的时间序列数据
            values = []
            for date in sorted_dates:
                if nutrient in data[date]:
                    values.append(data[date][nutrient])
            
            if len(values) > 1:
                # 计算简单线性回归斜率
                n = len(values)
                x = list(range(n))
                sum_x = sum(x)
                sum_y = sum(values)
                sum_xy = sum(x[i] * values[i] for i in range(n))
                sum_x2 = sum(x[i] ** 2 for i in range(n))
                
                slope = (n * sum_xy - sum_x * sum_y) / (n * sum_x2 - sum_x ** 2) if n * sum_x2 != sum_x ** 2 else 0
                
                trend[nutrient] = {
                    "slope": round(slope, 3),
                    "trend_direction": "上升" if slope > 0 else "下降" if slope < 0 else "平稳"
                }
        
        return trend
    
    def calculate_nutrient_correlation(self, data):
        correlation = {}
        
        # 提取所有营养成分
        nutrients = list(set().union(*(day_data.keys() for day_data in data.values())))
        
        for i, nutrient1 in enumerate(nutrients):
            correlation[nutrient1] = {}
            for j, nutrient2 in enumerate(nutrients[i:], i):
                # 提取两个营养成分的共同数据
                values1 = []
                values2 = []
                
                for day_data in data.values():
                    if nutrient1 in day_data and nutrient2 in day_data:
                        values1.append(day_data[nutrient1])
                        values2.append(day_data[nutrient2])
                
                if len(values1) > 1:
                    # 计算皮尔逊相关系数
                    try:
                        corr = statistics.correlation(values1, values2)
                        correlation[nutrient1][nutrient2] = round(corr, 3)
                        if i != j:
                            correlation[nutrient2][nutrient1] = round(corr, 3)
                    except Exception:
                        correlation[nutrient1][nutrient2] = 0
                        if i != j:
                            correlation[nutrient2][nutrient1] = 0
                else:
                    correlation[nutrient1][nutrient2] = 0
                    if i != j:
                        correlation[nutrient2][nutrient1] = 0
        
        return correlation
    
    def _generate_report(self, data, report_type):
        # 计算总摄入量
        total_nutrition = self._calculate_total_nutrition(data)
        
        # 计算平均摄入量
        avg_nutrition = self._calculate_average_nutrition(total_nutrition, len(data))
        
        # 计算达标率
        compliance_rates = self._calculate_compliance_rates(avg_nutrition)
        
        # 分析营养分布
        distribution = self.analyze_nutrition_distribution(data)
        
        # 分析营养趋势
        trend = self.analyze_nutrition_trend(data)
        
        # 生成报告
        report = {
            "report_type": report_type,
            "period": f"{list(data.keys())[0]} 至 {list(data.keys())[-1]}",
            "data_points": len(data),
            "total_nutrition": total_nutrition,
            "average_nutrition": avg_nutrition,
            "distribution": distribution,
            "trend": trend,
            "compliance_rates": compliance_rates,
            "recommendations": self._generate_recommendations(compliance_rates)
        }
        
        return report
    
    def generate_text_report(self, report):
        text = f"===== {report['report_type']}营养报告 =====\n"
        text += f"报告周期：{report['period']}\n"
        text += f"数据点数量：{report['data_points']}\n\n"
        
        # 第一步：总摄入量
        text += "【第一步：总摄入量】\n"
        for nutrient, value in report['total_nutrition'].items():
            text += f"{nutrient}：{value}\n"
        
        # 第二步：平均每日摄入量
        text += "\n【第二步：平均每日摄入量】\n"
        for nutrient, value in report['average_nutrition'].items():
            text += f"{nutrient}：{value}\n"
        
        # 第三步：达标率
        text += "\n【第三步：达标率】\n"
        for nutrient, rate in report['compliance_rates'].items():
            text += f"{nutrient}：{rate}%\n"
        
        # 第四步：建议
        text += "\n【第四步：建议】\n"
        for i, recommendation in enumerate(report['recommendations'], 1):
            text += f"{i}. {recommendation}\n"
        
        # 第五步：分析报告
        text += "\n【第五步：分析报告】\n"
        
        # 营养分布分析
        text += "\n1. 营养分布分析\n"
        for nutrient, stats in report['distribution'].items():
            text += f"   {nutrient}：\n"
            text += f"     平均值：{stats['mean']}\n"
            text += f"     中位数：{stats['median']}\n"
            text += f"     标准差：{stats['std_dev']}\n"
            text += f"     最小值：{stats['min']}\n"
            text += f"     最大值：{stats['max']}\n"
        
        # 营养趋势分析
        text += "\n2. 营养趋势分析\n"
        for nutrient, trend_info in report['trend'].items():
            text += f"   {nutrient}：{trend_info['trend_direction']}（斜率：{trend_info['slope']}）\n"
        
        text += "\n" + "=" * 30
        
        return text
