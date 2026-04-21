// global-state.js — FlavorFit 全局状态管理
// localStorage 持久化 + 跨标签页同步 + CustomEvent 事件总线
// 页面引入后通过 window.FFStore 访问
(function () {
  'use strict';

  const STORAGE_KEY = 'ff_global_state';
  const EVENT_PREFIX = 'ff:';

  /* 默认状态 */
  const DEFAULTS = {
    fridgeDoorStatus: false,          // false=关, true=开
    fridgeInventory: [],              // [{name,qty,unit,expiry,category}]
    voiceAssistantHistory: [],        // [{role,content,timestamp}]
    voiceAssistantActive: false,      // 语音助手是否激活
    fridgeDoorLog: [],                // [{time:ISO, action:'open'|'close'}] 今日开关记录
    fridgeDoorLogDate: '',            // 记录日期，跨天自动清零
    lastUpdated: '',
  };

  /* 核心 Store */
  class FlavorFitStore {
    constructor() {
      this._state = this._load();
      this._listeners = {};           // key → Set<fn>
      this._pollTimer = null;

      // 跨标签页同步
      window.addEventListener('storage', (e) => {
        if (e.key === STORAGE_KEY && e.newValue) {
          const prev = { ...this._state };
          this._state = { ...DEFAULTS, ...JSON.parse(e.newValue) };
          this._diffAndEmit(prev, this._state);
        }
      });
    }

    /* 读 */

    get(key) {
      return this._state[key];
    }

    getAll() {
      return { ...this._state };
    }

    /* 写（自动持久化 + 广播） */

    set(key, value) {
      if (!(key in DEFAULTS)) {
        console.warn(`[FFStore] Unknown key: ${key}`);
        return;
      }
      const prev = this._state[key];
      if (JSON.stringify(prev) === JSON.stringify(value)) return; // 无变化
      this._state[key] = value;
      this._state.lastUpdated = new Date().toISOString();
      this._save();
      this._emit(key, value, prev);
    }

    /* 批量更新 */
    patch(partial) {
      const prev = { ...this._state };
      let changed = false;
      for (const [k, v] of Object.entries(partial)) {
        if (k in DEFAULTS && JSON.stringify(this._state[k]) !== JSON.stringify(v)) {
          this._state[k] = v;
          changed = true;
        }
      }
      if (changed) {
        this._state.lastUpdated = new Date().toISOString();
        this._save();
        this._diffAndEmit(prev, this._state);
      }
    }

    /* 事件总线 */

    // 监听状态变化，key='*' 监听所有，返回 unsubscribe 函数
    on(key, fn) {
      if (!this._listeners[key]) this._listeners[key] = new Set();
      this._listeners[key].add(fn);
      return () => this._listeners[key]?.delete(fn);
    }

    // 一次性监听
    once(key, fn) {
      const unsub = this.on(key, (...args) => { unsub(); fn(...args); });
      return unsub;
    }

    // 手动触发自定义事件
    dispatch(action, payload) {
      window.dispatchEvent(new CustomEvent(`${EVENT_PREFIX}action`, {
        detail: { action, payload, timestamp: Date.now() }
      }));
      this._emit(`action:${action}`, payload);
    }

    /* 冰箱门便捷方法 */
    /* 把门状态同步到后端，避免 startPolling 的 GET 用旧的服务器值把本地"开"覆盖回"关" */
    _syncDoorToBackend(open) {
      try {
        fetch('/api/fridge/status', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ door_open: !!open }),
        }).catch(() => {});
      } catch (e) {}
    }

    toggleFridgeDoor() {
      // 真正的"切换"：根据当前状态翻转 + 按真实结果记录事件
      const newStatus = !this._state.fridgeDoorStatus;
      this.set('fridgeDoorStatus', newStatus);
      this._logDoorEvent(newStatus ? 'open' : 'close');
      this._syncDoorToBackend(newStatus);
    }

    openFridgeDoor() {
      // 已经是开 → 不重复计数，避免连续说"开门"导致次数飙升
      const wasOpen = this._state.fridgeDoorStatus === true;
      if (!wasOpen) {
        this.set('fridgeDoorStatus', true);
        this._logDoorEvent('open');
        this._syncDoorToBackend(true);
      }
    }

    closeFridgeDoor() {
      // 已经是关 → 同理不重复记录
      const wasOpen = this._state.fridgeDoorStatus === true;
      if (wasOpen) {
        this.set('fridgeDoorStatus', false);
        this._logDoorEvent('close');
        this._syncDoorToBackend(false);
      }
    }

    _logDoorEvent(action) {
      const today = new Date().toISOString().slice(0, 10);
      /* 跨天清零 */
      if (this._state.fridgeDoorLogDate !== today) {
        this._state.fridgeDoorLog = [];
        this._state.fridgeDoorLogDate = today;
      }
      const log = [...(this._state.fridgeDoorLog || [])];
      log.push({ time: new Date().toISOString(), action });
      /* 直接写入并强制保存+广播，绕过 set 的相等检查 */
      this._state.fridgeDoorLog = log;
      this._state.fridgeDoorLogDate = today;
      this._state.lastUpdated = new Date().toISOString();
      this._save();
      this._emit('fridgeDoorLog', log);
      /* 把"开门"事件持久化到后端数据库（按天聚合）。关门事件不计入开门次数 */
      if (action === 'open') {
        try {
          fetch('/api/fridge/door/open', { method: 'POST' }).catch(() => {});
        } catch (e) {}
      }
    }

    getDoorStats() {
      const today = new Date().toISOString().slice(0, 10);
      if (this._state.fridgeDoorLogDate !== today) return { total: 0, hourly: new Array(24).fill(0), peakHour: null };
      const opens = (this._state.fridgeDoorLog || []).filter(e => e.action === 'open');
      const hourly = new Array(24).fill(0);
      opens.forEach(e => { const h = new Date(e.time).getHours(); hourly[h]++; });
      const max = Math.max(...hourly);
      const peakHour = max > 0 ? hourly.indexOf(max) : null;
      return { total: opens.length, hourly, peakHour };
    }

    get isFridgeOpen() {
      return this._state.fridgeDoorStatus === true;
    }

    /* 语音助手便捷方法 */

    toggleVoiceAssistant() {
      this.set('voiceAssistantActive', !this._state.voiceAssistantActive);
    }

    addVoiceMessage(role, content) {
      const history = [...(this._state.voiceAssistantHistory || [])];
      history.push({ role, content, timestamp: Date.now() });
      // 保留最近 50 条
      if (history.length > 50) history.splice(0, history.length - 50);
      this.set('voiceAssistantHistory', history);
    }

    clearVoiceHistory() {
      this.set('voiceAssistantHistory', []);
    }

    /* 食材库存便捷方法 */

    updateInventory(items) {
      this.set('fridgeInventory', items);
    }

    /* API 轮询 */

    startPolling(intervalMs = 10000) {
      this.stopPolling();
      this._poll(); // 立即执行一次
      this._pollTimer = setInterval(() => this._poll(), intervalMs);
    }

    stopPolling() {
      if (this._pollTimer) {
        clearInterval(this._pollTimer);
        this._pollTimer = null;
      }
    }

    async _poll() {
      try {
        const res = await fetch('/api/fridge/status');
        if (res.ok) {
          const data = await res.json();
          if (data.door_open !== undefined) {
            this.set('fridgeDoorStatus', data.door_open);
          }
          if (data.inventory) {
            this.set('fridgeInventory', data.inventory);
          }
        }
      } catch (e) {
        // 后端未启动或无此端点时静默
      }
    }

    /* 内部方法 */

    _load() {
      try {
        const raw = localStorage.getItem(STORAGE_KEY);
        return raw ? { ...DEFAULTS, ...JSON.parse(raw) } : { ...DEFAULTS };
      } catch (e) {
        return { ...DEFAULTS };
      }
    }

    _save() {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(this._state));
    }

    _emit(key, newVal, oldVal) {
      // 通知特定 key 的监听者
      this._listeners[key]?.forEach(fn => {
        try { fn(newVal, oldVal, key); } catch (e) { console.error('[FFStore]', e); }
      });
      // 通知通配符监听者
      this._listeners['*']?.forEach(fn => {
        try { fn(newVal, oldVal, key); } catch (e) { console.error('[FFStore]', e); }
      });
      // DOM 事件（供不直接引用 Store 的组件使用）
      window.dispatchEvent(new CustomEvent(`${EVENT_PREFIX}${key}`, {
        detail: { value: newVal, prev: oldVal }
      }));
    }

    _diffAndEmit(prev, next) {
      for (const key of Object.keys(DEFAULTS)) {
        if (JSON.stringify(prev[key]) !== JSON.stringify(next[key])) {
          this._emit(key, next[key], prev[key]);
        }
      }
    }
  }

  /* 单例挂载 */
  window.FFStore = new FlavorFitStore();

})();
