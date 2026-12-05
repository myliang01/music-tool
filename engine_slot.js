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
