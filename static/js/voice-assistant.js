// voice-assistant.js — 语音助手悬浮组件
// STT/TTS + 网页感知 + FFStore 联动 + 离线降级
// 由 nav.js 动态加载
(function () {
  'use strict';

  const API_BASE = '';
  const VA_PANEL_ID = 'vaPanel';

  /* 防止重复初始化 */
  if (document.getElementById(VA_PANEL_ID)) return;

  /* 注入 CSS */
  const style = document.createElement('style');
  style.textContent = `
/* 语音助手悬浮球 — 牛油果 Lottie 动画 */
#vaFab{
  position:fixed;bottom:28px;right:28px;z-index:1900;
  width:96px;height:96px;border-radius:50%;border:none;
  background:transparent;cursor:grab;
  display:flex;align-items:center;justify-content:center;
  transition:filter .3s, transform .15s;
  padding:0;overflow:hidden;
  filter:drop-shadow(0 4px 12px rgba(0,109,64,0.3));
  user-select:none;-webkit-user-select:none;touch-action:none;
}
#vaFab:hover{filter:drop-shadow(0 6px 20px rgba(0,109,64,0.45));}
#vaFab:active{cursor:grabbing;}
#vaFab.dragging{transition:none !important;cursor:grabbing;}
#vaFab.listening{animation:va-pulse 1.5s infinite;}
@keyframes va-pulse{0%,100%{filter:drop-shadow(0 0 0 rgba(220,38,38,0.4));}50%{filter:drop-shadow(0 0 14px rgba(220,38,38,0.5));}}

/* 聊天面板 */
#vaPanel{
  position:fixed;z-index:1901;
  width:380px;max-height:540px;border-radius:20px;
  background:#fff;box-shadow:0 12px 48px rgba(0,0,0,0.15);
  display:none;flex-direction:column;overflow:hidden;
  transform:translateY(16px) scale(0.96);opacity:0;
  transition:all .3s cubic-bezier(.4,0,.2,1);
}
#vaPanel.open{display:flex;transform:translateY(0) scale(1);opacity:1;}

/* 面板头 */
.va-header{
  display:flex;align-items:center;justify-content:space-between;
  padding:16px 20px;border-bottom:1px solid #f1f5f9;
  background:linear-gradient(135deg,#f0fdf4,#fff);
}
.va-header h3{font-size:16px;font-weight:700;color:#1e293b;margin:0;display:flex;align-items:center;gap:8px;}
.va-header-close{
  width:28px;height:28px;border-radius:8px;border:none;background:#f1f5f9;
  display:flex;align-items:center;justify-content:center;cursor:pointer;
}
.va-header-close:hover{background:#e2e8f0;}

/* 消息区 */
.va-messages{
  flex:1;overflow-y:auto;padding:16px;display:flex;flex-direction:column;gap:12px;
  min-height:200px;max-height:360px;
}
.va-msg{display:flex;gap:8px;max-width:90%;}
.va-msg.user{align-self:flex-end;flex-direction:row-reverse;}
.va-msg-bubble{
  padding:10px 14px;border-radius:14px;font-size:14px;line-height:1.6;
  word-break:break-word;
}
.va-msg.assistant .va-msg-bubble{background:#f0fdf4;color:#1e293b;border-bottom-left-radius:4px;}
.va-msg.user .va-msg-bubble{background:#006D40;color:#fff;border-bottom-right-radius:4px;}
.va-msg-avatar{
  width:28px;height:28px;border-radius:8px;flex-shrink:0;
  display:flex;align-items:center;justify-content:center;font-size:14px;
}
.va-msg.assistant .va-msg-avatar{background:#dcfce7;color:#006D40;}
.va-msg.user .va-msg-avatar{background:#006D40;color:#fff;}
.va-msg-tts{
  margin-top:4px;padding:2px 6px;border-radius:4px;border:none;
  background:transparent;color:#94a3b8;cursor:pointer;font-size:12px;
}
.va-msg-tts:hover{color:#006D40;}

/* 输入区 */
.va-input-area{
  display:flex;align-items:center;gap:8px;padding:12px 16px;
  border-top:1px solid #f1f5f9;background:#fafafa;
}
.va-input{
  flex:1;padding:10px 14px;border:1px solid #e2e8f0;border-radius:12px;
  font-size:14px;outline:none;resize:none;min-height:20px;max-height:80px;
  font-family:inherit;
}
.va-input:focus{border-color:#006D40;}
.va-send-btn,.va-mic-btn{
  width:36px;height:36px;border-radius:10px;border:none;
  display:flex;align-items:center;justify-content:center;cursor:pointer;
  transition:all .15s;flex-shrink:0;
}
.va-send-btn{background:#006D40;color:#fff;}
.va-send-btn:hover{background:#004d2d;}
.va-mic-btn{background:#f1f5f9;color:#475569;}
.va-mic-btn:hover{background:#e2e8f0;color:#006D40;}
.va-mic-btn.recording{background:#dc2626;color:#fff;animation:va-pulse 1.5s infinite;}

/* 响应式 */
@media(max-width:480px){
  #vaPanel{width:calc(100vw - 24px);right:12px;bottom:88px;max-height:70vh;}
  #vaFab{bottom:16px;right:16px;width:50px;height:50px;border-radius:14px;}
}
`;
  document.head.appendChild(style);

  /* 注入 DOM */
  /* 加载 Lottie 库（如果尚未加载） */
  if (!window.lottie && !document.querySelector('script[src*="lottie"]')) {
    const ls = document.createElement('script');
    ls.src = '../static/js/lottie.min.js';
    document.head.appendChild(ls);
  }

  const wrapper = document.createElement('div');
  wrapper.innerHTML = `
    <button id="vaFab" aria-label="语音助手">
      <div id="vaLottie" style="width:72px;height:72px;"></div>
    </button>
    <div id="${VA_PANEL_ID}">
      <div class="va-header">
        <h3><img src="../image/avocado-icon.png" style="width:24px;height:24px;border-radius:6px;">鲜小助</h3>
        <div style="display:flex;align-items:center;gap:6px;">
          <button class="va-header-close" id="vaHistoryBtn" title="查看历史记录" style="background:#e0f2fe;">
            <span class="material-symbols-outlined" style="font-size:16px;color:#0369a1;">history</span>
          </button>
          <button class="va-header-close" id="vaClearHistoryBtn" title="删除历史记录" style="background:#fee2e2;">
            <span class="material-symbols-outlined" style="font-size:16px;color:#dc2626;">delete</span>
          </button>
          <button class="va-header-close" id="vaClose">
            <span class="material-symbols-outlined" style="font-size:16px;">close</span>
          </button>
        </div>
      </div>
      <div class="va-messages" id="vaMessages"></div>
      <div class="va-input-area">
        <button class="va-mic-btn" id="vaMicBtn" title="语音输入">
          <span class="material-symbols-outlined" style="font-size:20px;">mic</span>
        </button>
        <textarea class="va-input" id="vaInput" rows="1" placeholder="输入消息或点击麦克风..." maxlength="500"></textarea>
        <button class="va-send-btn" id="vaSendBtn" title="发送">
          <span class="material-symbols-outlined" style="font-size:20px;">send</span>
        </button>
      </div>
    </div>
  `;
  document.body.appendChild(wrapper);

  /* 元素引用 */
  const fab = document.getElementById('vaFab');
  const panel = document.getElementById(VA_PANEL_ID);
  const closeBtn = document.getElementById('vaClose');
  const msgArea = document.getElementById('vaMessages');
  const input = document.getElementById('vaInput');
  const sendBtn = document.getElementById('vaSendBtn');
  const micBtn = document.getElementById('vaMicBtn');
  let panelOpen = false;

  /* 初始化牛油果 Lottie 动画 */
  function _initLottie() {
    if (window.lottie && document.getElementById('vaLottie')) {
      try {
        lottie.loadAnimation({
          container: document.getElementById('vaLottie'),
          renderer: 'svg',
          loop: true,
          autoplay: true,
          path: '../image/avocado-anim.json'
        });
      } catch(e) {}
    } else {
      setTimeout(_initLottie, 300);
    }
  }
  _initLottie();

  /* 拖拽功能 */
  let _dragState = { dragging: false, startX: 0, startY: 0, fabX: 0, fabY: 0, moved: false };

  function _positionPanel() {
    const fabRect = fab.getBoundingClientRect();
    const pw = 380, ph = 540;
    /* 面板在悬浮球上方，水平右对齐 */
    let left = fabRect.right - pw;
    let top = fabRect.top - ph - 4;
    /* 超出边界修正 */
    if (left < 8) left = 8;
    if (left + pw > window.innerWidth - 8) left = window.innerWidth - pw - 8;
    if (top < 8) { top = fabRect.bottom + 4; }
    panel.style.left = left + 'px';
    panel.style.top = top + 'px';
    panel.style.right = 'auto';
    panel.style.bottom = 'auto';
  }

  function _onDragStart(e) {
    e.preventDefault();
    const t = e.touches ? e.touches[0] : e;
    const rect = fab.getBoundingClientRect();
    _dragState = { dragging: true, startX: t.clientX, startY: t.clientY,
                   fabX: rect.left, fabY: rect.top, moved: false };
    fab.classList.add('dragging');
  }
  function _onDragMove(e) {
    if (!_dragState.dragging) return;
    const t = e.touches ? e.touches[0] : e;
    const dx = t.clientX - _dragState.startX;
    const dy = t.clientY - _dragState.startY;
    if (Math.abs(dx) > 3 || Math.abs(dy) > 3) _dragState.moved = true;
    let nx = _dragState.fabX + dx;
    let ny = _dragState.fabY + dy;
    /* 限制在窗口内 */
    const fw = fab.offsetWidth, fh = fab.offsetHeight;
    nx = Math.max(0, Math.min(window.innerWidth - fw, nx));
    ny = Math.max(0, Math.min(window.innerHeight - fh, ny));
    fab.style.left = nx + 'px';
    fab.style.top = ny + 'px';
    fab.style.right = 'auto';
    fab.style.bottom = 'auto';
    if (panelOpen) _positionPanel();
  }
  function _onDragEnd(e) {
    if (!_dragState.dragging) return;
    const wasMoved = _dragState.moved;
    _dragState.dragging = false;
    fab.classList.remove('dragging');
    /* 触摸端 preventDefault 会吞掉 click，需手动触发 */
    if (!wasMoved && e.type === 'touchend') {
      fab.click();
    }
  }

  fab.addEventListener('mousedown', _onDragStart);
  document.addEventListener('mousemove', _onDragMove);
  document.addEventListener('mouseup', _onDragEnd);
  fab.addEventListener('touchstart', _onDragStart, { passive: false });
  document.addEventListener('touchmove', _onDragMove, { passive: false });
  document.addEventListener('touchend', _onDragEnd);

  /* 开关面板（点击，非拖拽时触发） */
  fab.addEventListener('click', () => {
    if (_dragState.moved) { _dragState.moved = false; return; }
    panelOpen = !panelOpen;
    if (panelOpen) _positionPanel();
    panel.classList.toggle('open', panelOpen);
    if (panelOpen) {
      // 第一次打开：先尝试从数据库加载历史；没有再显示欢迎语
      loadHistoryFromDb(false).then(() => {
        if (msgArea.children.length === 0) {
          addMsg('assistant', '你好！我是你的语音助手，可以帮你填表单、查冰箱、控制设备，或回答饮食健康问题。');
        }
      });
      input.focus();
    }
  });
  closeBtn.addEventListener('click', () => { panelOpen = false; panel.classList.remove('open'); });

  /* 全局切换 */
  window._toggleVoiceAssistant = function () { fab.click(); };

  /* 持久化历史记录加载 */
  let _historyLoaded = false;
  async function loadHistoryFromDb(force) {
    if (_historyLoaded && !force) return;
    try {
      const res = await fetch(`${API_BASE}/api/voice/history?limit=100`);
      if (!res.ok) return;
      const data = await res.json();
      const rows = (data && data.history) || [];
      if (rows.length === 0) {
        _historyLoaded = true;
        return;
      }
      // 清空当前消息区，按时间正序渲染历史
      msgArea.innerHTML = '';
      // 顶部插入一条历史分隔提示
      const header = document.createElement('div');
      header.style.cssText = 'text-align:center;font-size:11px;color:#94a3b8;padding:4px 0;border-bottom:1px dashed #e2e8f0;margin-bottom:8px;';
      header.textContent = `── 历史记录 ${rows.length} 条（最多保留 100 条） ──`;
      msgArea.appendChild(header);
      rows.forEach(r => {
        // 历史记录直接渲染 DOM，不再写回 FFStore，避免重复
        const div = document.createElement('div');
        const role = r.role || 'assistant';
        div.className = `va-msg ${role}`;
        const avatar = role === 'assistant'
          ? '<img src="../image/avocado-icon.png" style="width:28px;height:28px;border-radius:8px;">'
          : '👤';
        const rendered = renderMarkdown(r.content || '');
        div.innerHTML = `
          <div class="va-msg-avatar">${avatar}</div>
          <div>
            <div class="va-msg-bubble">${rendered}</div>
            <div style="font-size:9px;color:#cbd5e1;margin-top:2px;">${r.created_at || ''}</div>
          </div>`;
        msgArea.appendChild(div);
      });
      msgArea.scrollTop = msgArea.scrollHeight;
      _historyLoaded = true;
    } catch (e) {
      _historyLoaded = true;
    }
  }

  document.getElementById('vaHistoryBtn')?.addEventListener('click', () => {
    loadHistoryFromDb(true);
  });

  /* 删除历史记录：弹原生 confirm 二次确认，再调后端 DELETE 接口 */
  document.getElementById('vaClearHistoryBtn')?.addEventListener('click', async () => {
    if (!confirm('确认删除所有聊天历史记录吗？此操作无法撤销。')) return;
    try {
      const res = await fetch(`${API_BASE}/api/voice/history`, { method: 'DELETE' });
      const data = await res.json();
      if (data && data.ok) {
        // 清空 FFStore 里的会话历史 + 当前面板消息
        if (window.FFStore) FFStore.clearVoiceHistory();
        msgArea.innerHTML = '';
        _historyLoaded = false;
        addMsg('assistant', `已删除全部聊天历史记录（共 ${data.deleted || 0} 条）。`);
      } else {
        addMsg('assistant', '删除失败：' + (data?.error || '未知错误'));
      }
    } catch (e) {
      addMsg('assistant', '删除失败：网络异常');
    }
  });

  /* 消息渲染 */
  function addMsg(role, text) {
    const div = document.createElement('div');
    div.className = `va-msg ${role}`;
    const avatar = role === 'assistant' ? '<img src="../image/avocado-icon.png" style="width:28px;height:28px;border-radius:8px;">' : '👤';
    const rendered = renderMarkdown(text);
    div.innerHTML = `
      <div class="va-msg-avatar">${avatar}</div>
      <div>
        <div class="va-msg-bubble">${rendered}</div>
        ${role === 'assistant' ? '<button class="va-msg-tts" title="朗读">🔊 朗读</button>' : ''}
      </div>`;
    if (role === 'assistant') {
      div.querySelector('.va-msg-tts')?.addEventListener('click', () => speak(stripMarkdownForSpeech(text)));
    }
    msgArea.appendChild(div);
    msgArea.scrollTop = msgArea.scrollHeight;

    /* 同步到 FFStore */
    if (window.FFStore) FFStore.addVoiceMessage(role, text);
  }

  /* 发送消息 */
  async function sendMessage() {
    const text = input.value.trim();
    if (!text) return;
    addMsg('user', text);
    input.value = '';
    input.style.height = 'auto';

    /* 显示思考提示 */
    const thinking = document.createElement('div');
    thinking.className = 'va-msg assistant';
    thinking.innerHTML = '<div class="va-msg-avatar">🤖</div><div><div class="va-msg-bubble" style="color:#94a3b8;">思考中...</div></div>';
    msgArea.appendChild(thinking);
    msgArea.scrollTop = msgArea.scrollHeight;

    try {
      const ctx = getPageContext();
      /* 注入 FFStore 数据 */
      if (window.FFStore) {
        ctx.fridgeInventory = FFStore.get('fridgeInventory') || [];
        ctx.fridgeDoorStatus = FFStore.get('fridgeDoorStatus');
        const doorStats = FFStore.getDoorStats();
        ctx.fridgeDoorOpen = ctx.fridgeDoorStatus;
        ctx.fridgeDoorOpenCount = doorStats.total;
        ctx.fridgeDoorPeakHour = doorStats.peakHour;
      }

      const userName = (() => { try { return JSON.parse(localStorage.getItem('food_ai_user_info') || '{}').name || ''; } catch (e) { return ''; } })();
      const history = window.FFStore ? (FFStore.get('voiceAssistantHistory') || []).slice(-10) : [];

      const res = await fetch(`${API_BASE}/api/voice/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          message: text,
          user_name: userName,
          page_context: ctx,
          history: history
        })
      });

      thinking.remove();

      if (res.ok) {
        const data = await res.json();
        addMsg('assistant', data.reply || '收到。');
        executeAction(data.action, text);
      } else {
        throw new Error('API error');
      }
    } catch (e) {
      thinking.remove();
      /* 离线降级 */
      const ctx = getPageContext();
      const fallback = getContextAwareResponse(text, ctx);
      addMsg('assistant', fallback);
      /* 尝试本地表单填充 */
      smartFillFormFromSemantics(text);
    }
  }

  sendBtn.addEventListener('click', sendMessage);
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendMessage(); }
  });
  /* 自动增高 */
  input.addEventListener('input', () => {
    input.style.height = 'auto';
    input.style.height = Math.min(input.scrollHeight, 80) + 'px';
  });

  /* Action 执行器 */
  function executeAction(action, originalMsg) {
    if (!action || !action.type) return;

    switch (action.type) {
      case 'fill_form': {
        const fields = action.payload?.fields;
        if (fields && typeof fields === 'object') {
          /* 构造语义填充文本 */
          const parts = Object.entries(fields).map(([k, v]) => `${k}${v}`);
          const filled = smartFillFormFromSemantics(parts.join(' '));
          if (filled.length === 0) {
            /* 备用：直接按 ID 填充 */
            for (const [k, v] of Object.entries(fields)) {
              const el = document.getElementById(k);
              if (el) { el.value = v; }
            }
          }
        }
        break;
      }
      case 'toggle_fridge': {
        if (!window.FFStore) break;
        const p = action.payload || {};
        // 兼容多种字段：open / status / action / state；兼容字符串 "开"/"关"/"open"/"close"
        const raw = p.open ?? p.status ?? p.action ?? p.state;
        let intent = null;  // 'open' | 'close' | 'toggle'
        if (raw === true || raw === 1) intent = 'open';
        else if (raw === false || raw === 0) intent = 'close';
        else if (typeof raw === 'string') {
          const s = raw.trim().toLowerCase();
          if (['true','1','yes','open','on','开','打开','开门'].includes(s)) intent = 'open';
          else if (['false','0','no','close','closed','off','关','关闭','关门'].includes(s)) intent = 'close';
          else if (['toggle','切换','开关'].includes(s)) intent = 'toggle';
        }
        // 兜底：从用户原话里识别"开/关"关键字，避免 LLM 漏字段
        if (!intent && originalMsg) {
          if (/(开门|打开冰箱|把.*门打开|开冰箱)/.test(originalMsg)) intent = 'open';
          else if (/(关门|关上冰箱|把.*门关|关冰箱)/.test(originalMsg)) intent = 'close';
        }
        if (intent === 'open')       FFStore.openFridgeDoor();
        else if (intent === 'close') FFStore.closeFridgeDoor();
        else                          FFStore.toggleFridgeDoor();
        break;
      }
      case 'navigate': {
        const page = action.payload?.page;
        if (page && /^[a-zA-Z0-9_-]+\.html$/.test(page)) {
          setTimeout(() => { window.location.href = page; }, 800);
        }
        break;
      }
      case 'run_analysis': {
        setTimeout(() => { window.location.href = 'analysis.html'; }, 800);
        break;
      }
    }
  }

  /* 语音输入 (STT) */
  let recognition = null;

  micBtn.addEventListener('click', () => {
    if (recognition) { recognition.stop(); return; }
    if (!('SpeechRecognition' in window) && !('webkitSpeechRecognition' in window)) {
      addMsg('assistant', '当前浏览器不支持语音识别，请使用 Chrome 浏览器。');
      return;
    }
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    recognition = new SR();
    recognition.lang = 'zh-CN';
    recognition.continuous = false;
    recognition.interimResults = false;

    micBtn.classList.add('recording');
    fab.classList.add('listening');

    recognition.onresult = (e) => {
      input.value = e.results[0][0].transcript;
      sendMessage();
    };
    recognition.onend = () => {
      micBtn.classList.remove('recording');
      fab.classList.remove('listening');
      recognition = null;
    };
    recognition.onerror = (e) => {
      console.warn('[VA] STT error:', e.error);
      micBtn.classList.remove('recording');
      fab.classList.remove('listening');
      recognition = null;
      if (e.error !== 'no-speech') addMsg('assistant', '语音识别失败，请重试或手动输入。');
    };
    recognition.start();
  });

  /* 语音合成 (TTS) */
  function speak(text) {
    if (!('speechSynthesis' in window) || !text) return;
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = 'zh-CN';
    u.rate = 0.95;
    u.pitch = 1;
    speechSynthesis.speak(u);
  }

  /* Markdown 转语音纯文本 */
  function stripMarkdownForSpeech(raw) {
    if (!raw) return '';
    let s = String(raw);
    s = s.replace(/```[\s\S]*?```/g, ' ');
    s = s.replace(/`([^`]+)`/g, '$1');
    s = s.replace(/\*\*([^*]+)\*\*/g, '$1');
    s = s.replace(/\*([^*]+)\*/g, '$1');
    s = s.replace(/^#{1,6}\s+/gm, '');
    s = s.replace(/\[([^\]]+)\]\([^)]+\)/g, '$1');
    s = s.replace(/^[*-]\s+/gm, '');
    s = s.replace(/^\d+\.\s+/gm, '');
    s = s.replace(/\s+/g, ' ').trim();
    return s;
  }

  /* 简易 Markdown 渲染 */
  function renderMarkdown(text) {
    let s = text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    s = s.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
    s = s.replace(/\*(.+?)\*/g, '<em>$1</em>');
    s = s.replace(/`([^`]+)`/g, '<code style="background:#f1f5f9;padding:1px 4px;border-radius:3px;">$1</code>');
    s = s.replace(/^### (.+)$/gm, '<div style="font-weight:700;margin-top:6px;">$1</div>');
    s = s.replace(/^## (.+)$/gm, '<div style="font-size:15px;font-weight:700;margin-top:8px;">$1</div>');
    s = s.replace(/^- (.+)$/gm, '• $1');
    s = s.replace(/\n/g, '<br>');
    return s;
  }

  /* 网页感知 */

  function getPageContext() {
    const context = {
      pageType: identifyPageType(),
      formFields: scanVisibleFormFields(false),
      foodDetection: null,
      userInfo: null,
      fridgeInventory: []
    };
    /* 食物识别 */
    try {
      if (window.foodDetectionResult) {
        context.foodDetection = { name: window.foodDetectionResult.name };
      } else if (localStorage.getItem('food_ai_recognized_food')) {
        context.foodDetection = { name: localStorage.getItem('food_ai_recognized_food') };
      }
    } catch (e) {}
    /* 用户信息 */
    try {
      const u = localStorage.getItem('food_ai_user_info');
      if (u) context.userInfo = JSON.parse(u);
    } catch (e) {}
    return context;
  }

  function identifyPageType() {
    const p = (location.pathname + location.href).toLowerCase();
    if (p.includes('index')) return 'food-recognition';
    if (p.includes('home')) return 'home';
    if (p.includes('fridge')) return 'fridge-management';
    if (p.includes('nutrition')) return 'nutrition-report';
    if (p.includes('science')) return 'health-education';
    if (p.includes('comment')) return 'message-board';
    if (p.includes('agent') || p.includes('analysis')) return 'agent';
    if (p.includes('community')) return 'community';
    return 'unknown';
  }

  function isElementVisible(el) {
    const s = getComputedStyle(el);
    return s.display !== 'none' && s.visibility !== 'hidden' && s.opacity !== '0' && el.offsetParent !== null;
  }

  function getFieldLabel(input) {
    const label = document.querySelector(`label[for="${input.id}"]`);
    if (label) return label.textContent.trim();
    const parent = input.closest('label');
    if (parent) return parent.textContent.replace(input.value, '').trim();
    return input.placeholder || input.name || input.id || null;
  }

  function buildFieldMetaText(input) {
    return [input.id, input.name, getFieldLabel(input), input.placeholder,
            input.getAttribute?.('aria-label'), input.getAttribute?.('title')].filter(Boolean).join(' ').toLowerCase();
  }

  function scanVisibleFormFields(includeElement) {
    const list = [];
    document.querySelectorAll('input, textarea, select').forEach(el => {
      if (el.closest('#' + VA_PANEL_ID)) return; /* 排除自身 */
      if (el.type === 'password' || el.type === 'file') return;
      if (!isElementVisible(el)) return;
      const f = {
        id: el.id || null, name: el.name || null,
        type: el.type || el.tagName.toLowerCase(),
        label: getFieldLabel(el), placeholder: el.placeholder || null,
        value: el.value || null, visible: true, required: el.required || false,
        metaText: buildFieldMetaText(el)
      };
      if (includeElement) f.element = el;
      if (!f.id && !f.name && !f.label) return;
      list.push(f);
    });
    return list;
  }

  /* Dice 相似度 + 语义匹配填充 */
  function diceSimilarity(a, b) {
    a = (a || '').toLowerCase(); b = (b || '').toLowerCase();
    if (!a || !b) return 0;
    if (a === b) return 1;
    if (a.includes(b) || b.includes(a)) return 0.88;
    const bigrams = s => { const p = ' ' + s + ' ', r = []; for (let i = 0; i < p.length - 1; i++) r.push(p.slice(i, i + 2)); return r; };
    const A = bigrams(a), B = bigrams(b), m = new Map();
    for (const x of A) m.set(x, (m.get(x) || 0) + 1);
    let inter = 0;
    for (const x of B) { const c = m.get(x); if (c > 0) { inter++; m.set(x, c - 1); } }
    return 2 * inter / (A.length + B.length);
  }

  function extractFillCandidates(msg) {
    const cands = [], push = (v, s) => { if (v != null && v !== '') cands.push({ value: String(v).trim(), snippet: (s || msg).slice(0, 160) }); };
    let m;
    m = msg.match(/(?:年龄|今年|周岁)[:：\s]*(\d{1,3})\s*(?:岁|周岁)?/); if (!m) m = msg.match(/(\d{1,3})\s*岁/);
    if (m) { const a = parseInt(m[1]); if (a >= 1 && a <= 120) push(String(a), m[0]); }
    m = msg.match(/(?:身高|高度)[:：\s]*(\d{2,3})\s*(?:cm|厘米|公分)?/i); if (!m) m = msg.match(/(\d{2,3})\s*(?:cm|厘米|公分)/i);
    if (m) { const h = parseInt(m[1]); if (h >= 50 && h <= 250) push(String(h), m[0]); }
    m = msg.match(/(?:体重)[:：\s]*(\d{2,3}(?:\.\d)?)\s*(?:kg|千克|公斤|斤)?/i); if (!m) m = msg.match(/(\d{2,3}(?:\.\d)?)\s*(?:kg|千克|公斤)/i);
    if (m) { const w = parseFloat(m[1]); if (w >= 10 && w <= 300) push(m[1], m[0]); }
    m = msg.match(/(?:我叫|我是|姓名|名字)[:：\s]*([^\s,，。！!？?]{1,24})/);
    if (m && m[1]) push(m[1].trim(), m[0]);
    m = msg.match(/([a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})/);
    if (m) push(m[1], m[0]);
    return cands;
  }

  function smartFillFormFromSemantics(message) {
    const fields = scanVisibleFormFields(true);
    if (!fields.length) return [];
    const filled = [], used = new Set();
    for (const c of extractFillCandidates(message)) {
      let best = null, bestScore = -1;
      for (const f of fields) {
        const s = Math.max(diceSimilarity(c.snippet, f.metaText || ''), diceSimilarity(c.snippet, (f.label || '').toLowerCase()));
        if (s > bestScore) { bestScore = s; best = f; }
      }
      if (!best || !best.element || used.has(best.element) || bestScore < 0.16) continue;
      best.element.value = c.value;
      used.add(best.element);
      filled.push(`${best.label || best.name || best.id}：${c.value}`);
    }
    return filled;
  }

  /* 离线降级回答 */
  function getContextAwareResponse(msg, ctx) {
    const lm = msg.toLowerCase();
    /* 冰箱门状态查询 */
    if (/冰箱门|门.*开|门.*关|开着|关着/.test(lm) && window.FFStore) {
      const isOpen = FFStore.get('fridgeDoorStatus');
      const stats = FFStore.getDoorStats();
      let reply = `冰箱门当前**${isOpen ? '打开' : '关闭'}**状态。`;
      if (stats.total > 0) {
        reply += `\n今日已开门 **${stats.total}** 次`;
        if (stats.peakHour !== null) reply += `，高峰时段在 ${stats.peakHour}:00`;
        reply += '。';
      }
      return reply;
    }
    /* 冰箱食材查询 */
    if (/冰箱/.test(lm) && window.FFStore) {
      const inv = FFStore.get('fridgeInventory') || [];
      if (inv.length > 0) return '冰箱里有：' + inv.map(i => i.name || i).join('、');
      return '冰箱目前是空的，请前往冰箱管理页面上传图片检测食材。';
    }
    if (/识别|什么食物/.test(lm)) {
      if (ctx.foodDetection?.name) return `已识别的食物是：**${ctx.foodDetection.name}**`;
      return '目前还没有识别任何食物，请先上传食物图片。';
    }
    if (/我的信息|个人信息/.test(lm) && ctx.userInfo) {
      const u = ctx.userInfo;
      return `你的信息：${u.name || ''}，${u.age || '?'}岁，${u.height || '?'}cm/${u.weight || '?'}kg`;
    }
    if (/你好|嗨|hello/i.test(lm)) return '你好！我可以帮你填表单、查冰箱、控制设备，问我任何问题吧！';
    /* 尝试表单填充 */
    const filled = smartFillFormFromSemantics(msg);
    if (filled.length > 0) return '已帮你填写：\n' + filled.map(f => `- ${f}`).join('\n');
    return '抱歉，后端暂时不可用。你可以试试：\n- 问"冰箱里有什么"\n- 说"我叫张三，今年68岁"\n- 问"识别了什么食物"';
  }

})();
