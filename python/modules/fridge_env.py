# 冰箱环境模拟引擎（物理规则 + 压缩机周期 + 随机噪声）

import math
import time
import random
from datetime import datetime

# 分区基准参数
ZONE_DEFAULTS = {
    "fridge":  {"temp": 3.5,  "humidity": 42, "label": "冷藏室"},
    "veggie":  {"temp": 8.0,  "humidity": 85, "label": "蔬果层"},
    "freezer": {"temp": -18.0, "humidity": 15, "label": "冷冻室"},
    "door":    {"temp": 6.0,  "humidity": 30, "label": "门架"},
    "zero":    {"temp": 0.0,  "humidity": 50, "label": "冰温层"},
}

# 压缩机周期参数
COMPRESSOR_PERIOD_SEC = 20 * 60   # 20分钟一个完整周期
COMPRESSOR_AMP_TEMP = 0.3        # 温度振幅 ±0.3°C
COMPRESSOR_AMP_HUM = 1.5         # 湿度振幅 ±1.5%

# 开门事件影响参数
DOOR_TEMP_SPIKE = 1.5            # 开门瞬间温度跳升°C
DOOR_HUMIDITY_SPIKE = 8.0        # 开门瞬间湿度跳升%
DOOR_DECAY_TAU = 15 * 60         # 衰减时间常数（15分钟回到基准的63%）

# 昼夜波动
DAY_NIGHT_AMP = 0.3              # ±0.3°C
DAY_NIGHT_PEAK_HOUR = 15         # 下午3点最高

# 食材负载影响
LOAD_DAMPING_FACTOR = 0.05       # 每个食材减少波动5%（最多减80%）
LOAD_HUMIDITY_BOOST = 0.3        # 每个食材增加湿度0.3%（最多+8%）

# 运行模式
MODES = {
    "smart":  {"name": "智能模式", "temp_offset": 0,    "desc": "自动调节温度"},
    "eco":    {"name": "节能模式", "temp_offset": 1.0,  "desc": "温度略高，节省能耗"},
    "rapid":  {"name": "速冷模式", "temp_offset": -2.0, "desc": "快速降温"},
    "holiday":{"name": "假日模式", "temp_offset": 2.0,  "desc": "长期无人，节能运行"},
}

# 全局状态
_current_mode = "smart"
_start_time = time.time()


def set_mode(mode: str):
    global _current_mode
    if mode in MODES:
        _current_mode = mode


def get_mode() -> dict:
    m = MODES.get(_current_mode, MODES["smart"])
    return {"mode": _current_mode, **m}


def _compressor_wave(t, zone):
    # 每个分区有不同的相位偏移，模拟不同压缩机管路
    phase_offsets = {"fridge": 0, "veggie": 0.4, "freezer": 1.2, "door": 0.8, "zero": 2.0}
    phase = phase_offsets.get(zone, 0)
    omega = 2 * math.pi / COMPRESSOR_PERIOD_SEC
    temp_wave = COMPRESSOR_AMP_TEMP * math.sin(omega * t + phase)
    hum_wave = COMPRESSOR_AMP_HUM * math.cos(omega * t + phase + 0.5)
    return temp_wave, hum_wave


def _day_night_offset():
    hour = datetime.now().hour + datetime.now().minute / 60.0
    # 正弦波，峰值在 DAY_NIGHT_PEAK_HOUR
    return DAY_NIGHT_AMP * math.sin(2 * math.pi * (hour - DAY_NIGHT_PEAK_HOUR + 6) / 24)


def _door_event_effect(zone, door_opens_today, last_open_time=None):
    if door_opens_today <= 0:
        return 0.0, 0.0

    # 只对门架和冷藏室影响最大
    zone_sensitivity = {"door": 1.0, "fridge": 0.8, "veggie": 0.6, "zero": 0.4, "freezer": 0.2}
    sensitivity = zone_sensitivity.get(zone, 0.5)

    now = time.time()
    if last_open_time and last_open_time > 0:
        elapsed = now - last_open_time
    else:
        # 估算：假设最近一次开门在 (当前小时的随机时刻)
        elapsed = random.uniform(300, 1800)

    # 指数衰减
    decay = math.exp(-elapsed / DOOR_DECAY_TAU)
    temp_effect = DOOR_TEMP_SPIKE * sensitivity * decay
    hum_effect = DOOR_HUMIDITY_SPIKE * sensitivity * decay

    # 频繁开门的累积效应（基准偏移）
    freq_offset = min(door_opens_today * 0.05, 0.5) * sensitivity

    return temp_effect + freq_offset, hum_effect


def _load_effect(zone, item_count):
    # 波动抑制比例（0~0.8）
    damping = min(item_count * LOAD_DAMPING_FACTOR, 0.8)
    # 湿度提升
    hum_boost = min(item_count * LOAD_HUMIDITY_BOOST, 8.0)
    return damping, hum_boost


def get_environment(zone_item_counts=None, door_opens_today=0, last_open_time=None):
    # 计算当前所有分区的温湿度环境数据
    if zone_item_counts is None:
        zone_item_counts = {}

    now_ts = time.time()
    t = now_ts - _start_time  # 运行秒数
    mode_info = get_mode()
    temp_offset = MODES.get(_current_mode, {}).get("temp_offset", 0)

    zones = {}
    for zone_key, defaults in ZONE_DEFAULTS.items():
        base_temp = defaults["temp"]
        base_hum = defaults["humidity"]
        item_count = zone_item_counts.get(zone_key, 0)

        # 1. 压缩机周期波动
        comp_temp, comp_hum = _compressor_wave(t, zone_key)

        # 2. 食材负载抑制
        damping, hum_boost = _load_effect(zone_key, item_count)
        comp_temp *= (1 - damping)
        comp_hum *= (1 - damping)

        # 3. 开门事件
        door_temp, door_hum = _door_event_effect(zone_key, door_opens_today, last_open_time)

        # 4. 昼夜波动（冷冻室受影响最小）
        day_night = _day_night_offset()
        if zone_key == "freezer":
            day_night *= 0.2

        # 5. 随机噪声
        noise_temp = random.gauss(0, 0.08)
        noise_hum = random.gauss(0, 0.6)

        # 6. 模式偏移（冷冻室偏移量翻倍）
        mode_temp = temp_offset * (2.0 if zone_key == "freezer" else 1.0)

        # 合成
        final_temp = base_temp + comp_temp + door_temp + day_night + noise_temp + mode_temp
        final_hum = base_hum + comp_hum + door_hum + hum_boost + noise_hum

        # 约束范围
        if zone_key == "freezer":
            final_temp = max(-25, min(-10, final_temp))
        else:
            final_temp = max(-5, min(15, final_temp))
        final_hum = max(5, min(99, final_hum))

        zones[zone_key] = {
            "temp": round(final_temp, 1),
            "humidity": round(final_hum, 0),
            "label": defaults["label"],
            "items": item_count,
        }

    return {
        "mode": mode_info,
        "zones": zones,
        "door_opens_today": door_opens_today,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
