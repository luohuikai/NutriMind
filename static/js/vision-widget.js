// vision-widget.js — 食材视觉识别悬浮组件
// 双模式: YOLO实时(WebSocket) + 拍照识别(LLM)
(function () {
  'use strict';

  const API = '';
  const PANEL_ID = 'visionPanel';
  if (document.getElementById(PANEL_ID)) return;

  const ZONE_NAMES = { fridge:'冷藏室', veggie:'蔬果层', freezer:'冷冻室', door:'门架', zero:'冰温层' };

  /* CSS */
  const css = document.createElement('style');
  css.textContent = `
#visionToggleBtn{position:relative;display:flex;align-items:center;justify-content:center;width:36px;height:36px;border-radius:10px;border:none;background:transparent;cursor:pointer;transition:all .2s;color:#334155;}
#visionToggleBtn:hover{background:#f1f5f9;color:#006D40;}
#visionToggleBtn.active{background:#006D40;color:#fff;}
#visionPanel{position:fixed;top:72px;right:28px;z-index:1800;width:400px;border-radius:20px;background:#fff;box-shadow:0 12px 48px rgba(0,0,0,0.15);display:none;flex-direction:column;overflow:hidden;transform:translateY(-10px) scale(0.97);opacity:0;transition:all .3s cubic-bezier(.4,0,.2,1);}
#visionPanel.open{display:flex;transform:translateY(0) scale(1);opacity:1;}
.vp-header{display:flex;align-items:center;justify-content:space-between;padding:14px 18px;border-bottom:1px solid #f1f5f9;background:linear-gradient(135deg,#f0fdf4,#fff);}
.vp-header h3{font-size:15px;font-weight:700;color:#1e293b;margin:0;display:flex;align-items:center;gap:6px;}
.vp-close{width:28px;height:28px;border-radius:8px;border:none;background:#f1f5f9;display:flex;align-items:center;justify-content:center;cursor:pointer;}
.vp-close:hover{background:#e2e8f0;}
.vp-mode-bar{display:flex;gap:4px;padding:10px 16px;background:#fafafa;border-bottom:1px solid #f1f5f9;}
.vp-mode-btn{flex:1;padding:6px;border-radius:8px;border:1px solid #e2e8f0;background:#fff;font-size:12px;font-weight:600;cursor:pointer;text-align:center;transition:all .15s;color:#475569;}
.vp-mode-btn:hover{border-color:#006D40;color:#006D40;}
.vp-mode-btn.active{background:#006D40;color:#fff;border-color:#006D40;}
.vp-video{position:relative;width:100%;height:240px;background:#111;overflow:hidden;}
.vp-video video{width:100%;height:100%;object-fit:cover;}
.vp-video canvas{position:absolute;top:0;left:0;width:100%;height:100%;pointer-events:none;}
.vp-overlay{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;color:#94a3b8;font-size:13px;gap:6px;background:rgba(0,0,0,0.7);}
.vp-overlay button{padding:8px 20px;border-radius:10px;border:none;background:#006D40;color:#fff;font-size:13px;font-weight:600;cursor:pointer;}
.vp-overlay button:hover{background:#004d2d;}
.vp-snap{position:absolute;bottom:12px;left:50%;transform:translateX(-50%);width:48px;height:48px;border-radius:50%;border:3px solid #fff;background:rgba(0,109,64,0.85);color:#fff;cursor:pointer;display:flex;align-items:center;justify-content:center;box-shadow:0 2px 12px rgba(0,0,0,0.3);}
.vp-snap:hover{background:#006D40;transform:translateX(-50%) scale(1.08);}
.vp-snap:disabled{opacity:0.4;cursor:not-allowed;}
.vp-msg{padding:8px 16px;font-size:12px;text-align:center;display:none;}
.vp-msg.ok{color:#15803d;background:#f0fdf4;}.vp-msg.err{color:#dc2626;background:#fef2f2;}
.vp-result{padding:12px 16px;max-height:220px;overflow-y:auto;}
.vp-result-title{font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.08em;color:#94a3b8;margin-bottom:8px;display:flex;justify-content:space-between;}
.vp-item{display:inline-flex;align-items:center;gap:4px;padding:4px 10px;margin:3px;border-radius:8px;font-size:12px;font-weight:500;}
.vp-item.水果{background:#fef9c3;color:#854d0e;}.vp-item.蔬菜{background:#dcfce7;color:#15803d;}.vp-item.根茎类{background:#fce7f3;color:#9d174d;}
.vp-item.坚果豆类{background:#fef3c7;color:#92400e;}.vp-item.肉类{background:#fee2e2;color:#991b1b;}.vp-item.海鲜{background:#e0f2fe;color:#0c4a6e;}
.vp-item.冷冻{background:#ede9fe;color:#5b21b6;}.vp-item.乳制品{background:#fdf4ff;color:#86198f;}.vp-item.未分类{background:#f1f5f9;color:#475569;}
.vp-item-x{border:none;background:none;cursor:pointer;color:inherit;opacity:0.4;font-size:14px;line-height:1;padding:0 2px;}.vp-item-x:hover{opacity:1;color:#dc2626;}
.vp-zone-tag{font-size:9px;opacity:0.6;margin-left:2px;}
.vp-add-row{display:flex;gap:6px;padding:0 16px 10px;}
.vp-add-row input{flex:1;padding:6px 10px;border:1px solid #e2e8f0;border-radius:8px;font-size:12px;outline:none;}.vp-add-row input:focus{border-color:#006D40;}
.vp-add-row select{padding:6px 8px;border:1px solid #e2e8f0;border-radius:8px;font-size:11px;outline:none;}
.vp-add-row button{padding:6px 12px;border:none;border-radius:8px;background:#006D40;color:#fff;font-size:11px;font-weight:600;cursor:pointer;}
.vp-footer{display:flex;justify-content:space-between;align-items:center;padding:10px 16px;border-top:1px solid #f1f5f9;font-size:11px;color:#94a3b8;}
.vp-footer button{padding:4px 12px;border:1px solid #e2e8f0;border-radius:8px;background:#fff;font-size:11px;cursor:pointer;}.vp-footer button:hover{border-color:#006D40;color:#006D40;}
#vpDateModal{position:fixed;top:72px;right:444px;z-index:1801;width:320px;max-height:560px;border-radius:20px;background:#fff;box-shadow:0 12px 48px rgba(0,0,0,0.18);display:none;flex-direction:column;overflow:hidden;transform:translateX(10px);opacity:0;transition:all .3s cubic-bezier(.4,0,.2,1);}
#vpDateModal.open{display:flex;transform:translateX(0);opacity:1;}
.vpd-header{padding:14px 18px;border-bottom:1px solid #f1f5f9;background:linear-gradient(135deg,#fef9c3,#fff);display:flex;align-items:center;justify-content:space-between;}
.vpd-header h3{font-size:14px;font-weight:700;color:#1e293b;margin:0;display:flex;align-items:center;gap:6px;}
.vpd-tip{padding:8px 16px;font-size:11px;color:#64748b;background:#fafafa;border-bottom:1px solid #f1f5f9;line-height:1.4;}
.vpd-list{padding:10px 14px;overflow-y:auto;flex:1;}
.vpd-card{border:1px solid #e2e8f0;border-radius:12px;padding:10px 12px;margin-bottom:10px;background:#fff;}
.vpd-card-name{font-size:13px;font-weight:700;color:#0f172a;margin-bottom:6px;display:flex;align-items:center;justify-content:space-between;}
.vpd-card-cat{font-size:10px;color:#94a3b8;font-weight:500;}
.vpd-row{display:flex;align-items:center;gap:6px;margin-top:6px;font-size:11px;color:#475569;}
.vpd-row label{min-width:54px;color:#64748b;}
.vpd-row input{flex:1;padding:5px 8px;border:1px solid #e2e8f0;border-radius:6px;font-size:11px;outline:none;}
.vpd-row input:focus{border-color:#006D40;}
.vpd-row .vpd-val{font-weight:600;color:#15803d;}
.vpd-actions{display:flex;gap:6px;margin-top:8px;}
.vpd-btn{flex:1;padding:6px;border:none;border-radius:6px;font-size:11px;font-weight:600;cursor:pointer;}
.vpd-btn-ai{background:#fef3c7;color:#92400e;}.vpd-btn-ai:hover{background:#fde68a;}
.vpd-btn-save{background:#006D40;color:#fff;}.vpd-btn-save:hover{background:#004d2d;}
.vpd-msg{font-size:10px;color:#64748b;margin-top:6px;line-height:1.3;}
.vpd-msg.err{color:#dc2626;}
.vpd-empty{padding:24px;text-align:center;color:#94a3b8;font-size:12px;}
@media(max-width:900px){#vpDateModal{right:28px;top:auto;bottom:20px;}}
@media(max-width:480px){#visionPanel{width:calc(100vw - 16px);right:8px;top:68px;}#vpDateModal{width:calc(100vw - 16px);right:8px;}}
`;
  document.head.appendChild(css);

  /* 导航栏按钮 */
  const sa = document.getElementById('navStatusArea');
  if (sa) { const b = document.createElement('button'); b.id = 'visionToggleBtn'; b.title = '食材识别'; b.innerHTML = '<span class="material-symbols-outlined" style="font-size:20px;">photo_camera</span>'; sa.insertBefore(b, sa.firstChild); }

  /* DOM */
  const wrap = document.createElement('div');
  wrap.innerHTML = `
  <div id="${PANEL_ID}">
    <div class="vp-header">
      <h3><span class="material-symbols-outlined" style="font-size:18px;color:#006D40;">photo_camera</span>食材识别</h3>
      <button class="vp-close" id="vpClose"><span class="material-symbols-outlined" style="font-size:16px;">close</span></button>
    </div>
    <div class="vp-mode-bar">
      <button class="vp-mode-btn active" id="vpModeYolo">实时识别 (YOLO)</button>
      <button class="vp-mode-btn" id="vpModeSnap">拍照识别 (AI)</button>
    </div>
    <div class="vp-video" id="vpVideo">
      <video id="vpCamVideo" autoplay playsinline muted></video>
      <canvas id="vpBoxCanvas"></canvas>
      <div class="vp-overlay" id="vpOverlay">
        <span class="material-symbols-outlined" style="font-size:40px;">videocam_off</span>
        <span id="vpOverlayText">点击启动</span>
        <button id="vpStartBtn">启动识别</button>
      </div>
      <button class="vp-snap" id="vpSnapBtn" style="display:none;" title="拍照识别">
        <span class="material-symbols-outlined" style="font-size:24px;">photo_camera</span>
      </button>
    </div>
    <div id="vpMsg" class="vp-msg"></div>
    <div class="vp-result">
      <div class="vp-result-title"><span>冰箱食材</span><span id="vpCount">0 种</span></div>
      <div id="vpItemList"></div>
    </div>
    <div class="vp-add-row">
      <input id="vpAddInput" placeholder="手动添加食材..." />
      <select id="vpAddCat"><option value="水果">水果</option><option value="蔬菜">蔬菜</option><option value="肉类">肉类</option><option value="海鲜">海鲜</option><option value="乳制品">乳制品</option><option value="根茎类">根茎类</option><option value="主食">主食</option><option value="调味品">调味品</option><option value="冷冻">冷冻</option></select>
      <button id="vpAddBtn">添加</button>
    </div>
    <div class="vp-footer"><span id="vpZoneInfo"></span><button id="vpClearBtn">清空全部</button></div>
  </div>
  <div id="vpDateModal">
    <div class="vpd-header">
      <h3><span class="material-symbols-outlined" style="font-size:16px;color:#92400e;">event</span>日期补录</h3>
      <span id="vpdCount" style="font-size:11px;color:#94a3b8;">0 项</span>
    </div>
    <div class="vpd-tip">检测到的食材缺少生产日期或保质期，请补录或让 AI 估算。</div>
    <div class="vpd-list" id="vpdList"></div>
  </div>`;
  document.body.appendChild(wrap);

  /* 引用 */
  const panel = document.getElementById(PANEL_ID);
  const toggleBtn = document.getElementById('visionToggleBtn');
  const closeBtn = document.getElementById('vpClose');
  const modeYolo = document.getElementById('vpModeYolo');
  const modeSnap = document.getElementById('vpModeSnap');
  const camVideo = document.getElementById('vpCamVideo');
  const boxCanvas = document.getElementById('vpBoxCanvas');
  const overlay = document.getElementById('vpOverlay');
  const overlayText = document.getElementById('vpOverlayText');
  const startBtn = document.getElementById('vpStartBtn');
  const snapBtn = document.getElementById('vpSnapBtn');
  const msgEl = document.getElementById('vpMsg');
  const itemListEl = document.getElementById('vpItemList');
  const countEl = document.getElementById('vpCount');
  const zoneInfoEl = document.getElementById('vpZoneInfo');
  let isOpen = false, mode = 'yolo', pollTimer = null, camStream = null;
  let ws = null, wsBusy = false;
  // 用于截帧发送的隐藏 canvas
  const sendCanvas = document.createElement('canvas');

  /* 开关面板 */
  toggleBtn?.addEventListener('click', () => {
    isOpen = !isOpen;
    panel.classList.toggle('open', isOpen);
    toggleBtn.classList.toggle('active', isOpen);
    if (isOpen) { loadItems(); startPoll(); }
    else {
      stopYolo(); stopCam(); stopPoll();
      document.getElementById('vpDateModal')?.classList.remove('open');
      _lastPendingSig = '';
    }
  });
  closeBtn?.addEventListener('click', () => { if (isOpen) toggleBtn.click(); });

  /* 模式切换 */
  modeYolo?.addEventListener('click', () => switchMode('yolo'));
  modeSnap?.addEventListener('click', () => switchMode('snap'));
  function switchMode(m) {
    mode = m;
    modeYolo.classList.toggle('active', m === 'yolo');
    modeSnap.classList.toggle('active', m === 'snap');
    stopYolo(); stopCam(); stopPoll();
    camVideo.style.display = 'none';
    snapBtn.style.display = 'none';
    overlay.style.display = 'flex';
    overlayText.textContent = m === 'yolo' ? '启动 YOLO 实时识别' : '启动浏览器摄像头';
    startBtn.textContent = '启动识别';
    if (isOpen) startPoll();
  }

  startBtn?.addEventListener('click', () => {
    if (mode === 'yolo') startYolo();
    else startCam();
  });

  function getWsUrl() {
    const loc = window.location;
    const proto = loc.protocol === 'https:' ? 'wss:' : 'ws:';
    return `${proto}//${loc.host}/api/vision/ws`;
  }

  /* 在 canvas 上画检测框 */
  function drawDetections(detections, frameSize) {
    const ctx = boxCanvas.getContext('2d');
    const vw = boxCanvas.clientWidth;
    const vh = boxCanvas.clientHeight;
    boxCanvas.width = vw;
    boxCanvas.height = vh;
    ctx.clearRect(0, 0, vw, vh);
    if (!detections || !detections.length || !frameSize) return;
    const [fw, fh] = frameSize;
    const sx = vw / fw, sy = vh / fh;
    ctx.strokeStyle = '#00ff00';
    ctx.lineWidth = 2;
    ctx.font = 'bold 13px sans-serif';
    detections.forEach(d => {
      const [x1, y1, x2, y2] = d.bbox;
      const dx = x1 * sx, dy = y1 * sy, dw = (x2 - x1) * sx, dh = (y2 - y1) * sy;
      ctx.strokeRect(dx, dy, dw, dh);
      const label = `${d.name} ${(d.confidence * 100).toFixed(0)}%`;
      ctx.fillStyle = 'rgba(0,0,0,0.6)';
      ctx.fillRect(dx, Math.max(0, dy - 18), ctx.measureText(label).width + 8, 18);
      ctx.fillStyle = '#00ff00';
      ctx.fillText(label, dx + 4, Math.max(13, dy - 4));
    });
  }

  /* YOLO 实时模式 */
  async function startYolo() {
    overlayText.textContent = '正在启动摄像头...';
    startBtn.style.display = 'none';

    try {
      camStream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'environment', width: 640, height: 480 }
      });
      camVideo.srcObject = camStream;
      camVideo.style.display = 'block';
    } catch (e) {
      overlayText.textContent = '无法访问摄像头（需要 HTTPS）';
      startBtn.textContent = '重试';
      startBtn.style.display = '';
      return;
    }

    try {
      const res = await fetch(`${API}/api/vision/start`, { method: 'POST' });
      const data = await res.json();
      if (!data.ok) {
        overlayText.textContent = data.error || 'YOLO 启动失败';
        startBtn.textContent = '重试';
        startBtn.style.display = '';
        stopCam();
        return;
      }
    } catch (e) {
      overlayText.textContent = '无法连接后端';
      startBtn.textContent = '重试';
      startBtn.style.display = '';
      stopCam();
      return;
    }

    overlay.style.display = 'none';

    try {
      ws = new WebSocket(getWsUrl());
      ws.binaryType = 'arraybuffer';

      ws.onopen = () => {
        console.log('[YOLO WS] 连接成功');
        showMsg('YOLO 实时识别已启动', 'ok');
        wsBusy = false;
        sendFrame();
      };

      ws.onmessage = (evt) => {
        try {
          const result = JSON.parse(evt.data);
          if (result.error) {
            console.warn('[YOLO WS] 服务端错误:', result.error);
          } else {
            const n = (result.detections || []).length;
            if (n > 0) console.log('[YOLO] 检测到', n, '个目标:', result.detections.map(d => d.name));
            drawDetections(result.detections, result.frame_size);
          }
        } catch (e) {
          console.error('[YOLO WS] 解析错误:', e);
        }
        wsBusy = false;
        sendFrame();
      };

      ws.onclose = (e) => { console.log('[YOLO WS] 关闭, code:', e.code, 'reason:', e.reason); };
      ws.onerror = (e) => { console.error('[YOLO WS] 错误:', e); showMsg('WebSocket 连接异常', 'err'); };
    } catch (e) {
      showMsg('WebSocket 连接失败', 'err');
    }

    startPoll();
  }

  function sendFrame() {
    if (wsBusy) return;
    if (!ws || ws.readyState !== WebSocket.OPEN || !camStream) return;
    if (!camVideo.videoWidth) return;
    wsBusy = true;
    sendCanvas.width = camVideo.videoWidth;
    sendCanvas.height = camVideo.videoHeight;
    sendCanvas.getContext('2d').drawImage(camVideo, 0, 0);
    sendCanvas.toBlob((blob) => {
      if (blob && ws && ws.readyState === WebSocket.OPEN) {
        blob.arrayBuffer().then(buf => ws.send(buf));
      } else {
        wsBusy = false;
      }
    }, 'image/jpeg', 0.6);
  }

  function stopYolo() {
    if (ws) { ws.close(); ws = null; }
    wsBusy = false;
    const ctx = boxCanvas.getContext('2d');
    if (ctx) ctx.clearRect(0, 0, boxCanvas.width, boxCanvas.height);
    stopCam();
    fetch(`${API}/api/vision/stop`, { method: 'POST' }).catch(() => {});
  }

  /* 拍照识别模式 */
  async function startCam() {
    try {
      camStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment', width: 640, height: 480 } });
      camVideo.srcObject = camStream;
      camVideo.style.display = 'block';
      overlay.style.display = 'none';
      snapBtn.style.display = 'flex';
    } catch (e) {
      overlayText.textContent = '无法访问摄像头（需要 HTTPS）';
      startBtn.textContent = '重试';
      startBtn.style.display = '';
    }
  }
  function stopCam() {
    if (camStream) { camStream.getTracks().forEach(t => t.stop()); camStream = null; }
    camVideo.srcObject = null;
    camVideo.style.display = 'none';
  }

  /* 拍照按钮 */
  snapBtn?.addEventListener('click', async () => {
    if (!camStream) return;
    snapBtn.disabled = true;
    showMsg('正在识别...', 'ok');
    sendCanvas.width = camVideo.videoWidth || 640;
    sendCanvas.height = camVideo.videoHeight || 480;
    sendCanvas.getContext('2d').drawImage(camVideo, 0, 0);
    try {
      const blob = await new Promise(r => sendCanvas.toBlob(r, 'image/jpeg', 0.85));
      const fd = new FormData();
      fd.append('image', blob, 'capture.jpg');
      const res = await fetch(`${API}/api/vision/recognize`, { method: 'POST', body: fd });
      const data = await res.json();
      if (data.ok && data.items?.length) {
        showMsg(`识别到 ${data.items.length} 种食材，请在右侧补录生产日期`, 'ok');
        _lastPendingSig = '';
        loadItems();
      } else {
        showMsg(data.error || '未识别到食材，请调整角度', 'err');
      }
    } catch (e) {
      showMsg('网络错误', 'err');
    }
    snapBtn.disabled = false;
  });

  /* 轮询 */
  function startPoll() { stopPoll(); poll(); pollTimer = setInterval(poll, 2000); }
  function stopPoll() { if (pollTimer) { clearInterval(pollTimer); pollTimer = null; } }
  async function poll() {
    try {
      const res = await fetch(`${API}/api/vision/status`);
      const data = await res.json();
      const dbItems = data.db_items || data.items || [];
      const pendItems = data.pending_items || [];
      renderItems(dbItems, pendItems);
      syncFFStore(dbItems);
    } catch (e) {}
  }

  /* 渲染食材列表 */
  function renderItems(dbItems, pendItems) {
    dbItems = dbItems || [];
    pendItems = pendItems || [];
    const all = [
      ...dbItems.map(it => ({ ...it, _pending: false })),
      ...pendItems.map(it => ({ ...it, _pending: true })),
    ];
    countEl.textContent = `${all.length} 种`;
    if (!all.length) {
      itemListEl.innerHTML = '<div style="text-align:center;color:#94a3b8;font-size:12px;padding:8px;">暂无食材</div>';
      zoneInfoEl.textContent = '';
      renderDateModal([]);
      return;
    }
    itemListEl.innerHTML = all.map(it => {
      const safeName = String(it.name).replace(/'/g, "\\'");
      const isPending = it._pending;
      const mark = isPending ? '<span style="color:#dc2626;font-size:13px;line-height:1;" title="待补录生产日期">●</span>' : '';
      const delFn = isPending ? `window._vpDelPending('${safeName}')` : `window._vpDel('${safeName}')`;
      return `<span class="vp-item ${it.category||'未分类'}">${mark}${it.name}<span class="vp-zone-tag">${ZONE_NAMES[it.zone]||''}</span><button class="vp-item-x" onclick="${delFn}" title="移除">&times;</button></span>`;
    }).join('');
    const zones = {};
    all.forEach(it => { const z = it.zone || 'fridge'; zones[z] = (zones[z] || 0) + 1; });
    zoneInfoEl.textContent = Object.entries(zones).map(([z, c]) => `${ZONE_NAMES[z]||z} ${c}件`).join(' · ');
    renderDateModal(pendItems);
  }

  /* 日期补录弹窗 */
  const dateModal = document.getElementById('vpDateModal');
  const vpdList = document.getElementById('vpdList');
  const vpdCount = document.getElementById('vpdCount');
  let _lastPendingSig = '';

  function renderDateModal(pending) {
    pending = pending || [];
    if (!pending.length || !isOpen) { dateModal.classList.remove('open'); _lastPendingSig = ''; return; }
    const sig = pending.map(p => `${p.name}|${p.shelf_life_days||''}|${p.estimating?'1':'0'}`).join(';');
    dateModal.classList.add('open');
    vpdCount.textContent = `${pending.length} 项`;
    if (sig === _lastPendingSig) return;
    const inputCache = {};
    vpdList.querySelectorAll('input[data-field="pd"]').forEach(inp => {
      const n = inp.getAttribute('data-name');
      if (n && inp.value) inputCache[n] = inp.value;
    });
    _lastPendingSig = sig;
    vpdList.innerHTML = pending.map(it => {
      const safeName = String(it.name).replace(/"/g, '&quot;');
      const hasSl = !!it.shelf_life_days;
      let slDisplay;
      if (hasSl) slDisplay = `<span class="vpd-val">${it.shelf_life_days} 天</span>`;
      else if (it.estimating) slDisplay = `<span style="color:#94a3b8;">AI 估算中...</span>`;
      else slDisplay = `<span style="color:#dc2626;">估算失败</span> <button class="vpd-btn vpd-btn-ai" data-name="${safeName}" data-act="retry" style="padding:2px 8px;font-size:10px;margin-left:4px;">重试</button>`;
      return `<div class="vpd-card" data-card="${safeName}">
        <div class="vpd-card-name"><span>${it.name}</span><span class="vpd-card-cat">${it.category||''}</span></div>
        <div class="vpd-row"><label>生产日期</label><input type="date" data-name="${safeName}" data-field="pd" /></div>
        <div class="vpd-row"><label>保质期</label>${slDisplay}</div>
        <div class="vpd-actions"><button class="vpd-btn vpd-btn-save" data-name="${safeName}" data-act="save">保存到冰箱</button></div>
        <div class="vpd-msg" data-msg="${safeName}"></div>
      </div>`;
    }).join('');
    Object.entries(inputCache).forEach(([n, v]) => {
      const inp = vpdList.querySelector(`input[data-name="${n.replace(/"/g,'\\"')}"][data-field="pd"]`);
      if (inp) inp.value = v;
    });
  }

  function _vpdMsg(name, text, isErr) {
    const el = vpdList.querySelector(`[data-msg="${CSS.escape(name)}"]`);
    if (el) { el.textContent = text || ''; el.className = 'vpd-msg' + (isErr ? ' err' : ''); }
  }

  vpdList.addEventListener('click', async (e) => {
    const btn = e.target.closest('button.vpd-btn');
    if (!btn) return;
    const name = btn.getAttribute('data-name');
    const act = btn.getAttribute('data-act');
    if (act === 'save') {
      const card = vpdList.querySelector(`[data-card="${CSS.escape(name)}"]`);
      const inp = card?.querySelector('input[data-field="pd"]');
      const pd = inp?.value;
      if (!pd) { _vpdMsg(name, '请输入食材的生产日期', true); return; }
      btn.disabled = true;
      _vpdMsg(name, '保存中...', false);
      try {
        const r = await fetch(`${API}/api/vision/pending/save`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name, production_date: pd }) });
        const d = await r.json();
        if (d.ok) { _vpdMsg(name, '已保存', false); _lastPendingSig = ''; loadItems(); }
        else { _vpdMsg(name, d.error || '保存失败', true); btn.disabled = false; }
      } catch (err) { _vpdMsg(name, '网络错误', true); btn.disabled = false; }
    } else if (act === 'retry') {
      btn.disabled = true;
      _vpdMsg(name, 'AI 估算中...', false);
      try {
        const r = await fetch(`${API}/api/vision/pending/${encodeURIComponent(name)}/estimate`, { method: 'POST' });
        const d = await r.json();
        if (d.ok) { _vpdMsg(name, `估算 ${d.shelf_life_days} 天`, false); _lastPendingSig = ''; loadItems(); }
        else { _vpdMsg(name, d.error || '估算失败', true); btn.disabled = false; }
      } catch (err) { _vpdMsg(name, '网络错误', true); btn.disabled = false; }
    }
  });

  function syncFFStore(items) {
    if (!window.FFStore) return;
    FFStore.updateInventory(items.map(it => ({ name: it.name, category: it.category, zone: it.zone, confidence: it.confidence || 1, source: it.source || 'manual' })));
  }

  /* 手动添加 */
  document.getElementById('vpAddBtn')?.addEventListener('click', addManual);
  document.getElementById('vpAddInput')?.addEventListener('keydown', e => { if (e.key === 'Enter') addManual(); });
  async function addManual() {
    const inp = document.getElementById('vpAddInput');
    const name = inp?.value.trim();
    const cat = document.getElementById('vpAddCat')?.value || '水果';
    if (!name) return;
    try {
      const res = await fetch(`${API}/api/vision/add`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name, category: cat }) });
      const data = await res.json();
      if (data.ok) { inp.value = ''; loadItems(); showMsg(`已添加「${name}」→ ${ZONE_NAMES[data.item?.zone]||'冷藏室'}`, 'ok'); _notifyFridgeChanged(); }
    } catch (e) { showMsg('添加失败', 'err'); }
  }

  /* 删除/清空 */
  function _notifyFridgeChanged() { localStorage.setItem('ff_fridge_changed', Date.now().toString()); }
  window._vpDel = async function (name) {
    await fetch(`${API}/api/vision/items/${encodeURIComponent(name)}`, { method: 'DELETE' }).catch(() => {});
    loadItems(); _notifyFridgeChanged();
  };
  window._vpDelPending = async function (name) {
    await fetch(`${API}/api/vision/pending/${encodeURIComponent(name)}`, { method: 'DELETE' }).catch(() => {});
    _lastPendingSig = '';
    loadItems(); _notifyFridgeChanged();
  };
  document.getElementById('vpClearBtn')?.addEventListener('click', async () => {
    await fetch(`${API}/api/vision/clear`, { method: 'POST' }).catch(() => {});
    _lastPendingSig = '';
    renderItems([], []); if (window.FFStore) FFStore.updateInventory([]);
    showMsg('已清空', 'ok'); _notifyFridgeChanged();
  });

  async function loadItems() {
    try {
      const [r1, r2] = await Promise.all([fetch(`${API}/api/vision/items`), fetch(`${API}/api/vision/pending`)]);
      const d1 = await r1.json(), d2 = await r2.json();
      renderItems(d1.items || [], d2.items || []);
      syncFFStore(d1.items || []);
    } catch (e) {}
  }

  function showMsg(t, type) {
    msgEl.textContent = t; msgEl.className = 'vp-msg ' + (type || ''); msgEl.style.display = 'block';
    clearTimeout(msgEl._t); msgEl._t = setTimeout(() => { msgEl.style.display = 'none'; }, 4000);
  }

  setTimeout(loadItems, 500);
})();
