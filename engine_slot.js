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
      /* 优先 execCommand('copy')：在用户手势内执行，不会触发 WebView2 权限弹窗 */
      try {
        var ta = doc.createElement('textarea');
        ta.value = text;
        ta.setAttribute('style', 'position:fixed;opacity:0;left:-9999px');
        doc.body.appendChild(ta);
        ta.focus();
        ta.select();
        var ok = doc.execCommand('copy');
        doc.body.removeChild(ta);
        if (ok) return;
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

    /* WebView2 的系统剪贴板读取接口会弹权限框，execCommand('paste')
       在 WebView2 里也被禁用。改由启动器本机回环接口读取 Windows 剪贴板：
       页面 fetch 到文本后直接插入输入框，全程不调用 Clipboard API。 */
    var CLIP_PORTS = [49877, 49878, 49879, 49880];
    var CLIP_TOKEN = 'laochen-clip-v1';
    var lastPastedText = '';
    doc.addEventListener('paste', function (e) {
      try {
        var d = e.clipboardData || root.clipboardData;
        if (d && d.getData) lastPastedText = d.getData('text/plain') || '';
      } catch (err) {}
    }, true);

    function readClipboard() {
      var input = targetInput;
      if (!input) { showTip('请先点击输入框'); return; }
      try { input.focus(); } catch (e0) {}
      var fetchFn = root.fetch;
      if (typeof fetchFn !== 'function') { usePasteCache(input); return; }
      var i = 0;
      function next() {
        if (i >= CLIP_PORTS.length) { usePasteCache(input); return; }
        var port = CLIP_PORTS[i++];
        try {
          fetchFn('http://127.0.0.1:' + port + '/clipboard?token=' + CLIP_TOKEN,
                  { cache: 'no-store' })
            .then(function (r) {
              if (!r.ok) throw new Error('http status');
              return r.json();
            })
            .then(function (d) {
              if (!d || typeof d.text !== 'string') throw new Error('bad response');
              if (!d.text) { showTip('剪贴板中没有文本'); return; }
              insertText(input, d.text);
              showTip('已粘贴');
            })
            .catch(next);
        } catch (e) { next(); }
      }
      next();
    }

    function usePasteCache(input) {
      if (lastPastedText) {
        var text = lastPastedText;
        lastPastedText = '';
        insertText(input, text);
        showTip('已粘贴');
      } else {
        showTip('请按 Ctrl+V 粘贴');
      }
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
        readClipboard();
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
  var restoreHandle = null;
  var styleTag = null;
  var cfg = loadCfg();
  var syncTimer = 0;
  var ro = null;
  var mo = null;
  var collapsed = false;   // 工具条收起态：只留一个 ⠿ 小把手，随时可重新展开
  var hoverShown = false;  // 鼠标是否悬停在歌词框/工具条上
  var hoverTimer = 0;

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
      /* 歌词舞台容器默认鼠标穿透，避免遮挡下方页面点击；
         只有实际歌词文字行接收事件，仍可直接按住文字拖动歌词框 */
      '.aplayer-lrc{pointer-events:none !important;}',
      '.aplayer-lrc .karaoke-word,',
      '.aplayer-lrc .karaoke-orig,',
      '.aplayer-lrc .karaoke-roma,',
      '.aplayer-lrc .karaoke-trans,',
      '.aplayer-lrc p{pointer-events:auto !important;}',
      '.__lc-stage-toolbar{position:fixed;z-index:2147483646;display:flex;gap:2px;align-items:center;',
      'padding:3px 5px;background:rgba(15,23,42,.82);border:1px solid rgba(255,255,255,.18);',
      'border-radius:8px;box-shadow:0 4px 14px rgba(0,0,0,.28);user-select:none;',
      'font:12px/1 -apple-system,"Segoe UI",Arial,sans-serif;color:#fff;cursor:default;',
      'opacity:0;visibility:hidden;pointer-events:none;transition:opacity .16s,visibility .16s}',
      '.__lc-stage-toolbar.lc-hover{opacity:1;visibility:visible;pointer-events:auto}',
      '.__lc-stage-toolbar .lc-btn{width:24px;height:22px;display:flex;align-items:center;justify-content:center;',
      'border-radius:5px;cursor:pointer;transition:background .12s}',
      '.__lc-stage-toolbar .lc-btn:hover{background:rgba(255,255,255,.2)}',
      '.__lc-stage-toolbar .lc-drag{padding:0 6px;cursor:move;opacity:.85;white-space:nowrap}',
      '.__lc-stage-grip{position:fixed;z-index:2147483646;width:18px;height:18px;cursor:nwse-resize;',
      'background:rgba(15,23,42,.82);border:1px solid rgba(255,255,255,.18);border-radius:4px;',
      'box-shadow:0 3px 10px rgba(0,0,0,.3);opacity:0;pointer-events:none;transition:opacity .16s}',
      '.__lc-stage-grip.lc-hover-grip{opacity:1;pointer-events:auto}',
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
    /* 容器穿透：不遮挡页面点击；文字行由 CSS 单独设为可交互 */
    s.setProperty('pointer-events', 'none', 'important');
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
    } else {
      setFixed(stage, cfg.left, cfg.top, cfg.width, cfg.height);
      doc.body.classList.toggle('lc-lyric-vertical', !!cfg.vertical);
      updateFontSize();
    }
    /* 关键：无论是否启用自定义定位，工具条和缩放手柄都必须可见，
       否则用户根本找不到可以拖动/调整的入口。 */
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

  function stageRect() {
    if (!stage) return { left: 0, top: 0, width: cfg.width, height: cfg.height };
    try {
      var r = stage.getBoundingClientRect();
      if (r && (r.width || r.height)) {
        return { left: r.left, top: r.top, width: r.width || cfg.width,
                 height: r.height || cfg.height };
      }
    } catch (e) {}
    return { left: cfg.left || 0, top: cfg.top || 0,
             width: cfg.width, height: cfg.height };
  }

  function positionToolbar() {
    if (!toolbar || !stage) return;
    var r = stageRect();
    var left = (cfg.enabled && cfg.left != null) ? cfg.left : r.left;
    var top = (cfg.enabled && cfg.top != null) ? cfg.top : r.top;
    var width = (cfg.enabled && cfg.width) ? cfg.width : r.width;
    var height = (cfg.enabled && cfg.height) ? cfg.height : r.height;
    toolbar.style.display = collapsed ? 'none' : 'flex';
    toolbar.classList.toggle('lc-hover', !collapsed && hoverShown);
    toolbar.style.left = Math.max(0, Math.round(left)) + 'px';
    toolbar.style.top = Math.max(0, Math.round(top) - 30) + 'px';
    if (resizeGrip) {
      resizeGrip.style.display = collapsed ? 'none' : 'block';
      resizeGrip.classList.toggle('lc-hover-grip', !collapsed && hoverShown);
      resizeGrip.style.left = Math.max(0, Math.round(left + width - 18)) + 'px';
      resizeGrip.style.top = Math.max(0, Math.round(top + height - 18)) + 'px';
    }
    if (restoreHandle) {
      var showRestore = collapsed;
      restoreHandle.style.display = showRestore ? 'flex' : 'none';
      restoreHandle.style.left = Math.max(0, Math.round(left)) + 'px';
      restoreHandle.style.top = Math.max(0, Math.round(top) - 30) + 'px';
    }
  }
  function hideToolbar() { /* 保留兼容：不再真正隐藏全部控件 */ collapsed = true; positionToolbar(); }

  function showHover() {
    if (hoverTimer) { root.clearTimeout(hoverTimer); hoverTimer = 0; }
    if (collapsed) return;
    if (!hoverShown) { hoverShown = true; positionToolbar(); }
  }
  function scheduleHideHover() {
    if (hoverTimer) root.clearTimeout(hoverTimer);
    hoverTimer = root.setTimeout(function () {
      hoverTimer = 0;
      hoverShown = false;
      positionToolbar();
    }, 240);
  }
  /* hover / 拖动改绑到实际歌词文字元素：舞台容器是 pointer-events:none，
     整块区域必须让鼠标穿透到页面，否则会遮挡页面按钮导致点击无效。 */
  function hoverTargets() {
    var out = [];
    if (lyricBox && lyricBox !== stage) out.push(lyricBox);
    try {
      var els = doc.querySelectorAll(
        '.aplayer-lrc .karaoke-word,.aplayer-lrc .karaoke-orig,' +
        '.aplayer-lrc .karaoke-roma,.aplayer-lrc .karaoke-trans,.aplayer-lrc p');
      for (var i = 0; i < els.length; i++) if (out.indexOf(els[i]) < 0) out.push(els[i]);
    } catch (e) {}
    if (!out.length && stage) out.push(stage);
    return out;
  }

  function bindHover() {
    var targets = hoverTargets();
    for (var i = 0; i < targets.length; i++) {
      (function (el) {
        if (el.__lcHoverBound) return;
        el.__lcHoverBound = true;
        el.addEventListener('mouseenter', showHover);
        el.addEventListener('mouseleave', scheduleHideHover);
        el.addEventListener('mousedown', showHover);
      })(targets[i]);
    }
  }

  function captureCurrentAsCfg() {
    /* 首次交互时，以当前舞台实际位置为起点，避免跳变 */
    if (!stage) return;
    if (cfg.left == null || cfg.top == null || !cfg.enabled) {
      var r = stageRect();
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
    btn('\u2715', '收起工具条（点 ⠿ 可展开）', function () {
      collapsed = true;
      positionToolbar();
    });

    /* 收起后的常驻小把手，避免工具条再也找不回来 */
    restoreHandle = doc.createElement('div');
    restoreHandle.className = '__lc-stage-restore';
    restoreHandle.textContent = '⠿';
    restoreHandle.title = '展开歌词工具条';
    restoreHandle.setAttribute('style', [
      'position:fixed', 'z-index:2147483646', 'display:none',
      'width:30px', 'height:24px', 'align-items:center', 'justify-content:center',
      'background:rgba(15,23,42,.82)', 'border:1px solid rgba(255,255,255,.18)',
      'border-radius:8px', 'color:#fff', 'font:14px/1 sans-serif', 'cursor:pointer',
      'user-select:none', 'box-shadow:0 3px 10px rgba(0,0,0,.3)'
    ].join(';'));
    restoreHandle.addEventListener('click', function (e) {
      e.stopPropagation();
      collapsed = false;
      positionToolbar();
    });
    (doc.body || doc.documentElement).appendChild(restoreHandle);

    (doc.body || doc.documentElement).appendChild(toolbar);
    toolbar.addEventListener('mouseenter', showHover);
    toolbar.addEventListener('mouseleave', scheduleHideHover);

    resizeGrip = doc.createElement('div');
    resizeGrip.className = '__lc-stage-grip';
    resizeGrip.setAttribute('style', 'display:none');
    (doc.body || doc.documentElement).appendChild(resizeGrip);
    resizeGrip.addEventListener('mouseenter', showHover);
    resizeGrip.addEventListener('mouseleave', scheduleHideHover);
    makeDrag(resizeGrip, function (dx, dy, s) {
      cfg.width = Math.max(220, s.width + dx);
      cfg.height = Math.max(80, s.height + dy);
      applyCfg();
    });

    /* 歌词文字行也可直接拖动：舞台容器 pointer-events:none，
       因此拖动手柄绑到实际接收鼠标的文字元素上。 */
    bindDirectDrag();
  }

  function bindDirectDrag() {
    var targets = hoverTargets();
    for (var i = 0; i < targets.length; i++) {
      (function (el) {
        if (el.__lcDirectDrag) return;
        el.__lcDirectDrag = true;
        makeDrag(el, function (dx, dy, s) {
          cfg.left = s.left + dx;
          cfg.top = s.top + dy;
          applyCfg();
        });
      })(targets[i]);
    }
  }

  function syncPosition() {
    /* 舞台被 APlayer 重建时重新绑定，工具条位置随舞台更新 */
    if (!stage || !doc.contains || !doc.contains(stage)) {
      stage = null;
      init();
      return;
    }
    positionToolbar();
  }

  function watchDom() {
    if (mo || !root.MutationObserver) return;
    try {
      mo = new root.MutationObserver(function () {
        if (!stage || !doc.contains(stage)) { stage = null; init(); }
        else if (!lyricBox || !doc.contains(lyricBox)) {
          lyricBox = doc.querySelector('#karaoke-lyrics') ||
                     doc.querySelector('.karaoke-lyrics') || stage;
          bindHover();
          bindDirectDrag();
          applyCfg();
        } else { bindHover(); bindDirectDrag(); positionToolbar(); }
      });
      mo.observe(doc.body || doc.documentElement, { childList: true, subtree: true });
    } catch (e) {}
  }

  function init() {
    var oldStage = stage;
    stage = findStage();
    if (!stage) return false;
    lyricBox = doc.querySelector('#karaoke-lyrics') || doc.querySelector('.karaoke-lyrics') || stage;
    injectStyle();
    buildToolbar();
    bindHover();
    bindHover();
    bindDirectDrag();
    applyCfg();
    if (!syncTimer) syncTimer = root.setInterval(syncPosition, 400);
    if (!ro && root.ResizeObserver) {
      try {
        ro = new root.ResizeObserver(function () { if (cfg.enabled) updateFontSize(); });
        ro.observe(stage);
      } catch (e) {}
    }
    watchDom();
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
  function onReady() { boot(120); }
  /* 监听必须先于首次 init：歌词容器可能是播放时才动态插入的 */
  watchDom();
  if (isDocReady()) onReady();
  else doc.addEventListener('DOMContentLoaded', onReady);
  /* APlayer/歌词容器可能在 DOMContentLoaded 之后动态创建，做延迟兜底 */
  root.setTimeout(onReady, 1500);
  root.setTimeout(onReady, 5000);

  /* 暴露调试接口 */
  root.LyricStage = {
    enable: function () { captureCurrentAsCfg(); cfg.enabled = true; saveCfg(); applyCfg(); },
    reset: function () { cfg = defaults(); saveCfg(); applyCfg(); },
    getConfig: function () { return JSON.parse(JSON.stringify(cfg)); },
    reinit: init
  };
})(typeof globalThis !== 'undefined' ? globalThis : this);

/* ============================================================
   首页音乐榜单 HomeCharts
   在主界面搜索页（首页）直接展示各大平台榜单卡片 + 热歌榜 Top20 预览。
   数据来自引擎自身 /toplists 与 /toplist_songs 页面，前端解析渲染，
   不改动引擎任何逻辑。SPA 导航时随 .container 变化自动挂载/卸载。
   ============================================================ */
(function (root) {
  'use strict';
  if (root.__lcHomeChartsInstalled) return;
  root.__lcHomeChartsInstalled = true;

  var doc = document;
  var BLOCK_ID = '__lc_home_charts';
  var STYLE_ID = '__lc_home_charts_style';
  var block = null;
  var styleTag = null;
  var mo = null;
  var seq = 0;
  var cache = { lists: null, songs: {} };

  function apiRoot() {
    return String(root.API_ROOT || '/music').replace(/\/$/, '');
  }
  function isHome() {
    try {
      var p = (root.location && root.location.pathname) || '/';
      var r = apiRoot();
      if (p !== r && p !== r + '/') return false;
      var q = new root.URLSearchParams((root.location && root.location.search) || '');
      return !(q.has('q') || q.has('toplist_id') || q.has('category_id') || q.has('tag'));
    } catch (e) {
      var p2 = (root.location && root.location.pathname) || '';
      return p2 === '/music/' || p2 === '/music' || p2 === '/';
    }
  }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function queryParams(qs) {
    var out = {};
    try { new root.URLSearchParams(qs || '').forEach(function (v, k) { out[k] = v; }); }
    catch (e) {}
    return out;
  }
  function fetchText(url) {
    if (typeof root.fetch === 'function') {
      return root.fetch(url, {
        headers: { 'X-Requested-With': 'XMLHttpRequest' }, cache: 'no-store'
      }).then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.text();
      });
    }
    return new Promise(function (resolve, reject) {
      try {
        var xhr = new XMLHttpRequest();
        xhr.open('GET', url, true);
        xhr.setRequestHeader('X-Requested-With', 'XMLHttpRequest');
        xhr.onload = function () {
          if (xhr.status >= 200 && xhr.status < 300) resolve(xhr.responseText);
          else reject(new Error('HTTP ' + xhr.status));
        };
        xhr.onerror = function () { reject(new Error('network')); };
        xhr.send();
      } catch (e) { reject(e); }
    });
  }
  function parseDoc(html) {
    try { return new DOMParser().parseFromString(html, 'text/html'); }
    catch (e) { return null; }
  }
  function loadLists() {
    if (cache.lists) return Promise.resolve(cache.lists);
    return fetchText(apiRoot() + '/toplists').then(function (html) {
      var d = parseDoc(html);
      var out = [];
      if (!d) return out;
      var cards = d.querySelectorAll('a.toplist-card');
      for (var i = 0; i < cards.length; i++) {
        var c = cards[i];
        var href = c.getAttribute('href') || '';
        var params = queryParams(href.split('?')[1]);
        var img = c.querySelector('.toplist-cover img');
        var titleEl = c.querySelector('.toplist-title');
        out.push({
          href: href,
          name: params.toplist_name || params.name || (titleEl ? titleEl.textContent.trim() : ''),
          source: params.source || '',
          trackCount: params.track_count || '',
          cover: img ? (img.getAttribute('src') || '') : ''
        });
      }
      cache.lists = out;
      return out;
    });
  }
  function loadSongs(href, limit) {
    if (!href) return Promise.resolve([]);
    var key = href + '|' + (limit || 0);
    if (cache.songs[key]) return Promise.resolve(cache.songs[key]);
    return fetchText(href).then(function (html) {
      var d = parseDoc(html);
      var arr = [];
      if (!d) return arr;
      var lis = d.querySelectorAll('li.song-card');
      var n = limit || 20;
      for (var i = 0; i < lis.length && arr.length < n; i++) arr.push(lis[i].outerHTML);
      cache.songs[key] = arr;
      return arr;
    });
  }
  /* 跨平台热歌聚合榜：每个平台取热歌/飙升榜前列，附平台标签与点击/下载/播放率提示 */
  var SRC_NAMES = {
    netease: '网易云', qq: 'QQ音乐', kugou: '酷狗', kuwo: '酷我',
    migu: '咪咕', soda: '汽水', apple: 'Apple', spotify: 'Spotify'
  };
  function loadHotRanking() {
    if (cache.hot) return Promise.resolve(cache.hot);
    return loadLists().then(function (lists) {
      var picks = [];
      var order = ['netease', 'qq', 'kugou', 'kuwo', 'migu', 'soda', 'apple', 'spotify'];
      order.forEach(function (src) {
        var found = null;
        for (var i = 0; i < lists.length; i++) {
          if (lists[i].source === src && /热歌|飙升|HOT|热门/i.test(lists[i].name)) {
            found = lists[i]; break;
          }
        }
        if (!found) {
          for (var j = 0; j < lists.length; j++) {
            if (lists[j].source === src) { found = lists[j]; break; }
          }
        }
        if (found) picks.push({ source: src, item: found });
      });
      return Promise.all(picks.map(function (p) {
        return loadSongs(p.item.href, 12).then(function (songs) {
          return { source: p.source, chart: p.item.name, songs: songs };
        }).catch(function () { return { source: p.source, chart: p.item.name, songs: [] }; });
      }));
    }).then(function (groups) {
      /* 交错聚合：每平台轮流取 1 首，保证各平台热门都出现，最多 20 首 */
      var merged = [];
      var maxLen = 0;
      groups.forEach(function (g) { if (g.songs.length > maxLen) maxLen = g.songs.length; });
      for (var i = 0; i < maxLen && merged.length < 20; i++) {
        groups.forEach(function (g) {
          if (merged.length >= 20) return;
          if (g.songs[i]) merged.push({ html: g.songs[i], source: g.source, chart: g.chart });
        });
      }
      cache.hot = merged;
      return merged;
    });
  }
  /* 把原始 song-card 精简为窄栏紧凑行：保留全部 data 属性、播放 onclick 与下载链接，
     仅移除勾选框/换源/收藏/更多按钮，交由 CSS 做单行省略号横排。 */
  function compactSong(html) {
    var d = parseDoc(html);
    var li = d && d.querySelector('li.song-card');
    if (!li) return html;
    li.classList.add('lc-compact');
    ['checkbox-wrapper', 'action-more', 'btn-switch', 'btn-fav'].forEach(function (cls) {
      var el = li.querySelector('.' + cls);
      if (el && el.parentNode) el.parentNode.removeChild(el);
    });
    return li.outerHTML;
  }
  function compactAll(arr) {
    return arr.map(compactSong);
  }
  function renderHotRanking(b) {
    var songsEl = b.querySelector('.lc-ch-songs');
    var titleEl = b.querySelector('.lc-ch-prev-title');
    titleEl.textContent = '全网热歌榜 · 点击/下载/播放率排行';
    var cards = b.querySelectorAll('.lc-ch-card');
    Array.prototype.forEach.call(cards, function (c) { c.classList.remove('on'); });
    songsEl.innerHTML = '<li class="lc-ch-loading">正在汇总各大平台热歌榜…</li>';
    var mySeq = ++seq;
    loadHotRanking().then(function (merged) {
      if (!doc.contains(b) || mySeq !== seq) return;
      if (!merged.length) {
        songsEl.innerHTML = '<li class="lc-ch-loading">暂无榜单数据，请点刷新</li>';
        return;
      }
      var out = '';
      merged.forEach(function (m, idx) {
        var rank = idx + 1;
        var rc = rank <= 3 ? ' r' + rank : '';
        var srcName = SRC_NAMES[m.source] || m.source;
        out += '<div class="lc-hot-row">' +
          '<span class="lc-rank-badge' + rc + '">' + rank + '</span>' +
          '<div class="lc-hot-body">' + compactSong(m.html) + '</div>' +
          '<span class="tag lc-hot-src" title="来源：' + esc(srcName) + ' · ' + esc(m.chart) + '">' + esc(srcName) + '</span>' +
          '</div>';
      });
      songsEl.innerHTML = out;
    }).catch(function (e) {
      if (doc.contains(b)) {
        songsEl.innerHTML = '<li class="lc-ch-loading">加载失败：' + esc(e && e.message ? e.message : e) + '</li>';
      }
    });
  }

  function injectStyle() {
    if (styleTag && styleTag.parentNode) return;
    styleTag = doc.createElement('style');
    styleTag.id = STYLE_ID;
    styleTag.textContent = [
      '/* 三栏：左右榜单 sticky，中间保留原搜索/下载主界面 */',
      '.lc-ch-three-col{display:grid !important;grid-template-columns:272px minmax(0,1fr) 300px;',
      'gap:16px;max-width:1560px !important;align-items:start}',
      '.lc-ch-three-col > *:not(#' + BLOCK_ID + '){grid-column:2;min-width:0}',
      '#' + BLOCK_ID + '{display:contents}',
      '#' + BLOCK_ID + ' .lc-side{position:sticky;top:12px;align-self:start;min-width:0;',
      'max-height:calc(100vh - 24px);overflow:auto;padding:14px;background:var(--card-bg,#fff);',
      'border:1px solid var(--primary-border,#a7f3d0);border-radius:16px;',
      'box-shadow:0 4px 18px rgba(16,185,129,.08)}',
      '#' + BLOCK_ID + ' .lc-side-left{grid-column:1;grid-row:1}',
      '#' + BLOCK_ID + ' .lc-side-right{grid-column:3;grid-row:1}',
      '#' + BLOCK_ID + ' .lc-ch-head{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:12px}',
      '#' + BLOCK_ID + ' .lc-ch-title{font-size:17px;font-weight:700;color:var(--text-main,#2d3748);display:flex;align-items:center;gap:8px}',
      '#' + BLOCK_ID + ' .lc-ch-title i{color:var(--primary-color,#10b981)}',
      '#' + BLOCK_ID + ' .lc-ch-sub{font-size:12px;color:var(--text-sub,#718096);flex:1;min-width:180px}',
      '#' + BLOCK_ID + ' .lc-ch-btn{border:1px solid var(--primary-border,#a7f3d0);background:var(--primary-faint,#ecfdf5);',
      'color:var(--primary-deep,#047857);border-radius:8px;padding:5px 11px;font-size:12px;cursor:pointer;white-space:nowrap}',
      '#' + BLOCK_ID + ' .lc-ch-btn:hover{background:var(--primary-soft,#d1fae5)}',
      '#' + BLOCK_ID + ' .lc-ch-tabs{display:flex;gap:6px;overflow-x:auto;padding-bottom:8px;margin-bottom:4px}',
      '#' + BLOCK_ID + ' .lc-ch-tab{flex:0 0 auto;border:1px solid #e2e8f0;background:#f8fafc;color:#475569;',
      'border-radius:20px;padding:5px 13px;font-size:12.5px;cursor:pointer;white-space:nowrap}',
      '#' + BLOCK_ID + ' .lc-ch-tab.on{background:var(--primary-color,#10b981);border-color:var(--primary-color,#10b981);color:#fff}',
      '#' + BLOCK_ID + ' .lc-ch-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(148px,1fr));gap:12px;margin:8px 0 4px}',
      '#' + BLOCK_ID + ' .lc-ch-card{display:flex;flex-direction:column;gap:6px;text-align:left;cursor:pointer;',
      'padding:8px;background:#fff;border:2px solid transparent;border-radius:12px;transition:transform .12s,border-color .12s,background .12s}',
      '#' + BLOCK_ID + ' .lc-ch-card:hover{transform:translateY(-2px);background:var(--primary-faint,#ecfdf5)}',
      '#' + BLOCK_ID + ' .lc-ch-card.on{border-color:var(--primary-color,#10b981);background:var(--primary-faint,#ecfdf5)}',
      '#' + BLOCK_ID + ' .lc-ch-cover{position:relative;width:100%;aspect-ratio:1;overflow:hidden;border-radius:9px;background:#eef2f5;',
      'box-shadow:0 2px 8px rgba(15,23,42,.10);border:1px solid rgba(255,255,255,.6)}',
      '#' + BLOCK_ID + ' .lc-ch-cover img{width:100%;height:100%;object-fit:cover;display:block;transition:transform .35s cubic-bezier(.2,.7,.3,1)}',
      '#' + BLOCK_ID + ' .lc-ch-card:hover .lc-ch-cover img{transform:scale(1.08)}',
      '/* 封面光影层：顶部高光 + 底部渐暗，提升质感且不遮挡点击 */',
      '#' + BLOCK_ID + ' .lc-ch-gloss{position:absolute;inset:0;pointer-events:none;',
      'background:linear-gradient(155deg,rgba(255,255,255,.22) 0%,transparent 38%,transparent 62%,rgba(15,23,42,.22) 100%)}',
      '/* 榜单名贴合图标徽章（左上角玻璃质感） */',
      '#' + BLOCK_ID + ' .lc-ch-badge{position:absolute;left:6px;top:6px;width:26px;height:26px;pointer-events:none;',
      'display:flex;align-items:center;justify-content:center;border-radius:8px;color:#fff;font-size:12px;',
      'background:linear-gradient(135deg,rgba(16,185,129,.92),rgba(5,150,105,.92));',
      'border:1px solid rgba(255,255,255,.45);box-shadow:0 2px 7px rgba(4,120,87,.35);',
      'backdrop-filter:blur(4px);transition:transform .2s}',
      '#' + BLOCK_ID + ' .lc-ch-card:hover .lc-ch-badge{transform:scale(1.12) rotate(-6deg)}',
      '#' + BLOCK_ID + ' .lc-ch-fb{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;',
      'color:var(--primary-deep,#047857);font-size:26px}',
      '#' + BLOCK_ID + ' .lc-ch-name{font-size:13px;font-weight:600;color:var(--text-main,#2d3748);',
      'white-space:nowrap;overflow:hidden;text-overflow:ellipsis}',
      '#' + BLOCK_ID + ' .lc-ch-meta{font-size:11px;color:var(--text-sub,#718096)}',
      '#' + BLOCK_ID + ' .lc-ch-prev{margin-top:12px;border-top:1px solid #eef2f6;padding-top:10px}',
      '#' + BLOCK_ID + ' .lc-ch-prev-head{display:flex;align-items:center;gap:10px;margin-bottom:6px;flex-wrap:wrap}',
      '#' + BLOCK_ID + ' .lc-ch-prev-title{font-size:14px;font-weight:700;color:var(--text-main,#2d3748);flex:1;min-width:140px}',
      '#' + BLOCK_ID + ' .lc-ch-songs{max-height:560px;overflow:auto}',
      '#' + BLOCK_ID + ' .lc-ch-loading{padding:22px;text-align:center;color:var(--text-sub,#718096);font-size:13px}',
      '#' + BLOCK_ID + ' .lc-rank-badge{flex:0 0 auto;width:32px;height:32px;border-radius:9px;display:flex;',
      'align-items:center;justify-content:center;font-size:14px;font-weight:800;margin-right:12px;',
      'background:#eef2f5;color:#718096}',
      '#' + BLOCK_ID + ' .lc-rank-badge.r1{background:linear-gradient(135deg,#fbbf24,#f59e0b);color:#fff;box-shadow:0 3px 10px rgba(245,158,11,.35)}',
      '#' + BLOCK_ID + ' .lc-rank-badge.r2{background:linear-gradient(135deg,#cbd5e1,#94a3b8);color:#fff}',
      '#' + BLOCK_ID + ' .lc-rank-badge.r3{background:linear-gradient(135deg,#fdba74,#ea580c);color:#fff}',
      '#' + BLOCK_ID + ' .lc-hot-src{background:var(--primary-faint,#ecfdf5) !important;color:var(--primary-deep,#047857) !important;border-color:var(--primary-border,#a7f3d0) !important}',
      '#' + BLOCK_ID + ' .lc-hot-row{display:flex;align-items:center;gap:8px;padding:6px 4px;border-bottom:1px solid #f1f5f9}',
      '#' + BLOCK_ID + ' .lc-hot-row:last-child{border-bottom:none}',
      '#' + BLOCK_ID + ' .lc-hot-body{flex:1;min-width:0}',
      '#' + BLOCK_ID + ' .lc-hot-body .song-card{margin:0;padding:10px 12px;box-shadow:none;border-radius:12px}',
      '#' + BLOCK_ID + ' .lc-hot-body .cover-wrapper{width:52px;height:52px;margin-right:11px}',
      '#' + BLOCK_ID + ' .lc-hot-body .song-info h3{font-size:14px}',
      '#' + BLOCK_ID + ' .lc-side-left .lc-ch-grid{grid-template-columns:repeat(auto-fill,minmax(104px,1fr));gap:8px}',
      '#' + BLOCK_ID + ' .lc-side-left .lc-ch-head{display:block}',
      '#' + BLOCK_ID + ' .lc-side-left .lc-ch-sub{display:block;margin-top:6px}',
      '#' + BLOCK_ID + ' .lc-side-right .lc-ch-songs{max-height:none;overflow:visible}',
      '#' + BLOCK_ID + ' .lc-side-right .lc-hot-body .cover-wrapper{width:40px;height:40px;margin-right:8px}',
      '#' + BLOCK_ID + ' .lc-side-right .lc-rank-badge{width:26px;height:26px;font-size:12px;margin-right:8px}',
      '#' + BLOCK_ID + ' .lc-side-right .lc-hot-src{display:none}',
      '/* 紧凑行：窄栏内单行横排，歌名/歌手省略号，封面与按钮固定尺寸 */',
      '#' + BLOCK_ID + ' .lc-compact{display:flex !important;align-items:center;gap:8px;',
      'padding:5px 0 !important;min-height:0;flex-wrap:nowrap;overflow:hidden}',
      '#' + BLOCK_ID + ' .lc-compact .checkbox-wrapper{display:none !important}',
      '#' + BLOCK_ID + ' .lc-compact .cover-wrapper{width:38px !important;height:38px !important;',
      'min-width:38px !important;margin-right:0 !important;flex:0 0 auto}',
      '#' + BLOCK_ID + ' .lc-compact .song-info{min-width:0;flex:1 1 auto;overflow:hidden}',
      '#' + BLOCK_ID + ' .lc-compact .song-info h3{margin:0;font-size:13px;white-space:nowrap;',
      'overflow:hidden;text-overflow:ellipsis;line-height:1.3}',
      '#' + BLOCK_ID + ' .lc-compact .song-info h3 a{max-width:100%;display:inline-block;',
      'white-space:nowrap;overflow:hidden;text-overflow:ellipsis;vertical-align:bottom}',
      '#' + BLOCK_ID + ' .lc-compact .artist-line{margin-top:2px;font-size:11px;white-space:nowrap;',
      'overflow:hidden;text-overflow:ellipsis;color:var(--text-sub,#718096)}',
      '#' + BLOCK_ID + ' .lc-compact .artist-line a{max-width:88px;display:inline-block;',
      'white-space:nowrap;overflow:hidden;text-overflow:ellipsis;vertical-align:bottom}',
      '#' + BLOCK_ID + ' .lc-compact .meta-separator{display:none}',
      '#' + BLOCK_ID + ' .lc-compact .actions{flex:0 0 auto;gap:4px;min-width:0}',
      '#' + BLOCK_ID + ' .lc-compact .actions .btn-circle{width:26px;height:26px;min-width:26px;font-size:12px}',
      '/* 窄屏降级：不足三栏宽度时恢复单栏，榜单回到搜索框下方 */',
      '@media(max-width:1230px){',
      '.lc-ch-three-col{display:block !important;max-width:900px !important}',
      '#' + BLOCK_ID + '{display:block;margin:18px 0 6px}',
      '#' + BLOCK_ID + ' .lc-side{position:static;max-height:none;overflow:visible;margin-bottom:14px}',
      '#' + BLOCK_ID + ' .lc-side-right .lc-compact .cover-wrapper{width:52px !important;height:52px !important;min-width:52px !important;margin-right:11px !important}',
      '#' + BLOCK_ID + ' .lc-side-right .lc-compact .song-info h3{font-size:14px}',
      '#' + BLOCK_ID + ' .lc-side-right .lc-rank-badge{width:32px;height:32px;font-size:14px}',
      '#' + BLOCK_ID + ' .lc-side-right .lc-hot-src{display:inline-block}',
      '}',
      '@media(max-width:640px){#' + BLOCK_ID + ' .lc-ch-grid{grid-template-columns:repeat(auto-fill,minmax(108px,1fr))}}'
    ].join('\n');
    (doc.head || doc.documentElement).appendChild(styleTag);
  }

  function buildBlock() {
    var b = doc.createElement('section');
    b.id = BLOCK_ID;
    /* display:contents：wrapper 本身不占布局，两个 aside 直接成为 .container 的 grid item。
       左侧 = 平台 Tab + 榜单封面卡片；右侧 = 全网热歌榜预览。 */
    b.innerHTML =
      '<aside class="lc-side lc-side-left" aria-label="各大音乐榜单">' +
        '<div class="lc-ch-head">' +
          '<div class="lc-ch-title"><i class="fa-solid fa-ranking-star"></i> 各大音乐榜单</div>' +
          '<span class="lc-ch-sub">选平台 → 点榜单看 Top20</span>' +
          '<button type="button" class="lc-ch-btn" data-act="refresh"><i class="fa-solid fa-rotate"></i> 刷新</button>' +
        '</div>' +
        '<div class="lc-ch-tabs"></div>' +
        '<div class="lc-ch-grid"></div>' +
      '</aside>' +
      '<aside class="lc-side lc-side-right" aria-label="全网热歌榜">' +
        '<div class="lc-ch-prev"><div class="lc-ch-prev-head">' +
          '<span class="lc-ch-prev-title">热歌排行</span>' +
          '<button type="button" class="lc-ch-btn" data-act="hot">全网热歌榜</button>' +
          '<button type="button" class="lc-ch-btn" data-act="full">查看完整榜单 →</button>' +
        '</div><ul class="song-list lc-ch-songs"><li class="lc-ch-loading">榜单加载中…</li></ul></div>' +
      '</aside>';
    b.querySelector('[data-act="refresh"]').addEventListener('click', function () {
      cache.lists = null; cache.songs = {}; cache.hot = null; render(b);
    });
    b.querySelector('[data-act="hot"]').addEventListener('click', function () {
      renderHotRanking(b);
    });
    b.querySelector('[data-act="full"]').addEventListener('click', function () {
      var href = b.getAttribute('data-active-href') || '';
      if (!href) return;
      if (typeof root.navigateTo === 'function') root.navigateTo(href);
      else root.location.href = href;
    });
    return b;
  }

  function render(b) {
    var tabsEl = b.querySelector('.lc-ch-tabs');
    var gridEl = b.querySelector('.lc-ch-grid');
    var songsEl = b.querySelector('.lc-ch-songs');
    songsEl.innerHTML = '<li class="lc-ch-loading">榜单加载中…</li>';
    return loadLists().then(function (lists) {
      if (!doc.contains(b)) return;
      if (!lists.length) {
        gridEl.innerHTML = '<div class="lc-ch-loading">暂未获取到榜单数据，请稍后刷新</div>';
        return;
      }
      var sources = [];
      lists.forEach(function (it) { if (sources.indexOf(it.source) < 0) sources.push(it.source); });
      var names = {
        netease: '网易云', qq: 'QQ音乐', kugou: '酷狗', kuwo: '酷我',
        migu: '咪咕', soda: '汽水', apple: 'Apple', spotify: 'Spotify'
      };
      var def = sources.indexOf('netease') >= 0 ? 'netease' : sources[0];
      tabsEl.innerHTML = '';
      sources.forEach(function (s) {
        var t = doc.createElement('button');
        t.type = 'button';
        t.className = 'lc-ch-tab';
        t.textContent = names[s] || s;
        t.setAttribute('data-source', s);
        t.addEventListener('click', function () { renderSource(b, s, lists); });
        tabsEl.appendChild(t);
      });
      if (b.__autoHot) {
        /* 默认展示全网热歌聚合榜：只渲染卡片网格，不自动选中单榜 */
        b.querySelector('.lc-ch-grid').innerHTML = '';
        lists.forEach(function (it) {
          if (it.source !== def) return;
          var card = doc.createElement('button');
          card.type = 'button';
          card.className = 'lc-ch-card';
          var coverHtml = buildCoverHtml(it);
          card.innerHTML = '<span class="lc-ch-cover">' + coverHtml + '</span>' +
            '<span class="lc-ch-name">' + esc(it.name) + '</span>' +
            '<span class="lc-ch-meta">' + esc(it.source) + ' · ' + esc(it.trackCount || '') + ' 首</span>';
          card.addEventListener('click', function () { selectChart(b, it, card); });
          b.querySelector('.lc-ch-grid').appendChild(card);
        });
        Array.prototype.forEach.call(tabsEl.children, function (t) {
          t.classList.toggle('on', t.getAttribute('data-source') === def);
        });
        renderHotRanking(b);
      } else {
        renderSource(b, def, lists);
      }
    }).catch(function (e) {
      if (doc.contains(b)) {
        gridEl.innerHTML = '<div class="lc-ch-loading">榜单加载失败：' +
          esc(e && e.message ? e.message : e) + '</div>';
      }
    });
  }

  /* 榜单名 → 贴切图标（保留官方封面，仅叠加徽章） */
  function chartIcon(name) {
    var n = String(name || '');
    var map = [
      [/飙升|上升|涨|趋势/, 'fa-arrow-trend-up'],
      [/热歌|热门|最热|火力/, 'fa-fire'],
      [/新歌|最新|首发|新星/, 'fa-sparkles'],
      [/原创|创作|自制/, 'fa-pen-nib'],
      [/古典|钢琴|交响/, 'fa-music'],
      [/电音|电子|舞曲|DJ/, 'fa-bolt'],
      [/说唱|嘻哈|rap|RAP/, 'fa-microphone'],
      [/摇滚|乐队|吉他/, 'fa-guitar'],
      [/民谣| Folk|folk/, 'fa-leaf'],
      [/轻音乐|纯音乐|治愈/, 'fa-feather'],
      [/爵士|Jazz|jazz/, 'fa-music'],
      [/影视|电影|原声|OST/, 'fa-film'],
      [/综艺|节目/, 'fa-tv'],
      [/动漫|二次元|ACG|游戏/, 'fa-gamepad'],
      [/儿歌|童年|儿童/, 'fa-child'],
      [/广场舞|健身/, 'fa-dumbbell'],
      [/荣誉|荣耀|冠军|排行榜/, 'fa-crown'],
      [/全球|海外|国际|世界/, 'fa-globe'],
      [/会员|VIP|vip/, 'fa-gem'],
      [/怀旧|经典|老歌/, 'fa-compact-disc']
    ];
    for (var i = 0; i < map.length; i++) {
      if (map[i][0].test(n)) return map[i][1];
    }
    return 'fa-ranking-star';
  }
  function buildCoverHtml(it) {
    var icon = chartIcon(it.name);
    var fb = '<span class="lc-ch-fb"' + (it.cover ? ' style="display:none"' : '') + '><i class="fa-solid ' + icon + '"></i></span>';
    var gloss = '<span class="lc-ch-gloss"></span>';
    var badge = '<span class="lc-ch-badge"><i class="fa-solid ' + icon + '"></i></span>';
    var img = it.cover
      ? '<img src="' + esc(it.cover) + '" loading="lazy" onerror="this.style.display=\'none\';if(this.nextElementSibling)this.nextElementSibling.style.display=\'flex\'">'
      : '';
    return img + gloss + badge + fb;
  }

  function renderSource(b, source, lists) {
    var tabsEl = b.querySelector('.lc-ch-tabs');
    var gridEl = b.querySelector('.lc-ch-grid');
    Array.prototype.forEach.call(tabsEl.children, function (t) {
      t.classList.toggle('on', t.getAttribute('data-source') === source);
    });
    var items = lists.filter(function (it) { return it.source === source; });
    gridEl.innerHTML = '';
    var cards = [];
    items.forEach(function (it) {
      var card = doc.createElement('button');
      card.type = 'button';
      card.className = 'lc-ch-card';
      var coverHtml = buildCoverHtml(it);
      card.innerHTML = '<span class="lc-ch-cover">' + coverHtml + '</span>' +
        '<span class="lc-ch-name">' + esc(it.name) + '</span>' +
        '<span class="lc-ch-meta">' + esc(source) + ' · ' + esc(it.trackCount || '') + ' 首</span>';
      card.addEventListener('click', function () { selectChart(b, it, card); });
      gridEl.appendChild(card);
      cards.push({ item: it, el: card });
    });
    var hot = null;
    for (var i = 0; i < cards.length; i++) {
      if (/热歌/.test(cards[i].item.name)) { hot = cards[i]; break; }
    }
    if (!hot && cards.length) hot = cards[0];
    if (hot) selectChart(b, hot.item, hot.el);
  }

  function selectChart(b, item, cardEl) {
    var cards = b.querySelectorAll('.lc-ch-card');
    Array.prototype.forEach.call(cards, function (c) { c.classList.remove('on'); });
    if (cardEl) cardEl.classList.add('on');
    b.setAttribute('data-active-href', item.href);
    b.querySelector('.lc-ch-prev-title').textContent = item.name + ' · Top20';
    var songsEl = b.querySelector('.lc-ch-songs');
    songsEl.innerHTML = '<li class="lc-ch-loading">「' + esc(item.name) + '」加载中…</li>';
    var mySeq = ++seq;
    loadSongs(item.href).then(function (arr) {
      if (!doc.contains(b) || mySeq !== seq) return;
      if (!arr.length) {
        songsEl.innerHTML = '<li class="lc-ch-loading">该榜单暂无歌曲数据</li>';
        return;
      }
      songsEl.innerHTML = compactAll(arr).join('');
    }).catch(function (e) {
      if (doc.contains(b)) {
        songsEl.innerHTML = '<li class="lc-ch-loading">加载失败：' +
          esc(e && e.message ? e.message : e) + '</li>';
      }
    });
  }

  function unmount() {
    if (block && block.parentNode) block.parentNode.removeChild(block);
    block = null;
    var c = doc.querySelector('.container');
    if (c) c.classList.remove('lc-ch-three-col');
  }
  function mount(container) {
    injectStyle();
    block = buildBlock();
    container.classList.add('lc-ch-three-col');
    container.appendChild(block);
    block.__autoHot = true;
    render(block);
  }
  function ensure() {
    var container = doc.querySelector('.container');
    if (!container) return;
    var home = isHome() && !!container.querySelector('.search-box');
    if (home) {
      if (!block || !doc.contains(block) || !container.classList.contains('lc-ch-three-col')) {
        unmount();
        mount(container);
      }
    } else if (block) {
      unmount();
    }
  }
  function onReady() {
    try {
      mo = new MutationObserver(function () {
        if (mo.__t) return;
        mo.__t = root.setTimeout(function () { mo.__t = 0; ensure(); }, 40);
      });
      mo.observe(doc.body || doc.documentElement, { childList: true, subtree: true });
    } catch (e) {}
    root.addEventListener('popstate', ensure);
    ensure();
    root.setTimeout(ensure, 800);
    root.setTimeout(ensure, 2500);
  }
  if (doc.readyState === 'loading') doc.addEventListener('DOMContentLoaded', onReady);
  else onReady();

  root.HomeCharts = {
    refresh: function () {
      cache.lists = null; cache.songs = {}; cache.hot = null;
      if (block) renderHotRanking(block);
    },
    isHome: isHome
  };
})(typeof globalThis !== 'undefined' ? globalThis : this);

/* ============================================================
   界面美化 UiBeautify
   纯 CSS 装饰：柔和网格点阵 + 漂浮光斑 + 音符元素 + 卡片悬停动效。
   所有装饰层 position:fixed; pointer-events:none; z-index:0，
   原 .container 为 z-index:1，故不遮挡任何页面点击。
   ============================================================ */
(function (root) {
  'use strict';
  if (root.__lcUiBeautifyInstalled) return;
  root.__lcUiBeautifyInstalled = true;
  var doc = document;
  var STYLE_ID = '__lc_ui_beautify_style__';
  var BG_ID = '__lc_ui_bg_decor__';

  function inject() {
    var s = doc.getElementById(STYLE_ID);
    if (!s) {
      s = doc.createElement('style');
      s.id = STYLE_ID;
      s.textContent = [
        '#' + BG_ID + '{position:fixed;inset:0;z-index:0;pointer-events:none;overflow:hidden;}',
        '#' + BG_ID + ' .lc-bg-dots{position:absolute;inset:0;',
        'background-image:radial-gradient(circle,rgba(16,185,129,.13) 1px,transparent 1.4px);',
        'background-size:26px 26px;opacity:.5;',
        '-webkit-mask-image:linear-gradient(to bottom,transparent 0,#000 90px,#000 62%,transparent 100%);',
        'mask-image:linear-gradient(to bottom,transparent 0,#000 90px,#000 62%,transparent 100%);}',
        '#' + BG_ID + ' .lc-bg-glow{position:absolute;inset:-20%;opacity:.75;',
        'background-image:',
        'radial-gradient(ellipse 30% 24% at 16% 22%,rgba(52,211,153,.30),transparent 70%),',
        'radial-gradient(ellipse 26% 22% at 82% 30%,rgba(96,165,250,.26),transparent 70%),',
        'radial-gradient(ellipse 28% 20% at 62% 78%,rgba(244,114,182,.20),transparent 70%),',
        'radial-gradient(ellipse 24% 18% at 28% 88%,rgba(251,191,36,.18),transparent 70%);',
        'filter:blur(18px);animation:lcBgFloat 26s ease-in-out infinite alternate;}',
        '@keyframes lcBgFloat{0%{transform:translate3d(0,0,0) scale(1);}100%{transform:translate3d(2%,-2%,0) scale(1.08);}}',
        '#' + BG_ID + ' .lc-bg-soft{position:absolute;inset:0 0 auto 0;height:640px;',
        'background:linear-gradient(to bottom,rgba(236,253,245,.30),rgba(238,242,245,0));}',
        '#' + BG_ID + ' .lc-bg-note{position:absolute;color:rgba(5,150,105,.08);font-size:78px;',
        'line-height:1;animation:lcNoteFloat 18s ease-in-out infinite alternate;}',
        '#' + BG_ID + ' .lc-bg-note.n1{top:14%;left:6%;animation-delay:0s;}',
        '#' + BG_ID + ' .lc-bg-note.n2{top:46%;right:8%;font-size:58px;animation-delay:-6s;}',
        '#' + BG_ID + ' .lc-bg-note.n3{bottom:12%;left:16%;font-size:96px;animation-delay:-11s;}',
        '@keyframes lcNoteFloat{0%{transform:translateY(0) rotate(-6deg);opacity:.7;}100%{transform:translateY(-26px) rotate(8deg);opacity:1;}}',
        '.search-box{border:1px solid rgba(255,255,255,.75) !important;',
        'box-shadow:0 12px 40px rgba(15,23,42,.10),0 2px 8px rgba(16,185,129,.10) !important;}',
        '.search-box::before{content:"";position:absolute;left:18px;right:18px;top:0;height:2px;',
        'border-radius:2px;background:linear-gradient(90deg,transparent,var(--primary-color),transparent);opacity:.65;}',
        '.btn-pill{transition:transform .16s,box-shadow .16s !important;}',
        '.btn-pill:hover{transform:translateY(-2px) !important;}',
        '.toplist-card,.song-card,.playlist-card{transition:transform .16s,box-shadow .16s !important;}',
        '.toplist-card:hover,.song-card:hover,.playlist-card:hover{transform:translateY(-3px) !important;',
        'box-shadow:0 10px 26px rgba(15,23,42,.12) !important;}',
        '::-webkit-scrollbar{width:9px;height:9px;}',
        '::-webkit-scrollbar-track{background:rgba(16,185,129,.05);border-radius:8px;}',
        '::-webkit-scrollbar-thumb{background:rgba(16,185,129,.28);border-radius:8px;}',
        '::-webkit-scrollbar-thumb:hover{background:rgba(16,185,129,.45);}',
        '@media(prefers-reduced-motion:reduce){',
        '#' + BG_ID + ' .lc-bg-glow,' + '#' + BG_ID + ' .lc-bg-note{animation:none !important;}}'
      ].join('\n');
      (doc.head || doc.documentElement).appendChild(s);
    }
    if (!doc.getElementById(BG_ID)) {
      var d = doc.createElement('div');
      d.id = BG_ID;
      d.setAttribute('aria-hidden', 'true');
      d.innerHTML =
        '<div class="lc-bg-dots"></div>' +
        '<div class="lc-bg-glow"></div>' +
        '<div class="lc-bg-soft"></div>' +
        '<div class="lc-bg-note n1">♪</div>' +
        '<div class="lc-bg-note n2">♫</div>' +
        '<div class="lc-bg-note n3">♩</div>';
      (doc.body || doc.documentElement).appendChild(d);
    }
  }
  function onReady() { inject(); }
  if (doc.readyState === 'loading') doc.addEventListener('DOMContentLoaded', onReady);
  else onReady();
})(typeof globalThis !== 'undefined' ? globalThis : this);

/* ============================================================
   全局体验增强 GlobalPolish
   1) 返回主界面：品牌标题点击(捕获拦截) + 左下角悬浮首页按钮双保险
   2) 页面衔接：SPA 换页时内容淡入过渡
   3) 专业化美化：按钮 pill 质感、面板头部色条、平台 Tab、卡片网格留白
   所有装饰层 pointer-events:none；悬浮按钮本身可点击且避开右侧工具栏。
   ============================================================ */
(function (root) {
  'use strict';
  if (root.__lcGlobalPolishInstalled) return;
  root.__lcGlobalPolishInstalled = true;
  var doc = document;
  var STYLE_ID = '__lc_global_polish_style';
  var HOME_BTN_ID = '__lc_go_home';
  var apiRoot = function () { return String(root.API_ROOT || '/music').replace(/\/$/, ''); };
  function isHomePage() {
    try {
      var p = (root.location && root.location.pathname) || '/';
      var r = apiRoot();
      return p === r || p === r + '/';
    } catch (e) { return false; }
  }
  function goHome() {
    var href = apiRoot() + '/';
    try {
      if (typeof root.navigateTo === 'function') { root.navigateTo(href); return; }
    } catch (e) {}
    root.location.href = href;
  }

  var btn = null;
  function ensureHomeBtn() {
    if (btn && btn.parentNode) return;
    btn = doc.getElementById(HOME_BTN_ID);
    if (!btn) {
      btn = doc.createElement('button');
      btn.id = HOME_BTN_ID;
      btn.type = 'button';
      btn.setAttribute('title', '返回主界面（首页）');
      btn.setAttribute('aria-label', '返回主界面');
      btn.innerHTML = '<i class="fa-solid fa-house" aria-hidden="true"></i><span>首页</span>';
      btn.addEventListener('click', function (e) { e.preventDefault(); goHome(); });
      (doc.body || doc.documentElement).appendChild(btn);
    }
    updateHomeBtn();
  }
  function updateHomeBtn() {
    if (!btn) return;
    if (isHomePage()) btn.classList.remove('show');
    else btn.classList.add('show');
  }

  /* 品牌标题：捕获阶段拦截，非首页点击即回主界面；首页仍保留原音符动画 */
  function bindBrand() {
    doc.addEventListener('click', function (e) {
      var t = e.target;
      var link = (t && t.closest) ? t.closest('.brand-title-link') : null;
      if (!link || isHomePage()) return;
      e.preventDefault();
      e.stopPropagation();
      goHome();
    }, true);
  }

  /* 页面衔接：URL 变化时给 .container 内容加淡入动画 */
  var lastUrl = (root.location && root.location.href) || '';
  var animT = 0;
  function pageTransition() {
    var url = (root.location && root.location.href) || '';
    if (url === lastUrl) { updateHomeBtn(); return; }
    lastUrl = url;
    updateHomeBtn();
    var c = doc.querySelector('.container');
    if (!c) return;
    c.classList.remove('lc-page-enter');
    void c.offsetWidth;
    c.classList.add('lc-page-enter');
    if (animT) root.clearTimeout(animT);
    animT = root.setTimeout(function () { c.classList.remove('lc-page-enter'); }, 520);
  }
  function onReady() {
    injectStyle();
    ensureHomeBtn();
    bindBrand();
    try {
      var mo = new MutationObserver(function () {
        if (mo.__t) return;
        mo.__t = root.setTimeout(function () { mo.__t = 0; pageTransition(); }, 30);
      });
      mo.observe(doc.body || doc.documentElement, { childList: true, subtree: true });
    } catch (e) {}
    root.addEventListener('popstate', function () { root.setTimeout(pageTransition, 20); });
    pageTransition();
  }

  function injectStyle() {
    if (doc.getElementById(STYLE_ID)) return;
    var s = doc.createElement('style');
    s.id = STYLE_ID;
    s.textContent = [
      '/* 页面衔接淡入 */',
      '.container.lc-page-enter > *:not(#__lc_home_charts){animation:lcPageIn .42s cubic-bezier(.3,0,0,1) both}',
      '@keyframes lcPageIn{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}',
      '/* 返回主界面悬浮按钮（左下角，避开右侧工具栏与底部播放器） */',
      '#' + HOME_BTN_ID + '{position:fixed;left:20px;bottom:22px;z-index:60;display:none;',
      'align-items:center;gap:7px;padding:9px 15px;border:1px solid var(--primary-border,#a7f3d0);',
      'border-radius:999px;background:rgba(255,255,255,.94);backdrop-filter:blur(10px);',
      'color:var(--primary-deep,#047857);font-size:13px;font-weight:700;cursor:pointer;',
      'box-shadow:0 6px 20px rgba(15,23,42,.14);transition:transform .16s,box-shadow .16s,background .16s}',
      '#' + HOME_BTN_ID + '.show{display:flex}',
      '#' + HOME_BTN_ID + ':hover{transform:translateY(-2px);box-shadow:0 10px 26px rgba(var(--primary-rgb,16,185,129),.3);background:#fff}',
      '#' + HOME_BTN_ID + ':active{transform:translateY(0) scale(.97)}',
      '#' + HOME_BTN_ID + ' i{font-size:14px}',
      '/* 品牌标题可返回首页的视觉提示 */',
      '.brand-title-link{cursor:pointer}',
      '/* 面板头部：左侧渐变色条 + 标题层级 */',
      '.category-panel-header{position:relative;padding-left:16px !important}',
      '.category-panel-header::before{content:"";position:absolute;left:0;top:6px;bottom:6px;width:4px;',
      'border-radius:4px;background:var(--primary-gradient,linear-gradient(135deg,#34d399,#059669));pointer-events:none}',
      '.category-panel-header h2{font-size:20px !important;font-weight:800 !important;letter-spacing:.3px;',
      'background:var(--primary-gradient,linear-gradient(135deg,#059669,#047857));',
      '-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent}',
      '.category-panel-header p{color:var(--text-sub,#718096);font-size:13px;margin-top:6px}',
      '/* 平台 Tab：pill 化 + 选中态质感 */',
      '.category-source-tab{border-radius:999px !important;transition:all .18s !important;',
      'border:1px solid transparent !important;padding:8px 16px !important}',
      '.category-source-tab:hover{transform:translateY(-2px);box-shadow:0 6px 16px rgba(var(--primary-rgb,16,185,129),.18) !important}',
      '.category-source-tab.is-active{box-shadow:0 4px 14px rgba(var(--primary-rgb,16,185,129),.28) !important}',
      '.category-source-tab-count{font-weight:800}',
      '/* 按钮统一 pill 质感与按下反馈 */',
      '.btn-pill,.ctrl-btn.primary{box-shadow:0 3px 10px rgba(15,23,42,.10);transition:transform .16s,box-shadow .16s,filter .16s !important}',
      '.btn-pill:hover,.ctrl-btn.primary:hover{box-shadow:0 8px 20px rgba(15,23,42,.16)}',
      '.btn-pill:active,.ctrl-btn.primary:active{transform:translateY(0) scale(.96) !important}',
      '.btn-circle{transition:transform .16s,box-shadow .16s !important}',
      '.btn-circle:hover{transform:scale(1.09) !important;box-shadow:0 4px 12px rgba(15,23,42,.18) !important}',
      '.btn-circle:active{transform:scale(.94) !important}',
      '/* 卡片网格：整齐留白与精致边框 */',
      '.toplist-grid,.category-grid{gap:14px !important}',
      '.toplist-card,.playlist-card{border:1px solid rgba(16,185,129,.10) !important;box-shadow:0 3px 12px rgba(15,23,42,.06) !important}',
      '.toplist-card:hover,.playlist-card:hover{border-color:var(--primary-border,#a7f3d0) !important}',
      '/* 右侧工具栏按钮精致化 */',
      '.right-toolbar .rt-btn{transition:transform .16s,background .16s !important}',
      '.right-toolbar .rt-btn:hover{transform:scale(1.08) !important}',
      '@media(max-width:640px){#' + HOME_BTN_ID + '{left:12px;bottom:14px;padding:8px 12px}}',
      '@media(prefers-reduced-motion:reduce){.container.lc-page-enter > *{animation:none !important}}'
    ].join('\n');
    (doc.head || doc.documentElement).appendChild(s);
  }

  if (doc.readyState === 'loading') doc.addEventListener('DOMContentLoaded', onReady);
  else onReady();
  root.GlobalPolish = { goHome: goHome, isHome: isHomePage };
})(typeof globalThis !== 'undefined' ? globalThis : this);


/* ============================================================
   BrandLogo + LocalButtons 定制
   1) 品牌标题前的 🎵 替换为用户提供的圆形 LOGO（WebP 内嵌）
   2) "本地歌单"+"本地音乐"合并为一个"本地音乐"按钮，
      点击弹出选择菜单（本地音乐 / 本地歌单），两个功能都保留
   ============================================================ */
(function (root) {
  'use strict';
  if (root.__lcBrandLocalInstalled) return;
  root.__lcBrandLocalInstalled = true;
  var doc = document;
  var LOGO_SRC = 'data:image/webp;base64,' + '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';
  var STYLE_ID = '__lc_brand_local_style';
  var MENU_ID = '__lc_local_menu';
  var apiRoot = function () { return String(root.API_ROOT || '/music').replace(/\/$/, ''); };

  /* ---------- 品牌 LOGO 替换 ---------- */
  function applyLogo() {
    var notes = doc.querySelectorAll('.brand-note');
    for (var i = 0; i < notes.length; i++) {
      var n = notes[i];
      if (n.getAttribute('data-lc-logo') === '1') continue;
      n.setAttribute('data-lc-logo', '1');
      n.innerHTML = '<img class="lc-brand-logo" src="' + LOGO_SRC + '" alt="老陈音乐工具专业版" draggable="false">';
    }
  }

  /* ---------- 本地按钮合并 ---------- */
  function mergeLocalButtons() {
    var favs = doc.querySelectorAll('.quick-actions .btn-pill-fav');
    var colBtn = null, locBtn = null;
    for (var i = 0; i < favs.length; i++) {
      var b = favs[i];
      var oc = String(b.getAttribute('onclick') || '');
      if (oc.indexOf('openCollectionManager') !== -1) colBtn = b;
      if (oc.indexOf('openLocalMusicPage') !== -1) locBtn = b;
    }
    if (!colBtn || !locBtn) return;
    if (colBtn.getAttribute('data-lc-merged') === '1') return;

    /* 把"本地歌单"按钮改造成"本地音乐"合并按钮 */
    colBtn.setAttribute('data-lc-merged', '1');
    colBtn.setAttribute('title', '本地音乐 / 本地歌单');
    colBtn.innerHTML = '<i class="fa-solid fa-folder-open"></i> 本地音乐 <i class="fa-solid fa-caret-down lc-local-caret"></i>';
    colBtn.removeAttribute('onclick');
    colBtn.addEventListener('click', function (e) {
      e.preventDefault();
      e.stopPropagation();
      toggleMenu(colBtn);
    });
    /* 隐藏原"本地音乐"按钮 */
    locBtn.style.display = 'none';
    locBtn.setAttribute('data-lc-hidden-local', '1');
  }

  function ensureMenu() {
    var m = doc.getElementById(MENU_ID);
    if (m) return m;
    m = doc.createElement('div');
    m.id = MENU_ID;
    m.setAttribute('role', 'menu');
    m.innerHTML =
      '<button type="button" data-act="local" role="menuitem"><i class="fa-solid fa-music"></i><span>本地音乐</span><small>扫描并播放本机歌曲</small></button>' +
      '<button type="button" data-act="collection" role="menuitem"><i class="fa-solid fa-folder-open"></i><span>本地歌单</span><small>管理我的收藏歌单</small></button>';
    m.querySelector('[data-act="local"]').addEventListener('click', function (e) {
      e.stopPropagation();
      hideMenu();
      if (typeof root.openLocalMusicPage === 'function') root.openLocalMusicPage();
      else root.location.href = apiRoot() + '/local_music_page';
    });
    m.querySelector('[data-act="collection"]').addEventListener('click', function (e) {
      e.stopPropagation();
      hideMenu();
      if (typeof root.openCollectionManager === 'function') root.openCollectionManager();
      else root.location.href = apiRoot() + '/my_collections';
    });
    (doc.body || doc.documentElement).appendChild(m);
    doc.addEventListener('click', function (e) {
      if (m.classList.contains('show') && !m.contains(e.target)) hideMenu();
    }, true);
    return m;
  }
  function toggleMenu(anchor) {
    var m = ensureMenu();
    if (m.classList.contains('show')) { hideMenu(); return; }
    var r = anchor.getBoundingClientRect();
    m.style.top = (r.bottom + 6 + (root.scrollY || 0)) + 'px';
    m.style.left = (r.left + (root.scrollX || 0)) + 'px';
    m.classList.add('show');
  }
  function hideMenu() {
    var m = doc.getElementById(MENU_ID);
    if (m) m.classList.remove('show');
  }

  function injectStyle() {
    if (doc.getElementById(STYLE_ID)) return;
    var s = doc.createElement('style');
    s.id = STYLE_ID;
    s.textContent = [
      '.brand-note .lc-brand-logo{display:block;width:34px;height:34px;border-radius:50%;object-fit:cover;',
      'box-shadow:0 2px 10px rgba(var(--primary-rgb,16,185,129),.28);border:1px solid rgba(255,255,255,.35)}',
      '.brand-title-link:hover .lc-brand-logo{animation:lcLogoPop .45s cubic-bezier(.34,1.56,.64,1)}',
      '@keyframes lcLogoPop{0%{transform:rotate(0) scale(1)}55%{transform:rotate(-10deg) scale(1.1)}100%{transform:rotate(0) scale(1)}}',
      '.lc-local-caret{font-size:10px;opacity:.7;margin-left:2px;transition:transform .18s}',
      '.btn-pill-fav[data-lc-merged="1"] .lc-local-caret{transform:rotate(0)}',
      '#' + MENU_ID + '{position:absolute;z-index:80;min-width:180px;padding:6px;',
      'background:rgba(255,255,255,.98);backdrop-filter:blur(12px);',
      'border:1px solid var(--primary-border,#a7f3d0);border-radius:14px;',
      'box-shadow:0 12px 34px rgba(15,23,42,.20);display:none;flex-direction:column;gap:2px}',
      '#' + MENU_ID + '.show{display:flex;animation:lcMenuIn .18s ease-out both}',
      '@keyframes lcMenuIn{from{opacity:0;transform:translateY(-6px)}to{opacity:1;transform:none}}',
      '#' + MENU_ID + ' button{display:grid;grid-template-columns:22px 1fr;grid-template-rows:auto auto;',
      'column-gap:8px;align-items:center;text-align:left;padding:9px 11px;border:0;border-radius:10px;',
      'background:transparent;cursor:pointer;transition:background .15s,transform .15s}',
      '#' + MENU_ID + ' button:hover{background:rgba(var(--primary-rgb,16,185,129),.10);transform:translateX(2px)}',
      '#' + MENU_ID + ' button i{grid-row:1/3;font-size:16px;color:var(--primary-deep,#047857)}',
      '#' + MENU_ID + ' button span{font-size:13px;font-weight:700;color:var(--text-main,#1a202c)}',
      '#' + MENU_ID + ' button small{font-size:11px;color:var(--text-sub,#718096)}',
      '@media(prefers-reduced-motion:reduce){.brand-title-link:hover .lc-brand-logo{animation:none !important}}'
    ].join('\n');
    (doc.head || doc.documentElement).appendChild(s);
  }

  function refresh() { applyLogo(); mergeLocalButtons(); }
  function onReady() {
    injectStyle();
    refresh();
    try {
      var mo = new MutationObserver(function () {
        if (mo.__t) return;
        mo.__t = root.setTimeout(function () { mo.__t = 0; refresh(); }, 40);
      });
      mo.observe(doc.body || doc.documentElement, { childList: true, subtree: true });
    } catch (e) {}
  }
  if (doc.readyState === 'loading') doc.addEventListener('DOMContentLoaded', onReady);
  else onReady();
  root.BrandLocal = { refresh: refresh };
})(typeof globalThis !== 'undefined' ? globalThis : this);
