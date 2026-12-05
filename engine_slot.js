/* 老陈音乐工具 · 引擎内嵌页面注入脚本
   1) 保留 SakanaWidget 空接口（桌面宠物已迁移至启动器独立悬浮窗）。
   2) 为输入框恢复原生右键菜单（复制/剪切/粘贴/全选）——Wails v1 WebView2 默认拦截右键。 */
(function (root) {
  'use strict';

  /* ---------- SakanaWidget 空接口（保持引擎页面调用不报错） ---------- */
  var NOOP = function () { return this; };
  function SakanaWidget(opts) {
    this.opts = opts || {};
    this.domWrapper = null;
    this._dom = null;
    this._paused = false;
  }
  SakanaWidget.getCharacter = function () { return null; };
  SakanaWidget.registerCharacter = function () { return this; };
  SakanaWidget.prototype.mount = function () { return this; };
  SakanaWidget.prototype.unmount = NOOP;
  SakanaWidget.prototype.switchCharacter = NOOP;
  SakanaWidget.prototype.setCharacter = NOOP;
  SakanaWidget.prototype.pause = NOOP;
  SakanaWidget.prototype.play = NOOP;
  SakanaWidget.prototype.confirmRunning = NOOP;
  SakanaWidget.prototype.destroy = NOOP;
  root.SakanaWidget = SakanaWidget;
  if (typeof module !== 'undefined' && module.exports) module.exports = SakanaWidget;

  /* ---------- 输入框右键菜单 ---------- */
  function installContextMenu() {
    var doc = document;
    if (!doc || !doc.addEventListener) return;
    if (root.__lcCtxMenuInstalled) return;
    root.__lcCtxMenuInstalled = true;

    var MENU_ID = '__lc_ctx_menu__';
    var menu = null;
    var targetInput = null;
    var hidden = false;

    function isEditable(el) {
      if (!el) return false;
      var tag = (el.tagName || '').toLowerCase();
      if (tag === 'textarea') return true;
      if (tag === 'input') {
        var t = (el.type || 'text').toLowerCase();
        return ['text', 'search', 'url', 'tel', 'email', 'password', 'number'].indexOf(t) >= 0;
      }
      if (el.isContentEditable) return true;
      return false;
    }

    function ensureMenu() {
      if (menu) return menu;
      menu = doc.createElement('div');
      menu.id = MENU_ID;
      menu.setAttribute('style', [
        'position:fixed', 'z-index:2147483647', 'display:none',
        'min-width:132px', 'padding:4px 0', 'margin:0',
        'background:#ffffff', 'border:1px solid #d7dce5', 'border-radius:8px',
        'box-shadow:0 8px 24px rgba(15,23,42,.18)',
        'font:13px/1.5 -apple-system,"Segoe UI",Arial,sans-serif',
        'color:#1e293b', 'user-select:none'
      ].join(';'));
      var items = [
        { key: 'copy', label: '复制' },
        { key: 'cut', label: '剪切' },
        { key: 'paste', label: '粘贴' },
        { sep: true },
        { key: 'selectAll', label: '全选' }
      ];
      items.forEach(function (it) {
        if (it.sep) {
          var hr = doc.createElement('div');
          hr.setAttribute('style', 'height:1px;margin:4px 6px;background:#eef1f6');
          menu.appendChild(hr);
          return;
        }
        var row = doc.createElement('div');
        row.setAttribute('data-key', it.key);
        row.setAttribute('style', 'padding:6px 14px;cursor:pointer;white-space:nowrap');
        row.textContent = it.label;
        row.addEventListener('mouseenter', function () { row.style.background = '#f1f5f9'; });
        row.addEventListener('mouseleave', function () { row.style.background = 'transparent'; });
        row.addEventListener('mousedown', function (e) {
          e.preventDefault();
          e.stopPropagation();
          runAction(it.key);
          hideMenu();
        });
        menu.appendChild(row);
      });
      (doc.body || doc.documentElement).appendChild(menu);
      return menu;
    }

    function hideMenu() {
      if (menu) menu.style.display = 'none';
      targetInput = null;
    }

    function showMenu(x, y, input) {
      var m = ensureMenu();
      targetInput = input;
      m.style.display = 'block';
      var vw = root.innerWidth || 1024;
      var vh = root.innerHeight || 768;
      var mw = m.offsetWidth || 140;
      var mh = m.offsetHeight || 150;
      var left = Math.min(x, Math.max(0, vw - mw - 4));
      var top = Math.min(y, Math.max(0, vh - mh - 4));
      m.style.left = left + 'px';
      m.style.top = top + 'px';
    }

    function selectedText(input) {
      var s = input.selectionStart, e = input.selectionEnd;
      if (typeof s === 'number' && typeof e === 'number' && e > s) {
        return input.value.substring(s, e);
      }
      return '';
    }

    function writeClipboard(text) {
      if (root.navigator && root.navigator.clipboard && root.navigator.clipboard.writeText) {
        try { root.navigator.clipboard.writeText(text); return; } catch (e) {}
      }
      try {
        var ta = doc.createElement('textarea');
        ta.value = text;
        ta.setAttribute('style', 'position:fixed;opacity:0;left:-9999px');
        doc.body.appendChild(ta);
        ta.select();
        doc.execCommand('copy');
        doc.body.removeChild(ta);
      } catch (e) {}
    }

    function insertText(input, text) {
      input.focus();
      var s = input.selectionStart, e = input.selectionEnd;
      if (typeof s === 'number' && typeof e === 'number') {
        if (input.setRangeText) {
          input.setRangeText(text, s, e, 'end');
        } else {
          input.value = input.value.substring(0, s) + text + input.value.substring(e);
        }
        try { input.setSelectionRange(s + text.length, s + text.length); } catch (err) {}
      } else {
        input.value += text;
      }
      try {
        input.dispatchEvent(new Event('input', { bubbles: true }));
        input.dispatchEvent(new Event('change', { bubbles: true }));
      } catch (e) {}
    }

    function readClipboard(callback) {
      if (root.navigator && root.navigator.clipboard && root.navigator.clipboard.readText) {
        root.navigator.clipboard.readText().then(function (t) {
          callback(t || '');
        }).catch(function () {
          fallbackPaste(callback);
        });
      } else {
        fallbackPaste(callback);
      }
    }

    function fallbackPaste(callback) {
      /* 最后兜底：临时 textarea + execCommand('paste')（多数内核已禁用，失败则提示快捷键） */
      try {
        var ta = doc.createElement('textarea');
        ta.setAttribute('style', 'position:fixed;opacity:0;left:-9999px');
        doc.body.appendChild(ta);
        ta.focus();
        var ok = doc.execCommand('paste');
        doc.body.removeChild(ta);
        if (ok) { callback(ta.value || ''); return; }
      } catch (e) {}
      if (targetInput) {
        try { targetInput.focus(); } catch (e2) {}
      }
      showTip('请使用 Ctrl+V 粘贴');
    }

    function showTip(text) {
      var tip = doc.getElementById('__lc_ctx_tip__');
      if (!tip) {
        tip = doc.createElement('div');
        tip.id = '__lc_ctx_tip__';
        tip.setAttribute('style', [
          'position:fixed', 'z-index:2147483647', 'left:50%', 'bottom:32px',
          'transform:translateX(-50%)', 'padding:8px 16px', 'border-radius:20px',
          'background:rgba(15,23,42,.9)', 'color:#fff', 'font:13px/1.4 sans-serif',
          'pointer-events:none', 'opacity:0', 'transition:opacity .2s'
        ].join(';'));
        (doc.body || doc.documentElement).appendChild(tip);
      }
      tip.textContent = text;
      tip.style.opacity = '1';
      root.setTimeout(function () { tip.style.opacity = '0'; }, 1800);
    }

    function runAction(key) {
      var input = targetInput;
      if (!input) return;
      try { input.focus(); } catch (e) {}
      if (key === 'copy') {
        var txt = selectedText(input);
        if (txt) writeClipboard(txt);
      } else if (key === 'cut') {
        var t = selectedText(input);
        if (t) {
          writeClipboard(t);
          var s = input.selectionStart, e = input.selectionEnd;
          if (typeof s === 'number' && typeof e === 'number') {
            if (input.setRangeText) input.setRangeText('', s, e, 'start');
            else input.value = input.value.substring(0, s) + input.value.substring(e);
            try { input.dispatchEvent(new Event('input', { bubbles: true })); } catch (e3) {}
          }
        }
      } else if (key === 'paste') {
        readClipboard(function (text) { if (text) insertText(input, text); });
      } else if (key === 'selectAll') {
        try { input.select(); } catch (e4) {}
      }
    }

    doc.addEventListener('contextmenu', function (e) {
      var el = e.target;
      if (!isEditable(el)) { hideMenu(); return; }
      e.preventDefault();
      try { el.focus(); } catch (e5) {}
      showMenu(e.clientX, e.clientY, el);
    }, true);

    doc.addEventListener('mousedown', function (e) {
      if (menu && !menu.contains(e.target)) hideMenu();
    }, true);
    doc.addEventListener('scroll', hideMenu, true);
    root.addEventListener('blur', hideMenu);
    doc.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') hideMenu();
    }, true);
  }

  if (docReady()) installContextMenu();
  else root.addEventListener('DOMContentLoaded', installContextMenu);

  function docReady() {
    return document && (document.readyState === 'interactive' || document.readyState === 'complete');
  }
})(typeof globalThis !== 'undefined' ? globalThis : this);

/* ============================================================
   歌词舞台控制器 LyricStage
   让悬浮歌词可移动到任意位置、可调整大小、支持横版/竖版切换，
   歌词文字随舞台尺寸实时自适应。配置持久化到 localStorage。
   ============================================================ */
(function (root) {
  'use strict';
  if (root.__lcLyricStageInstalled) return;
  root.__lcLyricStageInstalled = true;

  var doc = document;
  var STORE_KEY = 'lc_lyric_stage_v1';
  var stage = null;          // 被控制的舞台元素（.aplayer-lrc 或 #karaoke-lyrics）
  var lyricBox = null;       // #karaoke-lyrics
  var toolbar = null;
  var resizeGrip = null;
  var styleTag = null;
  var cfg = loadCfg();
  var syncTimer = 0;
  var ro = null;

  function defaults() {
    return { enabled: false, left: null, top: null, width: 720, height: 150,
             vertical: false, fontScale: 1, grip: true };
  }
  function loadCfg() {
    try {
      var raw = root.localStorage && root.localStorage.getItem(STORE_KEY);
      if (raw) {
        var o = JSON.parse(raw);
        var d = defaults();
        for (var k in d) if (!(k in o)) o[k] = d[k];
        return o;
      }
    } catch (e) {}
    return defaults();
  }
  function saveCfg() {
    try { root.localStorage && root.localStorage.setItem(STORE_KEY, JSON.stringify(cfg)); } catch (e) {}
  }

  function injectStyle() {
    if (styleTag) return;
    styleTag = doc.createElement('style');
    styleTag.id = '__lc_lyric_stage_style__';
    styleTag.textContent = [
      '.__lc-stage-toolbar{position:fixed;z-index:2147483646;display:flex;gap:2px;align-items:center;',
      'padding:3px 5px;background:rgba(15,23,42,.82);border:1px solid rgba(255,255,255,.18);',
      'border-radius:8px;box-shadow:0 4px 14px rgba(0,0,0,.28);user-select:none;',
      'font:12px/1 -apple-system,"Segoe UI",Arial,sans-serif;color:#fff;cursor:default}',
      '.__lc-stage-toolbar .lc-btn{width:24px;height:22px;display:flex;align-items:center;justify-content:center;',
      'border-radius:5px;cursor:pointer;transition:background .12s}',
      '.__lc-stage-toolbar .lc-btn:hover{background:rgba(255,255,255,.2)}',
      '.__lc-stage-toolbar .lc-drag{padding:0 6px;cursor:move;opacity:.85;white-space:nowrap}',
      '.__lc-stage-grip{position:fixed;z-index:2147483646;width:18px;height:18px;cursor:nwse-resize;',
      'background:rgba(15,23,42,.82);border:1px solid rgba(255,255,255,.18);border-radius:4px;',
      'box-shadow:0 3px 10px rgba(0,0,0,.3)}',
      '.__lc-stage-grip::after{content:"";position:absolute;right:3px;bottom:3px;width:8px;height:8px;',
      'border-right:2px solid #fff;border-bottom:2px solid #fff;opacity:.8}',
      /* 竖版：整体文字竖排，词块竖排，分组横向依次排列 */
      '.lc-lyric-vertical .karaoke-lyrics,',
      '.lc-lyric-vertical .karaoke-lyrics-body,',
      '.lc-lyric-vertical .karaoke-orig,',
      '.lc-lyric-vertical .karaoke-roma,',
      '.lc-lyric-vertical .karaoke-trans,',
      '.lc-lyric-vertical .karaoke-word{writing-mode:vertical-rl !important;text-orientation:upright !important;}',
      '.lc-lyric-vertical .karaoke-lyrics-body{display:flex !important;flex-direction:row-reverse !important;',
      'align-items:stretch !important;justify-content:flex-start !important;gap:14px !important;overflow:hidden !important;}',
      '.lc-lyric-vertical .karaoke-group{flex-direction:row !important;writing-mode:vertical-rl !important;',
      'align-items:flex-start !important;margin:0 !important;height:auto !important;}',
      '.lc-lyric-vertical .karaoke-orig,.lc-lyric-vertical .karaoke-roma,.lc-lyric-vertical .karaoke-trans{',
      'white-space:nowrap !important;line-height:1.25 !important;}',
      '.lc-lyric-vertical .karaoke-word{margin-right:0 !important;margin-bottom:3px !important;}'
    ].join('\n');
    (doc.head || doc.documentElement).appendChild(styleTag);
  }

  function findStage() {
    var candidates = [
      doc.querySelector('.aplayer.aplayer-fixed .aplayer-lrc'),
      doc.querySelector('.aplayer-lrc'),
      doc.querySelector('#karaoke-lyrics')
    ];
    for (var i = 0; i < candidates.length; i++) {
      if (candidates[i]) return candidates[i];
    }
    return null;
  }

  function setFixed(el, left, top, width, height) {
    if (!el) return;
    var s = el.style;
    s.setProperty('position', 'fixed', 'important');
    s.setProperty('left', Math.round(left) + 'px', 'important');
    s.setProperty('top', Math.round(top) + 'px', 'important');
    s.setProperty('right', 'auto', 'important');
    s.setProperty('bottom', 'auto', 'important');
    s.setProperty('transform', 'none', 'important');
    s.setProperty('width', Math.round(width) + 'px', 'important');
    s.setProperty('height', Math.round(height) + 'px', 'important');
    s.setProperty('min-height', '0', 'important');
    s.setProperty('max-height', 'none', 'important');
    s.setProperty('margin', '0', 'important');
    s.setProperty('pointer-events', 'auto', 'important');
    s.setProperty('z-index', '10002', 'important');
  }
  function clearFixed(el) {
    if (!el) return;
    var s = el.style;
    ['position','left','top','right','bottom','transform','width','height',
     'min-height','max-height','margin','pointer-events','z-index'].forEach(function (p) {
      s.removeProperty(p);
    });
  }

  function applyCfg() {
    if (!stage) return;
    if (!cfg.enabled || cfg.left == null || cfg.top == null) {
      clearFixed(stage);
      doc.body.classList.remove('lc-lyric-vertical');
      if (lyricBox) lyricBox.style.removeProperty('--lyric-font-size');
      hideToolbar();
      return;
    }
    setFixed(stage, cfg.left, cfg.top, cfg.width, cfg.height);
    doc.body.classList.toggle('lc-lyric-vertical', !!cfg.vertical);
    updateFontSize();
    positionToolbar();
  }

  function baseFontSize() {
    var v = 24;
    try {
      var raw = doc.documentElement.style.getPropertyValue('--lyric-font-size');
      var n = parseFloat(raw);
      if (n > 0) v = n;
      else if (root.getComputedStyle) {
        n = parseFloat(root.getComputedStyle(doc.documentElement).getPropertyValue('--lyric-font-size'));
        if (n > 0) v = n;
      }
    } catch (e) {}
    return v;
  }

  /* 文字自适应：横版按宽度、竖版按高度决定字号，并限制在合理区间 */
  function updateFontSize() {
    if (!stage || !cfg.enabled) return;
    var w = cfg.width || stage.offsetWidth || 720;
    var h = cfg.height || stage.offsetHeight || 150;
    var base = baseFontSize() * (cfg.fontScale || 1);
    var size;
    if (cfg.vertical) {
      size = Math.min(h / 9, w / 1.6);
    } else {
      size = Math.min(w / 11, h / 2.1);
    }
    size = Math.max(13, Math.min(base * 1.6, size));
    if (lyricBox) {
      lyricBox.style.setProperty('--lyric-font-size', Math.round(size * 10) / 10 + 'px', 'important');
    }
  }

  function positionToolbar() {
    if (!toolbar || !stage || !cfg.enabled || cfg.left == null) return;
    toolbar.style.display = 'flex';
    toolbar.style.left = Math.round(cfg.left) + 'px';
    toolbar.style.top = Math.max(0, Math.round(cfg.top) - 30) + 'px';
    if (resizeGrip) {
      resizeGrip.style.display = 'block';
      resizeGrip.style.left = Math.round(cfg.left + cfg.width - 18) + 'px';
      resizeGrip.style.top = Math.round(cfg.top + cfg.height - 18) + 'px';
    }
  }
  function hideToolbar() {
    if (toolbar) toolbar.style.display = 'none';
    if (resizeGrip) resizeGrip.style.display = 'none';
  }

  function captureCurrentAsCfg() {
    /* 首次交互时，以当前舞台实际位置为起点，避免跳变 */
    if (!stage) return;
    if (cfg.left == null || cfg.top == null) {
      var r = stage.getBoundingClientRect();
      cfg.left = r.left; cfg.top = r.top;
      cfg.width = r.width || cfg.width;
      cfg.height = r.height || cfg.height;
      cfg.enabled = true;
    }
  }

  function makeDrag(handle, onMove, onEnd) {
    handle.addEventListener('mousedown', function (e) {
      if (e.button !== 0) return;
      e.preventDefault();
      e.stopPropagation();
      captureCurrentAsCfg();
      var sx = e.clientX, sy = e.clientY;
      var start = { left: cfg.left, top: cfg.top, width: cfg.width, height: cfg.height };
      function mm(ev) {
        onMove(ev.clientX - sx, ev.clientY - sy, start);
        ev.preventDefault();
      }
      function mu() {
        doc.removeEventListener('mousemove', mm, true);
        doc.removeEventListener('mouseup', mu, true);
        saveCfg();
        if (onEnd) onEnd();
      }
      doc.addEventListener('mousemove', mm, true);
      doc.addEventListener('mouseup', mu, true);
    }, true);
  }

  function buildToolbar() {
    if (toolbar) return;
    toolbar = doc.createElement('div');
    toolbar.className = '__lc-stage-toolbar';
    toolbar.setAttribute('style', 'display:none');

    var drag = doc.createElement('span');
    drag.className = 'lc-drag';
    drag.textContent = '⠿ 歌词';
    toolbar.appendChild(drag);
    makeDrag(drag, function (dx, dy, s) {
      cfg.left = s.left + dx;
      cfg.top = s.top + dy;
      applyCfg();
    });

    function btn(label, title, fn) {
      var b = doc.createElement('span');
      b.className = 'lc-btn';
      b.textContent = label;
      b.title = title;
      b.addEventListener('mousedown', function (e) { e.stopPropagation(); }, true);
      b.addEventListener('click', function (e) { e.stopPropagation(); fn(); });
      toolbar.appendChild(b);
      return b;
    }
    btn('\u21c5', '切换横版/竖版', function () {
      captureCurrentAsCfg();
      var oldW = cfg.width, oldH = cfg.height;
      cfg.vertical = !cfg.vertical;
      if (cfg.vertical) {
        /* 切到竖版：窄而高，高度取原宽度的一部分（避开屏幕边界） */
        var vh = root.innerHeight || 800;
        cfg.width = Math.max(150, Math.min(oldH, 260));
        cfg.height = Math.max(320, Math.min(oldW, Math.round(vh * 0.62)));
      } else {
        /* 切回横版：宽而矮 */
        var vw = root.innerWidth || 1280;
        cfg.width = Math.max(420, Math.min(oldH, Math.round(vw * 0.82)));
        cfg.height = Math.max(120, Math.min(oldW, 240));
      }
      saveCfg(); applyCfg();
    });
    btn('\uFF0B', '歌词放大', function () {
      cfg.fontScale = Math.min(2, (cfg.fontScale || 1) + 0.1);
      saveCfg(); updateFontSize();
    });
    btn('\u2212', '歌词缩小', function () {
      cfg.fontScale = Math.max(0.6, (cfg.fontScale || 1) - 0.1);
      saveCfg(); updateFontSize();
    });
    btn('\u21bb', '复位歌词框', function () {
      cfg.enabled = false; cfg.left = null; cfg.top = null;
      cfg.vertical = false; cfg.fontScale = 1;
      saveCfg(); applyCfg();
    });
    btn('\u2715', '收起工具条', function () { hideToolbar(); });

    (doc.body || doc.documentElement).appendChild(toolbar);

    resizeGrip = doc.createElement('div');
    resizeGrip.className = '__lc-stage-grip';
    resizeGrip.setAttribute('style', 'display:none');
    (doc.body || doc.documentElement).appendChild(resizeGrip);
    makeDrag(resizeGrip, function (dx, dy, s) {
      cfg.width = Math.max(220, s.width + dx);
      cfg.height = Math.max(80, s.height + dy);
      applyCfg();
    });
  }

  function syncPosition() {
    if (!stage) return;
    if (cfg.enabled && cfg.left != null) {
      positionToolbar();
    } else {
      hideToolbar();
    }
  }

  function init() {
    stage = findStage();
    if (!stage) return false;
    lyricBox = doc.querySelector('#karaoke-lyrics') || doc.querySelector('.karaoke-lyrics') || stage;
    injectStyle();
    buildToolbar();
    applyCfg();
    if (!syncTimer) syncTimer = root.setInterval(syncPosition, 400);
    if (!ro && root.ResizeObserver) {
      try {
        ro = new root.ResizeObserver(function () { if (cfg.enabled) updateFontSize(); });
        ro.observe(stage);
      } catch (e) {}
    }
    root.__lcLyricStageReady = true;
    return true;
  }

  function boot(tries) {
    if (init()) return;
    if (tries > 0) root.setTimeout(function () { boot(tries - 1); }, 500);
  }

  function isDocReady() {
    return document && (document.readyState === 'interactive' || document.readyState === 'complete');
  }
  function onReady() { boot(40); }
  if (isDocReady()) onReady();
  else doc.addEventListener('DOMContentLoaded', onReady);
  /* APlayer/歌词容器可能在 DOMContentLoaded 之后动态创建，做一次延迟兜底 */
  root.setTimeout(onReady, 1500);

  /* 暴露调试接口 */
  root.LyricStage = {
    enable: function () { captureCurrentAsCfg(); cfg.enabled = true; saveCfg(); applyCfg(); },
    reset: function () { cfg = defaults(); saveCfg(); applyCfg(); },
    getConfig: function () { return JSON.parse(JSON.stringify(cfg)); },
    reinit: init
  };
})(typeof globalThis !== 'undefined' ? globalThis : this);
