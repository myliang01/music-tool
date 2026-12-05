/* 老陈音乐工具 · 桌面宠物已迁移至启动器独立悬浮窗。
   此槽位保留 SakanaWidget 接口空实现，确保引擎内嵌页面不报错，页面内不再渲染任何宠物组件。 */
(function (root) {
  'use strict';
  var NOOP = function () { return this; };
  function SakanaWidget(opts) {
    this.opts = opts || {};
    this.domWrapper = null;
    this._dom = null;
    this._paused = false;
  }
  SakanaWidget.getCharacter = function (k) { return null; };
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
})(typeof globalThis !== 'undefined' ? globalThis : this);
