import matplotlib.pyplot as plt
import numpy as np


class NutritionVisualization:
    
    def __init__(self):
        # 设置中文显示
        plt.rcParams['font.sans-serif'] = ['SimHei']  # 用来正常显示中文标签
        plt.rcParams['axes.unicode_minus'] = False  # 用来正常显示负号
    
    def generate_pie_chart(self, nutrition_data, save_path=None):
        labels = []
        sizes = []
        colors = ['#ff9999', '#66b3ff', '#99ff99']  # 粉色、蓝色、绿色
        
        for key, value in nutrition_data.items():
            labels.append(key.replace('(g)', ''))
            sizes.append(value)
        
        fig, ax = plt.subplots(figsize=(8, 6))
        ax.pie(sizes, labels=labels, colors=colors, autopct='%1.1f%%',
               shadow=True, startangle=90)
        ax.axis('equal')  # 保证饼图是正圆形
        ax.set_title('营养成分配比', fontsize=16)
        
        if save_path:
            plt.savefig(save_path, dpi=300, bbox_inches='tight')
        
        return fig
    
    def generate_bar_chart(self, nutrition_data, save_path=None):
        nutrients = []
        values = []
        
        for key, value in nutrition_data.items():
            nutrients.append(key.replace('(g)', ''))
            values.append(value)
        
        fig, ax = plt.subplots(figsize=(10, 6))
        bars = ax.bar(nutrients, values, color=['#ff9999', '#66b3ff', '#99ff99'])
        
        ax.set_xlabel('营养成分', fontsize=14)
        ax.set_ylabel('含量 (g)', fontsize=14)
        ax.set_title('营养成分含量', fontsize=16)
        ax.grid(True, axis='y', linestyle='--', alpha=0.7)
        
        # 在柱状图上显示数值
        for bar in bars:
            height = bar.get_height()
            ax.annotate(f'{height}',
                        xy=(bar.get_x() + bar.get_width() / 2, height),
                        xytext=(0, 3),  # 3 points vertical offset
                        textcoords="offset points",
                        ha='center', va='bottom')
        
        if save_path:
            plt.savefig(save_path, dpi=300, bbox_inches='tight')
        
        return fig
    
    def generate_line_chart(self, time_series_data, save_path=None):
        days = list(time_series_data.keys())
        nutrients = list(list(time_series_data.values())[0].keys())
        
        fig, ax = plt.subplots(figsize=(12, 6))
        colors = ['#ff9999', '#66b3ff', '#99ff99']  # 粉色、蓝色、绿色
        
        for i, nutrient in enumerate(nutrients):
            values = [time_series_data[day][nutrient] for day in days]
            ax.plot(days, values, marker='o', linestyle='-', color=colors[i], linewidth=2, markersize=6, label=nutrient)
        
        ax.set_xlabel('时间', fontsize=14)
        ax.set_ylabel('含量 (g)', fontsize=14)
        ax.set_title('营养成分时间变化趋势', fontsize=16)
        ax.grid(True, linestyle='--', alpha=0.7)
        ax.legend(fontsize=12)
        
        if save_path:
            plt.savefig(save_path, dpi=300, bbox_inches='tight')
        
        return fig

    def generate_macro_line_chart(self, nutrition_data, save_path=None):
        ordered_keys = ["碳水化合物(g)", "蛋白质(g)", "脂肪(g)"]
        labels = [k.replace("(g)", "") for k in ordered_keys if k in nutrition_data]
        values = [nutrition_data[k] for k in ordered_keys if k in nutrition_data]

        fig, ax = plt.subplots(figsize=(10, 5))
        ax.plot(labels, values, marker='o', linestyle='-', linewidth=2.2, color='#5B8FF9')
        ax.set_xlabel('营养成分', fontsize=12)
        ax.set_ylabel('含量 (g)', fontsize=12)
        ax.set_title('三大营养素折线图', fontsize=15)
        ax.grid(True, linestyle='--', alpha=0.6)

        for i, v in enumerate(values):
            ax.text(i, v, f"{v}", ha='center', va='bottom', fontsize=10)

        if save_path:
            plt.savefig(save_path, dpi=300, bbox_inches='tight')
        return fig

    def generate_macro_bar_chart(self, nutrition_data, save_path=None):
        ordered_keys = ["碳水化合物(g)", "蛋白质(g)", "脂肪(g)"]
        filtered = {k: nutrition_data[k] for k in ordered_keys if k in nutrition_data}
        return self.generate_bar_chart(filtered, save_path=save_path)
    
    def generate_comparison_chart(self, data1, data2, label1, label2, save_path=None):
        nutrients = list(data1.keys())
        values1 = list(data1.values())
        values2 = list(data2.values())
        
        x = np.arange(len(nutrients))  # 标签位置
        width = 0.35  # 柱状图的宽度
        
        fig, ax = plt.subplots(figsize=(12, 6))
        bars1 = ax.bar(x - width/2, values1, width, label=label1, color='#ff9999')
        bars2 = ax.bar(x + width/2, values2, width, label=label2, color='#66b3ff')
        
        # 添加标签、标题和图例
        ax.set_xlabel('营养成分', fontsize=14)
        ax.set_ylabel('含量 (g)', fontsize=14)
        ax.set_title('两种食物营养成分对比', fontsize=16)
        ax.set_xticks(x)
        ax.set_xticklabels([nutrient.replace('(g)', '') for nutrient in nutrients])
        ax.legend(fontsize=12)
        ax.grid(True, axis='y', linestyle='--', alpha=0.7)
        
        # 在柱状图上显示数值
        def autolabel(bars):
            for bar in bars:
                height = bar.get_height()
                ax.annotate(f'{height}',
                            xy=(bar.get_x() + bar.get_width() / 2, height),
                            xytext=(0, 3),  # 3 points vertical offset
                            textcoords="offset points",
                            ha='center', va='bottom')
        
        autolabel(bars1)
        autolabel(bars2)
        
        if save_path:
            plt.savefig(save_path, dpi=300, bbox_inches='tight')
        
        return fig
