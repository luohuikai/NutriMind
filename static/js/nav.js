// nav.js — 统一导航栏组件，自动注入到所有页面
(function () {
  /* 登录态检查：未登录跳转登录页（login.html 自身除外） */
  const _currentPage = location.pathname.split('/').pop() || '';
  if (_currentPage !== 'login.html') {
    const _token = localStorage.getItem('auth_token');
    if (!_token) { location.href = 'login.html'; return; }
  }

  /* 全局 fetch 拦截：自动附加 Authorization header */
  const _originalFetch = window.fetch;
  window.fetch = function (input, init) {
    init = init || {};
    const token = localStorage.getItem('auth_token');
    if (token) {
      init.headers = init.headers || {};
      if (init.headers instanceof Headers) {
        if (!init.headers.has('Authorization')) init.headers.set('Authorization', 'Bearer ' + token);
      } else {
        if (!init.headers['Authorization']) init.headers['Authorization'] = 'Bearer ' + token;
      }
    }
    return _originalFetch.call(this, input, init).then(function (resp) {
      // 401 自动跳转登录页
      if (resp.status === 401 && _currentPage !== 'login.html') {
        localStorage.removeItem('auth_token');
        location.href = 'login.html';
      }
      return resp;
    });
  };

  /* 全局用户姓氏头像填充 */
  (function _fillSurnameAvatars() {
    var surname = '?';
    try {
      var info = JSON.parse(localStorage.getItem('food_ai_user_info') || '{}');
      if (info && info.name) surname = info.name[0];
    } catch(e) {}
    // 填充所有带 _auto_surname 类的元素 + 特定 id
    function fill() {
      document.querySelectorAll('._auto_surname').forEach(function(el) { el.textContent = surname; });
      ['agentUserAvatar', 'headerUserAvatar'].forEach(function(id) {
        var el = document.getElementById(id);
        if (el && el.textContent === '?') el.textContent = surname;
      });
    }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', fill);
    else fill();
    // 登录后 localStorage 变化时也更新
    window.addEventListener('storage', function(e) {
      if (e.key === 'food_ai_user_info') {
        try { surname = JSON.parse(e.newValue || '{}').name[0] || '?'; } catch(x) {}
        fill();
      }
    });
  })();

  /* 样式注入 */
  const css = document.createElement('style');
  css.textContent = `
/* ====== 统一导航栏 ====== */
#unified-nav{
  position:fixed;top:0;left:0;right:0;z-index:1000;height:64px;
  display:flex;align-items:center;
  background:rgba(255,255,255,0.82);
  backdrop-filter:blur(20px);-webkit-backdrop-filter:blur(20px);
  border-bottom:1px solid rgba(0,0,0,0.06);
  transition:box-shadow .3s;
}
#unified-nav.scrolled{box-shadow:0 4px 30px rgba(0,0,0,0.07);}

/* 导航按钮 */
.unav-btn{
  position:relative;display:flex;align-items:center;gap:6px;
  padding:7px 16px;border-radius:10px;border:none;background:transparent;
  font-size:14px;font-weight:600;color:#334155;cursor:pointer;
  transition:all .2s;font-family:'Inter','Manrope',system-ui,sans-serif;
}
.unav-btn:hover{background:#f1f5f9;color:#006D40;}
.unav-btn.active{color:#006D40;}
.unav-btn.active::after{
  content:'';position:absolute;bottom:-4px;left:50%;transform:translateX(-50%);
  width:22px;height:3px;background:linear-gradient(90deg,#2DD375,#006D40);border-radius:2px;
}

/* 下拉面板 */
.unav-group{position:relative;}
.unav-dropdown{
  position:absolute;top:calc(100% + 4px);left:50%;
  transform:translateX(-50%) translateY(6px);
  min-width:210px;
  background:rgba(255,255,255,0.97);backdrop-filter:blur(16px);
  border-radius:14px;padding:6px;
  box-shadow:0 12px 48px rgba(0,0,0,0.10),0 2px 8px rgba(0,0,0,0.05);
  border:1px solid rgba(0,0,0,0.06);
  opacity:0;visibility:hidden;pointer-events:none;
  transition:opacity .22s ease,transform .22s ease,visibility 0s .25s;
}
/* 按钮与面板之间的隐形桥接区，防止鼠标移入间隙时丢失 hover */
.unav-dropdown::before{
  content:'';position:absolute;left:0;right:0;top:-14px;height:14px;
}
.unav-group:hover .unav-dropdown{
  opacity:1;visibility:visible;pointer-events:auto;
  transform:translateX(-50%) translateY(0);
  transition:opacity .22s ease,transform .22s ease,visibility 0s 0s;
}
.unav-dropdown a{
  display:flex;align-items:center;gap:10px;
  padding:10px 14px;border-radius:10px;
  font-size:13px;font-weight:500;color:#475569;
  text-decoration:none;transition:all .15s;
  font-family:'Inter',system-ui,sans-serif;
}
.unav-dropdown a:hover{background:#f0fdf4;color:#006D40;}
.unav-dropdown a .material-symbols-outlined{font-size:18px;color:#94a3b8;transition:color .15s;}
.unav-dropdown a:hover .material-symbols-outlined{color:#2DD375;}
.unav-dropdown a.unav-current{background:#f0fdf4;color:#006D40;}
.unav-dropdown a.unav-current .material-symbols-outlined{color:#2DD375;}

/* 汉堡按钮 */
#navHamburger{display:none;flex-direction:column;gap:5px;padding:8px;cursor:pointer;border:none;background:transparent;z-index:1002;}
#navHamburger span{display:block;width:20px;height:2px;background:#334155;border-radius:2px;transition:all .3s;}
#navHamburger.open span:nth-child(1){transform:rotate(45deg) translate(5px,5px);}
#navHamburger.open span:nth-child(2){opacity:0;}
#navHamburger.open span:nth-child(3){transform:rotate(-45deg) translate(5px,-5px);}
@media(max-width:1023px){
  #navHamburger{display:flex;}
  #desktopNav{display:none!important;}
}

/* 移动端侧滑菜单 */
#mobileNavMenu{
  position:fixed;inset:0;z-index:999;
  pointer-events:none;opacity:0;transition:opacity .3s;
}
#mobileNavMenu.open{pointer-events:auto;opacity:1;}
#mobileNavOverlay{position:absolute;inset:0;background:rgba(0,0,0,0.3);}
#mobileNavPanel{
  position:absolute;right:0;top:0;height:100%;width:280px;
  background:#fff;box-shadow:-8px 0 30px rgba(0,0,0,0.1);
  transform:translateX(100%);transition:transform .3s cubic-bezier(.4,0,.2,1);
  overflow-y:auto;
}
#mobileNavMenu.open #mobileNavPanel{transform:translateX(0);}
.mnav-section{
  font-size:11px;font-weight:700;color:#94a3b8;
  text-transform:uppercase;letter-spacing:1.5px;
  padding:16px 16px 6px;
}
.mnav-link{
  display:flex;align-items:center;gap:10px;
  padding:11px 16px;margin:2px 8px;border-radius:10px;
  font-size:14px;font-weight:500;color:#475569;
  text-decoration:none;transition:all .15s;
}
.mnav-link:hover,.mnav-link.unav-current{background:#f0fdf4;color:#006D40;}
.mnav-link .material-symbols-outlined{font-size:20px;color:#94a3b8;transition:color .15s;}
.mnav-link:hover .material-symbols-outlined,.mnav-link.unav-current .material-symbols-outlined{color:#2DD375;}

/* 冰箱门状态指示 */
.unav-fridge-status{
  display:flex;align-items:center;gap:5px;
  padding:4px 12px 4px 8px;border-radius:20px;
  background:#f0fdf4;border:1px solid #dcfce7;
  cursor:pointer;transition:all .2s;
}
.unav-fridge-status:hover{background:#dcfce7;}
.unav-fridge-status.door-open{background:#fef2f2;border-color:#fecaca;}
.unav-fridge-status.door-open:hover{background:#fecaca;}
#fridgeDoorIcon.door-open{color:#ef4444 !important;transform:rotateY(30deg);}
#fridgeDoorIcon.door-closed{color:#22c55e !important;}

/* 用户头像下拉 */
.unav-user-group{position:relative;display:flex;align-items:center;}
.unav-user-btn{
  display:flex;align-items:center;justify-content:center;
  width:36px;height:36px;border-radius:50%;border:2px solid #e2e8f0;
  background:#f1f5f9;cursor:pointer;transition:all .2s;color:#475569;
}
.unav-user-btn:hover{border-color:#006D40;background:#f0fdf4;color:#006D40;}
.unav-user-dropdown{
  position:absolute;top:calc(100% + 8px);right:0;min-width:280px;
  background:#fff;border-radius:14px;
  box-shadow:0 12px 40px rgba(0,0,0,0.12),0 0 0 1px rgba(0,0,0,0.04);
  opacity:0;visibility:hidden;transform:translateY(-6px);
  transition:all .2s ease;z-index:99;padding:16px;pointer-events:none;
}
.unav-user-dropdown.open{opacity:1;visibility:visible;transform:translateY(0);pointer-events:auto;}
.unav-user-avatar{
  width:40px;height:40px;border-radius:50%;
  background:linear-gradient(135deg,#2DD375,#006D40);
  display:flex;align-items:center;justify-content:center;color:#fff;flex-shrink:0;
}
.unav-user-name{font-size:14px;font-weight:700;color:#1e293b;}
.unav-user-meta{font-size:11px;color:#64748b;line-height:1.5;}
.unav-user-tag{
  display:inline-block;font-size:10px;padding:2px 8px;border-radius:99px;
  background:#f0fdf4;color:#006D40;font-weight:600;
}
.unav-user-action{
  display:flex;align-items:center;gap:6px;padding:8px 12px;border-radius:8px;
  font-size:12px;font-weight:600;color:#475569;cursor:pointer;border:none;
  background:transparent;transition:all .15s;width:100%;text-align:left;
}
.unav-user-action:hover{background:#f0fdf4;color:#006D40;}
.unav-user-login input{
  flex:1;padding:6px 10px;border:1px solid #e2e8f0;border-radius:8px;
  font-size:12px;outline:none;
}
.unav-user-login input:focus{border-color:#006D40;}
.unav-user-login button{
  padding:6px 14px;border:none;border-radius:8px;
  background:#006D40;color:#fff;font-size:12px;font-weight:600;cursor:pointer;
}

/* 导航栏下方留白 */
.unav-spacer{height:64px;}

/* 隐藏旧导航元素 */
#navbar{display:none!important;}
#mobileMenu{display:none!important;}
`;
  document.head.appendChild(css);

  /* 确保 Material Symbols 字体已加载 */
  if (!document.querySelector('link[href*="Material+Symbols+Outlined"]')) {
    const link = document.createElement('link');
    link.rel = 'stylesheet';
    link.href = 'https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:wght,FILL@100..700,0..1&display=swap';
    document.head.appendChild(link);
  }

  /* HTML 注入 */
  const navHTML = `
<nav id="unified-nav">
  <div style="display:flex;align-items:center;max-width:1400px;width:100%;margin:0 auto;padding:0 20px;">
    <!-- Logo 左侧 -->
    <a href="home.html" style="display:flex;align-items:center;gap:10px;text-decoration:none;flex-shrink:0;margin-right:auto;">
      <div style="width:36px;height:36px;border-radius:12px;background:linear-gradient(135deg,#2DD375,#006D40);display:flex;align-items:center;justify-content:center;box-shadow:0 2px 8px rgba(45,211,117,0.3);">
        <span class="material-symbols-outlined" style="color:#fff;font-size:20px;font-variation-settings:'FILL' 1">eco</span>
      </div>
      <span style="font-size:15px;font-weight:800;color:#1e293b;letter-spacing:-0.3px;font-family:'Manrope',sans-serif;">智能冰箱健康饮食管理</span>
    </a>

    <!-- Desktop 居中 -->
    <div id="desktopNav" style="display:flex;align-items:center;gap:4px;position:absolute;left:50%;transform:translateX(-50%);">
      <div class="unav-group">
        <button class="unav-btn" data-group="HOME">
          <span class="material-symbols-outlined" style="font-size:18px">cottage</span>首页
          <span class="material-symbols-outlined" style="font-size:14px;opacity:.45;margin-left:-2px">expand_more</span>
        </button>
        <div class="unav-dropdown">
          <a href="home.html"><span class="material-symbols-outlined">cottage</span>首页</a>
          <a href="home.html#features"><span class="material-symbols-outlined">star</span>核心功能</a>
        </div>
      </div>
      <div class="unav-group">
        <button class="unav-btn" data-group="CORE">
          <span class="material-symbols-outlined" style="font-size:18px">apps</span>核心功能
          <span class="material-symbols-outlined" style="font-size:14px;opacity:.45;margin-left:-2px">expand_more</span>
        </button>
        <div class="unav-dropdown">
          <a href="fridge.html"><span class="material-symbols-outlined">kitchen</span>冰箱饮食健康管理</a>
          <a href="index.html"><span class="material-symbols-outlined">nutrition</span>食物营养分析</a>
          <a href="science.html"><span class="material-symbols-outlined">school</span>食物健康知识科普</a>
          <a href="comment.html"><span class="material-symbols-outlined">forum</span>用户留言板</a>
        </div>
      </div>
      <div class="unav-group">
        <button class="unav-btn" data-group="AGENT">
          <span class="material-symbols-outlined" style="font-size:18px">smart_toy</span>多智能体
          <span class="material-symbols-outlined" style="font-size:14px;opacity:.45;margin-left:-2px">expand_more</span>
        </button>
        <div class="unav-dropdown">
          <a href="agent-home.html"><span class="material-symbols-outlined">dashboard</span>智能体主页</a>
          <a href="analysis.html"><span class="material-symbols-outlined">psychology</span>AI分析</a>
          <a href="health_plan.html"><span class="material-symbols-outlined">monitoring</span>健康方案</a>
          <a href="shopping.html"><span class="material-symbols-outlined">shopping_cart</span>冰箱状态</a>
          <a href="community.html"><span class="material-symbols-outlined">group</span>社区食谱</a>
        </div>
      </div>
    </div>

    <!-- 右侧：冰箱状态 + 用户头像 -->
    <div style="display:flex;align-items:center;gap:10px;margin-left:auto;">
      <!-- 冰箱门状态 -->
      <div id="fridgeDoorBtn" class="unav-fridge-status" onclick="window.FFStore&&FFStore.toggleFridgeDoor()" title="冰箱门状态">
        <span class="material-symbols-outlined" id="fridgeDoorIcon" style="font-size:18px;font-variation-settings:'FILL' 1;transition:all .3s;color:#22c55e;">kitchen</span>
        <span id="fridgeDoorText" style="font-size:11px;font-weight:600;color:#22c55e;">门已关</span>
      </div>

      <!-- 用户头像 -->
      <div class="unav-user-group">
      <button class="unav-user-btn" id="navUserBtn" title="用户">
        <span class="material-symbols-outlined" style="font-size:20px;font-variation-settings:'FILL' 1;">person</span>
      </button>
      <div class="unav-user-dropdown" id="navUserDropdown">
        <div id="navUserLoggedIn" style="display:none;">
          <div style="display:flex;align-items:center;gap:12px;margin-bottom:12px;">
            <div class="unav-user-avatar"><span class="material-symbols-outlined" style="font-size:22px;font-variation-settings:'FILL' 1;">person</span></div>
            <div>
              <div class="unav-user-name" id="navUserName">—</div>
              <div class="unav-user-meta" id="navUserMeta">—</div>
            </div>
          </div>
          <div id="navUserNeeds" style="display:flex;flex-wrap:wrap;gap:4px;margin-bottom:12px;"></div>
          <div style="border-top:1px solid #f1f5f9;padding-top:8px;display:flex;flex-direction:column;gap:2px;">
            <button class="unav-user-action" onclick="window._openEditUser()">
              <span class="material-symbols-outlined" style="font-size:16px;">edit</span>编辑信息
            </button>
            <button class="unav-user-action" onclick="window._openAIProfile()">
              <span class="material-symbols-outlined" style="font-size:16px;">tune</span>管理 AI 画像
            </button>
            <button class="unav-user-action" onclick="window._navUserLogout()" style="color:#dc2626;">
              <span class="material-symbols-outlined" style="font-size:16px;">logout</span>退出登录
            </button>
          </div>
        </div>
        <div id="navUserLogin">
          <div style="display:flex;align-items:center;gap:8px;margin-bottom:10px;">
            <div class="unav-user-avatar" style="width:32px;height:32px;"><span class="material-symbols-outlined" style="font-size:18px;font-variation-settings:'FILL' 1;">person</span></div>
            <span style="font-size:13px;font-weight:600;color:#475569;">登录用户</span>
          </div>
          <p style="font-size:11px;color:#94a3b8;margin:0 0 8px;">输入姓名加载已有信息</p>
          <div class="unav-user-login" style="display:flex;gap:6px;">
            <input id="navUserNameInput" placeholder="请输入姓名" />
            <button onclick="window._navUserLoad()">加载</button>
          </div>
          <p id="navUserLoginMsg" style="font-size:11px;color:#dc2626;margin:4px 0 0;display:none;"></p>
        </div>
      </div>
    </div>
    </div>

    <!-- Hamburger -->
    <button id="navHamburger" aria-label="菜单">
      <span></span><span></span><span></span>
    </button>
  </div>
</nav>

<!-- 移动端侧滑菜单 -->
<div id="mobileNavMenu">
  <div id="mobileNavOverlay"></div>
  <div id="mobileNavPanel">
    <div style="padding-top:72px;">
      <div class="mnav-section">首页</div>
      <a href="home.html" class="mnav-link"><span class="material-symbols-outlined">cottage</span>首页</a>

      <div class="mnav-section" style="margin-top:8px">核心功能</div>
      <a href="fridge.html" class="mnav-link"><span class="material-symbols-outlined">kitchen</span>冰箱饮食健康管理</a>
      <a href="index.html" class="mnav-link"><span class="material-symbols-outlined">nutrition</span>食物营养分析</a>
      <a href="science.html" class="mnav-link"><span class="material-symbols-outlined">school</span>食物健康知识科普</a>
      <a href="comment.html" class="mnav-link"><span class="material-symbols-outlined">forum</span>用户留言板</a>

      <div class="mnav-section" style="margin-top:8px">多智能体</div>
      <a href="agent-home.html" class="mnav-link"><span class="material-symbols-outlined">dashboard</span>智能体主页</a>
      <a href="analysis.html" class="mnav-link"><span class="material-symbols-outlined">psychology</span>AI分析</a>
      <a href="health_plan.html" class="mnav-link"><span class="material-symbols-outlined">monitoring</span>健康方案</a>
      <a href="shopping.html" class="mnav-link"><span class="material-symbols-outlined">shopping_cart</span>冰箱状态</a>
      <a href="community.html" class="mnav-link"><span class="material-symbols-outlined">group</span>社区食谱</a>
    </div>
  </div>
</div>
`;

  /* 插入到 body 最前面 */
  const wrapper = document.createElement('div');
  wrapper.innerHTML = navHTML;
  while (wrapper.firstChild) document.body.insertBefore(wrapper.firstChild, document.body.firstChild);

  /* 隐藏旧侧边栏和底部导航（多智能体页面） */
  document.querySelectorAll('aside').forEach(aside => {
    /* 只隐藏导航侧边栏（含"家庭健康中心"），不影响页面内容用的 aside */
    if (aside.textContent.includes('家庭健康中心') || aside.classList.contains('hidden')) {
      if (aside.querySelector('nav')) aside.style.display = 'none';
    }
  });
  /* 隐藏多智能体页面原有的底部移动导航 */
  document.querySelectorAll('nav.md\\:hidden, nav[class*="md:hidden"]').forEach(n => {
    if (n.querySelector('.material-symbols-outlined')) n.style.display = 'none';
  });
  /* 隐藏多智能体页面原有的顶部 header */
  document.querySelectorAll('header').forEach(h => {
    if (h.textContent.includes('FlavorFit') || h.textContent.includes('养老营养')) h.style.display = 'none';
  });

  /* 修正 main 的左边距（原来为侧边栏留的） */
  document.querySelectorAll('main').forEach(m => {
    m.classList.remove('lg:ml-60');
    /* 确保有顶部留白 */
    if (!m.classList.contains('mt-16') && !m.style.marginTop) {
      m.style.marginTop = '64px';
    }
  });

  /* 交互逻辑 */

  /* 滚动阴影 */
  const nav = document.getElementById('unified-nav');
  window.addEventListener('scroll', () => {
    if (nav) nav.classList.toggle('scrolled', window.scrollY > 10);
  }, { passive: true });

  /* 当前页高亮 */
  const page = location.pathname.split('/').pop() || 'home.html';
  const groups = {
    HOME:  ['home.html'],
    CORE:  ['fridge.html', 'index.html', 'science.html', 'comment.html', 'nutrition-report.html', 'clear-storage.html'],
    AGENT: ['agent-home.html', 'health_plan.html', 'shopping.html', 'community.html', 'analysis.html', 'flavorfit.html'],
  };
  document.querySelectorAll('.unav-btn').forEach(btn => {
    const g = btn.dataset.group;
    if (g && groups[g] && groups[g].includes(page)) btn.classList.add('active');
  });
  document.querySelectorAll('.unav-dropdown a, .mnav-link').forEach(a => {
    const href = (a.getAttribute('href') || '').split('#')[0];
    if (href === page) a.classList.add('unav-current');
  });

  /* 移动端汉堡菜单 */
  const hamburger = document.getElementById('navHamburger');
  const mobileMenu = document.getElementById('mobileNavMenu');
  const mobileOverlay = document.getElementById('mobileNavOverlay');
  let mobileOpen = false;

  function toggleMobile(open) {
    mobileOpen = open;
    hamburger.classList.toggle('open', open);
    mobileMenu.classList.toggle('open', open);
    document.body.style.overflow = open ? 'hidden' : '';
  }

  if (hamburger) hamburger.addEventListener('click', () => toggleMobile(!mobileOpen));
  if (mobileOverlay) mobileOverlay.addEventListener('click', () => toggleMobile(false));

  /* 页脚用户面板 + AI 画像管理 */

  const footerPanelCSS = document.createElement('style');
  footerPanelCSS.textContent = `
/* AI 画像弹窗 */
.aip-overlay{
  position:fixed;inset:0;z-index:2000;
  background:rgba(0,0,0,0.45);backdrop-filter:blur(4px);
  display:none;align-items:center;justify-content:center;
  opacity:0;transition:opacity .25s;
}
.aip-overlay.open{display:flex;opacity:1;}
.aip-modal{
  background:#fff;border-radius:20px;width:92%;max-width:720px;max-height:85vh;
  overflow:hidden;display:flex;flex-direction:column;
  box-shadow:0 24px 80px rgba(0,0,0,0.18);
  transform:translateY(20px);transition:transform .3s cubic-bezier(.4,0,.2,1);
}
.aip-overlay.open .aip-modal{transform:translateY(0);}
.aip-header{
  display:flex;align-items:center;justify-content:space-between;
  padding:20px 24px 16px;border-bottom:1px solid #f1f5f9;
}
.aip-header h3{font-size:18px;font-weight:700;color:#1e293b;margin:0;}
.aip-header .aip-sessions{font-size:12px;color:#94a3b8;font-weight:500;}
.aip-close{
  width:32px;height:32px;border-radius:8px;border:none;background:#f1f5f9;
  display:flex;align-items:center;justify-content:center;cursor:pointer;
  transition:background .15s;
}
.aip-close:hover{background:#e2e8f0;}
.aip-body{padding:20px 24px;overflow-y:auto;flex:1;}
.aip-section{margin-bottom:20px;}
.aip-section-title{
  font-size:12px;font-weight:700;text-transform:uppercase;letter-spacing:.08em;
  color:#94a3b8;margin-bottom:8px;display:flex;align-items:center;gap:6px;
}
.aip-section-title .material-symbols-outlined{font-size:16px;}
.aip-tag-list{display:flex;flex-wrap:wrap;gap:6px;}
.aip-tag{
  display:inline-flex;align-items:center;gap:4px;
  font-size:12px;font-weight:500;padding:4px 10px 4px 12px;
  border-radius:8px;transition:all .15s;
}
.aip-tag-x{
  width:16px;height:16px;border-radius:4px;border:none;
  background:rgba(0,0,0,0.08);color:inherit;font-size:12px;
  cursor:pointer;display:flex;align-items:center;justify-content:center;
  transition:background .15s;line-height:1;
}
.aip-tag-x:hover{background:rgba(220,38,38,0.2);color:#dc2626;}
.aip-tag.green{background:#f0fdf4;color:#15803d;}
.aip-tag.red{background:#fef2f2;color:#dc2626;}
.aip-tag.gray{background:#f8fafc;color:#475569;}
.aip-tag.blue{background:#eff6ff;color:#2563eb;}
.aip-tag.amber{background:#fffbeb;color:#b45309;}
.aip-add-row{display:flex;gap:6px;margin-top:8px;}
.aip-add-row input{
  flex:1;padding:5px 10px;border:1px solid #e2e8f0;border-radius:8px;
  font-size:12px;outline:none;
}
.aip-add-row input:focus{border-color:#006D40;}
.aip-add-row button{
  padding:5px 12px;border:none;border-radius:8px;
  background:#006D40;color:#fff;font-size:12px;font-weight:600;cursor:pointer;
}
.aip-budget-btns{display:flex;gap:6px;flex-wrap:wrap;}
.aip-budget-btn{
  padding:5px 14px;border:1px solid #e2e8f0;border-radius:8px;
  font-size:12px;font-weight:500;background:#fff;color:#475569;cursor:pointer;
  transition:all .15s;
}
.aip-budget-btn:hover{border-color:#006D40;color:#006D40;}
.aip-budget-btn.active{background:#006D40;color:#fff;border-color:#006D40;}

/* 用户信息编辑弹窗 */
.fue-overlay{
  position:fixed;inset:0;z-index:2000;
  background:rgba(0,0,0,0.45);backdrop-filter:blur(4px);
  display:none;align-items:center;justify-content:center;
  opacity:0;transition:opacity .25s;
}
.fue-overlay.open{display:flex;opacity:1;}
.fue-modal{
  background:#fff;border-radius:20px;width:92%;max-width:480px;
  box-shadow:0 24px 80px rgba(0,0,0,0.18);
  transform:translateY(20px);transition:transform .3s cubic-bezier(.4,0,.2,1);
}
.fue-overlay.open .fue-modal{transform:translateY(0);}
.fue-header{
  display:flex;align-items:center;justify-content:space-between;
  padding:20px 24px 16px;border-bottom:1px solid #f1f5f9;
}
.fue-header h3{font-size:18px;font-weight:700;color:#1e293b;margin:0;}
.fue-body{padding:20px 24px 24px;}
.fue-row{margin-bottom:14px;}
.fue-row label{display:block;font-size:12px;font-weight:600;color:#64748b;margin-bottom:4px;}
.fue-row input,.fue-row select{
  width:100%;padding:8px 12px;border:1px solid #e2e8f0;border-radius:10px;
  font-size:13px;outline:none;transition:border-color .2s;box-sizing:border-box;
}
.fue-row input:focus,.fue-row select:focus{border-color:#006D40;}
.fue-row-2{display:grid;grid-template-columns:1fr 1fr;gap:12px;}
.fue-save{
  width:100%;padding:10px;border:none;border-radius:10px;
  background:#006D40;color:#fff;font-size:14px;font-weight:600;
  cursor:pointer;transition:background .2s;margin-top:4px;
}
.fue-save:hover{background:#004d2d;}
.fue-msg{font-size:12px;margin-top:8px;text-align:center;}

@media(max-width:768px){
  .aip-modal{width:96%;max-height:90vh;border-radius:16px;}
  .fue-modal{width:96%;}
  .unav-user-dropdown{right:-40px;min-width:260px;}
}
`;
  document.head.appendChild(footerPanelCSS);

  const API = '';

  /* 导航栏用户面板初始化 */
  function initNavUserPanel() {
    const btn = document.getElementById('navUserBtn');
    const dropdown = document.getElementById('navUserDropdown');
    if (!btn || !dropdown) return;

    /* 点击头像切换下拉框 */
    btn.addEventListener('click', function(e) {
      e.stopPropagation();
      dropdown.classList.toggle('open');
    });

    /* 点击下拉框内部不关闭（允许打字） */
    dropdown.addEventListener('click', function(e) {
      e.stopPropagation();
    });

    /* 点击页面其他地方关闭 */
    document.addEventListener('click', function() {
      dropdown.classList.remove('open');
    });

    /* 跨页保持登录：通过 token 验证当前用户 */
    const _authToken = localStorage.getItem('auth_token');
    if (_authToken) {
      fetch(`${API}/api/auth/me`, { headers: { 'Authorization': 'Bearer ' + _authToken } })
        .then(r => r.json())
        .then(data => {
          if (data.ok && data.user) _navUserShow(data.user);
        })
        .catch(() => {});
    }
  }

  /* 显示用户信息到导航栏下拉 */
  function _navUserShow(u) {
    const el = document.getElementById('navUserLoggedIn');
    const loginEl = document.getElementById('navUserLogin');
    if (!el || !loginEl) return;

    document.getElementById('navUserName').textContent = u.name;
    const bmi = u.height ? (u.weight / ((u.height/100)**2)).toFixed(1) : '—';
    document.getElementById('navUserMeta').innerHTML =
      `${u.gender||''}  ${u.age||''}岁  ${u.height||''}cm/${u.weight||''}kg  BMI ${bmi}` +
      (u.email ? `<br>${u.email}` : '');

    const needsEl = document.getElementById('navUserNeeds');
    needsEl.innerHTML = '';
    (u.personalized_needs || []).forEach(n => {
      if (!n) return;
      const tag = document.createElement('span');
      tag.className = 'unav-user-tag';
      tag.textContent = n;
      needsEl.appendChild(tag);
    });

    /* 头像按钮显示已登录状态 */
    const btn = document.getElementById('navUserBtn');
    if (btn) { btn.style.borderColor = '#006D40'; btn.style.background = '#f0fdf4'; btn.style.color = '#006D40'; }

    /* 同步更新全局姓氏头像 */
    var _sn = (u.name || '?')[0];
    document.querySelectorAll('._auto_surname').forEach(function(el) { el.textContent = _sn; });
    ['agentUserAvatar', 'headerUserAvatar'].forEach(function(id) {
      var el = document.getElementById(id);
      if (el) el.textContent = _sn;
    });

    loginEl.style.display = 'none';
    el.style.display = 'block';
    window._currentFooterUser = u;

    /* 保存到 sessionStorage（本次浏览器会话内跨页保持） */
    const sessionInfo = { name:u.name, age:u.age, gender:u.gender,
                          height:u.height, weight:u.weight, email:u.email,
                          personalized_needs:u.personalized_needs||[] };
    sessionStorage.setItem('food_ai_session_user', JSON.stringify(sessionInfo));
    /* 同步到 localStorage（供其他功能模块读取用户数据） */
    localStorage.setItem('food_ai_user_info', JSON.stringify(sessionInfo));
    if (u.id) localStorage.setItem('food_ai_user_db_id', u.id);
    if (u.email) sessionStorage.setItem('food_ai_user_email', u.email);
  }

  /* 退出登录 */
  window._navUserLogout = function() {
    /* 调用后端注销 */
    const token = localStorage.getItem('auth_token');
    if (token) {
      fetch(`${API}/api/auth/logout`, { method: 'POST', headers: { 'Authorization': 'Bearer ' + token } }).catch(() => {});
    }
    /* 清除所有会话和本地存储 */
    localStorage.removeItem('auth_token');
    sessionStorage.removeItem('food_ai_session_user');
    sessionStorage.removeItem('food_ai_user_email');
    localStorage.removeItem('food_ai_user_info');
    localStorage.removeItem('food_ai_user_db_id');
    window._currentFooterUser = null;
    /* 跳转登录页 */
    location.href = 'login.html';
  };

  /* 手动加载 */
  window._navUserLoad = async function() {
    const input = document.getElementById('navUserNameInput');
    const msg = document.getElementById('navUserLoginMsg');
    const name = (input?.value || '').trim();
    if (!name) return;
    msg.style.display = 'none';
    try {
      const res = await fetch(`${API}/api/users/match?name=${encodeURIComponent(name)}`);
      const data = await res.json();
      if (data.found && data.user) {
        _navUserShow(data.user);
      } else {
        msg.textContent = '未找到该用户，请先在首页录入信息';
        msg.style.display = 'block';
      }
    } catch(e) {
      msg.textContent = '后端未启动，无法查询';
      msg.style.display = 'block';
    }
  };

  /* 用户信息编辑弹窗 */

  const editDiv = document.createElement('div');
  editDiv.innerHTML = `
  <div class="fue-overlay" id="fueOverlay">
    <div class="fue-modal">
      <div class="fue-header">
        <h3>编辑用户信息</h3>
        <button class="aip-close" onclick="window._closeEditUser()">
          <span class="material-symbols-outlined" style="font-size:18px;">close</span>
        </button>
      </div>
      <div class="fue-body">
        <div class="fue-row">
          <label>姓名</label>
          <input id="fueName" type="text" />
        </div>
        <div class="fue-row-2">
          <div class="fue-row">
            <label>年龄</label>
            <input id="fueAge" type="number" min="1" max="120" />
          </div>
          <div class="fue-row">
            <label>性别</label>
            <select id="fueGender"><option value="男">男</option><option value="女">女</option><option value="其他">其他</option></select>
          </div>
        </div>
        <div class="fue-row-2">
          <div class="fue-row">
            <label>身高 (cm)</label>
            <input id="fueHeight" type="number" step="0.1" />
          </div>
          <div class="fue-row">
            <label>体重 (kg)</label>
            <input id="fueWeight" type="number" step="0.1" />
          </div>
        </div>
        <div class="fue-row">
          <label>邮箱</label>
          <input id="fueEmail" type="email" />
        </div>
        <div class="fue-row">
          <label>个性化需求（逗号分隔）</label>
          <input id="fueNeeds" type="text" placeholder="如：减脂, 控糖, 低盐" />
        </div>
        <button class="fue-save" onclick="window._saveEditUser()">保存修改</button>
        <div class="fue-msg" id="fueMsg"></div>
      </div>
    </div>
  </div>`;
  document.body.appendChild(editDiv);

  /* 打开编辑弹窗 */
  window._openEditUser = function() {
    const u = window._currentFooterUser;
    if (!u) return;
    document.getElementById('fueName').value = u.name || '';
    document.getElementById('fueAge').value = u.age || '';
    document.getElementById('fueGender').value = u.gender || '其他';
    document.getElementById('fueHeight').value = u.height || '';
    document.getElementById('fueWeight').value = u.weight || '';
    document.getElementById('fueEmail').value = u.email || '';
    document.getElementById('fueNeeds').value = (u.personalized_needs || []).join(', ');
    document.getElementById('fueMsg').textContent = '';
    document.getElementById('fueOverlay').classList.add('open');
    document.body.style.overflow = 'hidden';
  };

  /* 关闭编辑弹窗 */
  window._closeEditUser = function() {
    document.getElementById('fueOverlay').classList.remove('open');
    document.body.style.overflow = '';
  };

  document.getElementById('fueOverlay')?.addEventListener('click', function(e) {
    if (e.target === this) window._closeEditUser();
  });

  /* 保存编辑 */
  window._saveEditUser = async function() {
    const msgEl = document.getElementById('fueMsg');
    const name = document.getElementById('fueName').value.trim();
    const age = parseInt(document.getElementById('fueAge').value, 10);
    const gender = document.getElementById('fueGender').value;
    const height = parseFloat(document.getElementById('fueHeight').value);
    const weight = parseFloat(document.getElementById('fueWeight').value);
    const email = document.getElementById('fueEmail').value.trim();
    const needs = document.getElementById('fueNeeds').value.trim().split(',').map(s=>s.trim()).filter(Boolean);

    if (!name || isNaN(age) || isNaN(height) || isNaN(weight)) {
      msgEl.textContent = '请填写完整信息';
      msgEl.style.color = '#dc2626';
      return;
    }

    const payload = { name, age, gender, height, weight, email, personalized_needs: needs };

    try {
      const res = await fetch(`${API}/api/users`, {
        method: 'POST',
        headers: {'Content-Type':'application/json'},
        body: JSON.stringify(payload)
      });
      const data = await res.json();
      if (data.ok && data.user) {
        /* 更新页脚面板 */
        _navUserShow(data.user);
        /* 同步 localStorage */
        const info = { name, age, gender, height, weight, personalized_needs: needs };
        localStorage.setItem('food_ai_user_info', JSON.stringify(info));
        localStorage.setItem('food_ai_user_db_id', data.user.id);
        if (email) sessionStorage.setItem('food_ai_user_email', email);
        /* 同步首页表单（如果在首页） */
        _syncHomeForm(data.user);
        msgEl.textContent = '已保存';
        msgEl.style.color = '#15803d';
        setTimeout(() => window._closeEditUser(), 600);
      }
    } catch(e) {
      msgEl.textContent = '后端未启动，无法保存';
      msgEl.style.color = '#dc2626';
    }
  };

  /* 同步首页表单字段（如果当前在首页） */
  function _syncHomeForm(u) {
    const el = document.getElementById('username');
    if (!el) return; /* 不在首页 */
    el.value = u.name || '';
    const ageEl = document.getElementById('age'); if (ageEl) ageEl.value = u.age || '';
    const genderEl = document.getElementById('gender'); if (genderEl) genderEl.value = u.gender || '其他';
    const heightEl = document.getElementById('height'); if (heightEl) heightEl.value = u.height || '';
    const weightEl = document.getElementById('weight'); if (weightEl) weightEl.value = u.weight || '';
    const needsEl = document.getElementById('needs'); if (needsEl) needsEl.value = (u.personalized_needs||[]).join(', ');
    const emailEl = document.getElementById('email'); if (emailEl) emailEl.value = u.email || '';
  }

  /* 监听首页保存事件，同步刷新页脚面板 */
  window._fupRefresh = function(userData) {
    if (userData) { _navUserShow(userData); return; }
  };

  window.addEventListener('userInfoSaved', function(e) {
    if (e.detail) _navUserShow(e.detail);
  });

  /* AI 画像弹窗 */

  /* 注入弹窗 DOM */
  const modalDiv = document.createElement('div');
  modalDiv.innerHTML = `
  <div class="aip-overlay" id="aipOverlay">
    <div class="aip-modal">
      <div class="aip-header">
        <div>
          <h3>AI 画像管理</h3>
          <span class="aip-sessions" id="aipSessions"></span>
        </div>
        <button class="aip-close" onclick="window._closeAIProfile()">
          <span class="material-symbols-outlined" style="font-size:18px;">close</span>
        </button>
      </div>
      <div class="aip-body" id="aipBody">
        <p style="color:#94a3b8;font-size:13px;">加载中...</p>
      </div>
    </div>
  </div>`;
  document.body.appendChild(modalDiv);

  /* 打开弹窗 */
  window._openAIProfile = async function() {
    const overlay = document.getElementById('aipOverlay');
    overlay.classList.add('open');
    document.body.style.overflow = 'hidden';
    await _aipLoadData();
  };

  /* 关闭弹窗 */
  window._closeAIProfile = function() {
    document.getElementById('aipOverlay').classList.remove('open');
    document.body.style.overflow = '';
  };

  /* 点击遮罩关闭 */
  document.getElementById('aipOverlay')?.addEventListener('click', function(e) {
    if (e.target === this) window._closeAIProfile();
  });

  /* 加载画像数据 */
  async function _aipLoadData() {
    const body = document.getElementById('aipBody');
    const sessionsEl = document.getElementById('aipSessions');
    try {
      const res = await fetch(`${API}/api/habits`);
      const data = await res.json();
      if (!data || !data.dietary) {
        body.innerHTML = '<p style="color:#94a3b8;">暂无 AI 画像数据（需先使用多智能体对话）</p>';
        return;
      }
      sessionsEl.textContent = `累计 ${data.sessions || 0} 次会话`;
      _aipRender(data);
    } catch(e) {
      body.innerHTML = '<p style="color:#dc2626;font-size:13px;">无法连接后端，请确保已启动 API 服务</p>';
    }
  }

  /* 渲染画像内容 */
  function _aipRender(data) {
    const body = document.getElementById('aipBody');
    const d = data.dietary || {};
    const lang = data.language || {};
    const budgetOptions = ['经济实惠','适中','品质优先'];

    body.innerHTML = `
      <div class="aip-section">
        <div class="aip-section-title">
          <span class="material-symbols-outlined" style="color:#15803d;">favorite</span>喜欢的食材/菜式
        </div>
        <div class="aip-tag-list" id="aipLikes"></div>
        <div class="aip-add-row">
          <input id="aipAddLike" placeholder="添加喜欢的食材..." />
          <button onclick="window._aipAdd('dietary','likes','aipAddLike')">添加</button>
        </div>
      </div>
      <div class="aip-section">
        <div class="aip-section-title">
          <span class="material-symbols-outlined" style="color:#dc2626;">block</span>饮食禁忌
        </div>
        <div class="aip-tag-list" id="aipRestrictions"></div>
        <div class="aip-add-row">
          <input id="aipAddRestriction" placeholder="添加禁忌..." />
          <button onclick="window._aipAdd('dietary','restrictions','aipAddRestriction')">添加</button>
        </div>
      </div>
      <div class="aip-section">
        <div class="aip-section-title">
          <span class="material-symbols-outlined" style="color:#475569;">thumb_down</span>不喜欢
        </div>
        <div class="aip-tag-list" id="aipDislikes"></div>
        <div class="aip-add-row">
          <input id="aipAddDislike" placeholder="添加不喜欢的..." />
          <button onclick="window._aipAdd('dietary','dislikes','aipAddDislike')">添加</button>
        </div>
      </div>
      <div class="aip-section">
        <div class="aip-section-title">
          <span class="material-symbols-outlined" style="color:#b45309;">payments</span>预算倾向
        </div>
        <div class="aip-budget-btns" id="aipBudget"></div>
      </div>
      <div class="aip-section">
        <div class="aip-section-title">
          <span class="material-symbols-outlined" style="color:#2563eb;">chat</span>语言偏好
        </div>
        <div class="aip-tag-list" id="aipLangNotes"></div>
        <div class="aip-add-row">
          <input id="aipAddLang" placeholder="添加语言偏好..." />
          <button onclick="window._aipAdd('language','notes','aipAddLang')">添加</button>
        </div>
      </div>
    `;

    /* 渲染标签 */
    _aipRenderTags('aipLikes', d.likes || [], 'green', 'dietary', 'likes');
    _aipRenderTags('aipRestrictions', d.restrictions || [], 'red', 'dietary', 'restrictions');
    _aipRenderTags('aipDislikes', d.dislikes || [], 'gray', 'dietary', 'dislikes');
    _aipRenderTags('aipLangNotes', lang.notes || [], 'blue', 'language', 'notes');

    /* 渲染预算按钮 */
    const budgetEl = document.getElementById('aipBudget');
    budgetOptions.forEach(opt => {
      const btn = document.createElement('button');
      btn.className = 'aip-budget-btn' + (d.budget_preference === opt ? ' active' : '');
      btn.textContent = opt;
      btn.onclick = () => _aipSetBudget(opt);
      budgetEl.appendChild(btn);
    });
  }

  function _aipRenderTags(containerId, items, colorClass, section, field) {
    const el = document.getElementById(containerId);
    if (!el) return;
    el.innerHTML = '';
    items.forEach(item => {
      const tag = document.createElement('span');
      tag.className = `aip-tag ${colorClass}`;
      tag.innerHTML = `${_escHtml(item)}<button class="aip-tag-x" title="删除">&times;</button>`;
      tag.querySelector('.aip-tag-x').onclick = () => _aipRemove(section, field, item);
      el.appendChild(tag);
    });
    if (items.length === 0) {
      el.innerHTML = '<span style="font-size:12px;color:#cbd5e1;">暂无</span>';
    }
  }

  function _escHtml(s) {
    const d = document.createElement('div');
    d.textContent = s;
    return d.innerHTML;
  }

  /* 删除标签 */
  window._aipRemove = async function(section, field, value) {
    try {
      await fetch(`${API}/api/habits`, {
        method: 'PATCH',
        headers: {'Content-Type':'application/json'},
        body: JSON.stringify({ section, field, action:'remove', value })
      });
      await _aipLoadData();
    } catch(e) {}
  };

  /* 添加标签 */
  window._aipAdd = async function(section, field, inputId) {
    const input = document.getElementById(inputId);
    const value = (input?.value || '').trim();
    if (!value) return;
    try {
      await fetch(`${API}/api/habits`, {
        method: 'PATCH',
        headers: {'Content-Type':'application/json'},
        body: JSON.stringify({ section, field, action:'add', value })
      });
      input.value = '';
      await _aipLoadData();
    } catch(e) {}
  };

  /* 设置预算 */
  async function _aipSetBudget(value) {
    try {
      await fetch(`${API}/api/habits`, {
        method: 'PATCH',
        headers: {'Content-Type':'application/json'},
        body: JSON.stringify({ section:'dietary', field:'budget_preference', action:'add', value })
      });
      await _aipLoadData();
    } catch(e) {}
  }

  /* 加载全局状态 + 语音助手脚本 */

  function loadScript(src, cb) {
    const s = document.createElement('script');
    s.src = src;
    s.onload = cb || null;
    s.onerror = () => console.warn('[nav] Failed to load:', src);
    document.head.appendChild(s);
  }

  /* 解析脚本路径：兼容扁平目录和子目录两种结构 */
  function resolveScriptPath(filename) {
    /* 检查 nav.js 自身的 src 来推断基础路径 */
    const navScript = document.querySelector('script[src*="nav.js"]');
    if (navScript) {
      const src = navScript.getAttribute('src');
      const base = src.substring(0, src.lastIndexOf('/') + 1);
      /* 如果 nav.js 在 static/js/ 下，其他脚本也在同级 */
      if (base.includes('static/js/')) {
        return base + filename;
      }
      /* 如果 nav.js 在根目录 */
      return (base || '') + filename;
    }
    return filename;
  }

  /* 初始化冰箱门状态指示器 */
  /* 冰箱门状态全屏提示弹窗 */
  let _fridgeToastEl = null;
  let _fridgeToastTimer = null;

  function _showFridgeDoorToast(isOpen) {
    if (!_fridgeToastEl) {
      _fridgeToastEl = document.createElement('div');
      _fridgeToastEl.id = 'fridgeDoorToast';
      _fridgeToastEl.style.cssText = `
        position:fixed;top:0;left:0;right:0;bottom:0;z-index:9999;
        display:flex;align-items:center;justify-content:center;
        pointer-events:none;opacity:1;transition:opacity 3s ease 2s;
      `;
      document.body.appendChild(_fridgeToastEl);
    }
    /* 清除上一次的定时器和动画 */
    if (_fridgeToastTimer) clearTimeout(_fridgeToastTimer);
    _fridgeToastEl.style.transition = 'none';
    _fridgeToastEl.style.opacity = '1';

    const color = isOpen ? '#ef4444' : '#22c55e';
    const bgColor = isOpen ? 'rgba(254,242,242,0.95)' : 'rgba(240,253,244,0.95)';
    const icon = isOpen ? 'sensor_door' : 'kitchen';
    const label = isOpen ? '冰箱门已开' : '冰箱门已关';

    _fridgeToastEl.innerHTML = `
      <div style="
        background:${bgColor};backdrop-filter:blur(16px);
        border:2px solid ${color};border-radius:24px;
        padding:32px 48px;display:flex;align-items:center;gap:16px;
        box-shadow:0 20px 60px rgba(0,0,0,0.15);
      ">
        <span class="material-symbols-outlined" style="font-size:48px;color:${color};font-variation-settings:'FILL' 1;">${icon}</span>
        <div>
          <p style="font-family:'Manrope',sans-serif;font-size:28px;font-weight:800;color:${color};margin:0;">${label}</p>
          <p style="font-size:13px;color:#64748b;margin:4px 0 0;">${isOpen ? '请注意食材保鲜' : '食材安全保存中'}</p>
        </div>
      </div>
    `;

    /* 强制重排后启动淡出：前2秒保持，后3秒淡出 */
    void _fridgeToastEl.offsetHeight;
    _fridgeToastEl.style.transition = 'opacity 3s ease 2s';
    _fridgeToastEl.style.opacity = '0';

    _fridgeToastTimer = setTimeout(() => {
      if (_fridgeToastEl) _fridgeToastEl.innerHTML = '';
    }, 5500);
  }

  function initFridgeDoorIndicator() {
    if (!window.FFStore) return;
    const icon = document.getElementById('fridgeDoorIcon');
    const text = document.getElementById('fridgeDoorText');
    const wrap = document.getElementById('fridgeDoorBtn');
    if (!icon || !text || !wrap) return;

    function updateUI(isOpen) {
      if (isOpen) {
        icon.className = 'material-symbols-outlined door-open';
        icon.textContent = 'sensor_door';
        text.textContent = '门已开';
        text.style.color = '#ef4444';
        wrap.classList.add('door-open');
        wrap.classList.remove('door-closed');
      } else {
        icon.className = 'material-symbols-outlined door-closed';
        icon.textContent = 'kitchen';
        text.textContent = '门已关';
        text.style.color = '#22c55e';
        wrap.classList.remove('door-open');
        wrap.classList.add('door-closed');
      }
    }

    /* 初始化时只更新导航栏，不弹窗 */
    updateUI(FFStore.get('fridgeDoorStatus'));

    /* 状态变化时更新导航栏 + 弹窗 */
    FFStore.on('fridgeDoorStatus', (val) => {
      updateUI(val);
      _showFridgeDoorToast(val);
    });
  }


  /* 启动链 */
  function initAll() {
    initNavUserPanel();

    /* 加载 global-state.js → 初始化指示器 → 加载 voice-assistant.js */
    const gsPath = resolveScriptPath('global-state.js');
    loadScript(gsPath, () => {
      initFridgeDoorIndicator();

      /* 尝试启动 API 轮询（后端 fridge/status 端点就绪时自动生效） */
      if (window.FFStore) FFStore.startPolling(15000);

      /* 加载悬浮语音助手 + 视觉识别组件（延迟，不阻塞页面） */
      const vaPath = resolveScriptPath('voice-assistant.js');
      const vwPath = resolveScriptPath('vision-widget.js');
      setTimeout(() => { loadScript(vaPath); loadScript(vwPath); }, 300);
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initAll);
  } else {
    initAll();
  }

})();
