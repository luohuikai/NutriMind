from python.modules.nutrition_reporter import NutritionReporter
from python.modules.nutrition_advicer import NutritionAdvicer
import datetime
import os

# 创建报告生成器和营养顾问实例
reporter = NutritionReporter()
advicer = NutritionAdvicer()

# 准备一周的模拟数据
def generate_weekly_test_data():
    today = datetime.date.today()
    weekly_data = {}
    
    # 模拟一周的数据
    daily_patterns = [
        {"碳水化合物(g)": 220, "蛋白质(g)": 55, "脂肪(g)": 50, "热量(kcal)": 1800, "膳食纤维(g)": 20},
        {"碳水化合物(g)": 240, "蛋白质(g)": 60, "脂肪(g)": 55, "热量(kcal)": 1900, "膳食纤维(g)": 22},
        {"碳水化合物(g)": 200, "蛋白质(g)": 58, "脂肪(g)": 48, "热量(kcal)": 1750, "膳食纤维(g)": 19},
        {"碳水化合物(g)": 230, "蛋白质(g)": 62, "脂肪(g)": 53, "热量(kcal)": 1850, "膳食纤维(g)": 21},
        {"碳水化合物(g)": 250, "蛋白质(g)": 65, "脂肪(g)": 58, "热量(kcal)": 1950, "膳食纤维(g)": 24},
        {"碳水化合物(g)": 210, "蛋白质(g)": 56, "脂肪(g)": 49, "热量(kcal)": 1780, "膳食纤维(g)": 18},
        {"碳水化合物(g)": 260, "蛋白质(g)": 59, "脂肪(g)": 60, "热量(kcal)": 2000, "膳食纤维(g)": 25}
    ]
    
    for i in range(7):
        date = today - datetime.timedelta(days=6-i)
        date_str = date.strftime("%Y-%m-%d")
        weekly_data[date_str] = daily_patterns[i]
    
    return weekly_data

# 生成个性化分析
def generate_personalized_analysis(report):
    personalized_analysis = []
    
    # 1. 总体评估
    overall_score = sum(report['compliance_rates'].values()) / len(report['compliance_rates'])
    if overall_score >= 90:
        personalized_analysis.append("✅ 总体营养摄入优秀！您的饮食结构非常均衡，各项营养指标都保持在良好水平。")
    elif overall_score >= 80:
        personalized_analysis.append("✅ 总体营养摄入良好！您的饮食结构较为均衡，只需进行小幅度调整。")
    elif overall_score >= 70:
        personalized_analysis.append("⚠️ 总体营养摄入一般！您的饮食结构需要一定调整，部分营养指标未达标。")
    else:
        personalized_analysis.append("❌ 总体营养摄入较差！您的饮食结构不合理，多项营养指标严重未达标。")
    
    # 2. 个性化建议
    # 检查碳水化合物
    carbs_rate = report['compliance_rates']['碳水化合物(g)']
    if carbs_rate < 70:
        personalized_analysis.append("🍚 碳水化合物摄入不足：建议增加全谷物、薯类等复杂碳水化合物的摄入，为身体提供持续能量。")
    elif carbs_rate > 120:
        personalized_analysis.append("🍚 碳水化合物摄入过多：建议控制精制谷物的摄入，增加膳食纤维丰富的碳水化合物。")
    
    # 检查蛋白质
    protein_rate = report['compliance_rates']['蛋白质(g)']
    if protein_rate < 70:
        personalized_analysis.append("💪 蛋白质摄入不足：建议增加瘦肉、鱼类、豆类等优质蛋白质的摄入，有助于肌肉生长和修复。")
    elif protein_rate > 120:
        personalized_analysis.append("💪 蛋白质摄入过多：建议适当控制高蛋白食物的摄入，避免增加肾脏负担。")
    
    # 检查脂肪
    fat_rate = report['compliance_rates']['脂肪(g)']
    if fat_rate < 70:
        personalized_analysis.append("🥑 脂肪摄入不足：建议增加健康脂肪的摄入，如橄榄油、坚果、牛油果等，对心血管健康有益。")
    elif fat_rate > 120:
        personalized_analysis.append("🥑 脂肪摄入过多：建议减少饱和脂肪和反式脂肪的摄入，选择健康脂肪来源。")
    
    # 检查膳食纤维
    fiber_rate = report['compliance_rates']['膳食纤维(g)']
    if fiber_rate < 70:
        personalized_analysis.append("🥬 膳食纤维摄入不足：建议增加蔬菜、水果、全谷物的摄入，促进肠道健康。")
    
    # 检查热量
    calorie_rate = report['compliance_rates']['热量(kcal)']
    if calorie_rate < 80:
        personalized_analysis.append("🔥 热量摄入不足：建议适当增加食物摄入量，确保满足身体基础代谢和活动需求。")
    elif calorie_rate > 130:
        personalized_analysis.append("🔥 热量摄入过多：建议控制总热量摄入，结合适量运动，维持健康体重。")
    
    # 3. 趋势分析
    trend_analysis = []
    for nutrient, trend_info in report['trend'].items():
        if trend_info['slope'] > 0.5:
            trend_analysis.append(f"📈 {nutrient.replace('(g)', '').replace('(kcal)', '')}呈现明显上升趋势")
        elif trend_info['slope'] < -0.5:
            trend_analysis.append(f"📉 {nutrient.replace('(g)', '').replace('(kcal)', '')}呈现明显下降趋势")
    
    if trend_analysis:
        personalized_analysis.append("\n📊 趋势分析：")
        for trend in trend_analysis:
            personalized_analysis.append(f"   {trend}")
    
    # 4. 个性化饮食建议
    personalized_analysis.append("\n🥗 个性化饮食建议：")
    
    # 检测缺乏的营养
    deficient_nutrients = advicer.detect_deficient_nutrients(report['average_nutrition'])
    if deficient_nutrients:
        for nutrient in deficient_nutrients:
            foods = advicer.recommend_foods_for_nutrient(nutrient)
            personalized_analysis.append(f"   - 为补充{nutrient.replace('(g)', '').replace('(kcal)', '')}，建议多食用：{', '.join(foods)}")
    else:
        personalized_analysis.append("   - 所有营养成分摄入基本达标，继续保持良好的饮食习惯！")
    
    # 5. 生活方式建议
    personalized_analysis.append("\n🏃 生活方式建议：")
    personalized_analysis.append("   - 保持饮食多样性，每天摄入至少12种食物，每周至少25种")
    personalized_analysis.append("   - 坚持规律运动，每周至少150分钟中等强度有氧运动")
    personalized_analysis.append("   - 保证充足睡眠，每天7-8小时")
    personalized_analysis.append("   - 减少精制糖和加工食品的摄入")
    personalized_analysis.append("   - 保持充足的水分摄入，每天至少1500-2000ml")
    
    return personalized_analysis

# 主函数
def main():
    # 生成一周数据
    weekly_data = generate_weekly_test_data()
    
    # 生成周报告
    weekly_report = reporter.generate_weekly_report(weekly_data)
    
    # 生成文本报告
    text_report = reporter.generate_text_report(weekly_report)
    
    # 生成个性化分析
    personalized_analysis = generate_personalized_analysis(weekly_report)
    
    # 合并报告
    final_report = text_report + "\n\n【第六步：个性化分析】\n"
    for line in personalized_analysis:
        final_report += f"{line}\n"
    
    # 保存报告
    report_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "reports")
    os.makedirs(report_dir, exist_ok=True)
    report_path = os.path.join(report_dir, "个性化一周饮食分析报告.txt")
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(final_report)

    print("个性化一周饮食分析报告已生成!")
    print(f"报告路径：{report_path}")

if __name__ == "__main__":
    main()
