"""启动器主窗口：后台守护 + 授权中心 + 额度耗尽处理 + 可见的更新流程"""
import os
import subprocess
import sys
from pathlib import Path

from PyQt6.QtCore import Qt, QThread, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QAction, QDesktopServices, QIcon, QPixmap, QPainter, QColor, QFont
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QTextEdit, QGroupBox, QMessageBox, QDialog, QSystemTrayIcon,
    QMenu, QProgressDialog,
)

from core import license as lic
from core import usage as use
from core import updater
from core import guard
from core.clip_bridge import start_clip_bridge
from ui.pet import DesktopPet
from ui.music_panel import MusicPanel
from core.config import (
    APP_NAME, APP_VERSION, QR_PATH, CONTACT_HINT, WECHAT_ID,
    APP_DIR, MONITOR_MS, GUARD_MS, FREE_LIMIT,
)


class HintToast(QWidget):
    """桌面右下角提示卡：不依赖系统通知，点击可打开授权中心，定时消失。"""

    def __init__(self, title, body, on_click=None, duration=9000, parent=None):
        super().__init__(parent)
        from PyQt6.QtWidgets import QApplication
        self._on_click = on_click
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool)
        self.setFixedWidth(370)
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(6)
        self.setStyleSheet(
            "HintToast{background:#fff;border:2px solid #2563eb;"
            "border-radius:10px;}"
            "QLabel{color:#1e293b;}")

        head = QLabel(f"🐱 {title}")
        head.setStyleSheet("font-size:15px;font-weight:700;color:#1d4ed8;")
        root.addWidget(head)

        text = QLabel(body)
        text.setWordWrap(True)
        text.setStyleSheet("font-size:12px;line-height:150%;")
        root.addWidget(text)

        foot = QLabel("点击此卡片打开授权中心 · 稍后自动消失")
        foot.setStyleSheet("font-size:11px;color:#64748b;")
        root.addWidget(foot)

        screen = QApplication.primaryScreen().availableGeometry()
        self.adjustSize()
        self.move(screen.right() - self.width() - 24,
                  screen.bottom() - self.height() - 48)
        QTimer.singleShot(duration, self.close)

    def mousePressEvent(self, event):
        if self._on_click:
            self._on_click()
        self.close()


class UpdateWorker(QThread):
    done = pyqtSignal(tuple)

    def run(self):
        try:
            self.done.emit(updater.check_update())
        except Exception as exc:
            self.done.emit(("failed", {"errors": [str(exc)]}))


class DownloadWorker(QThread):
    progress = pyqtSignal(int)
    detail = pyqtSignal(str)
    done = pyqtSignal(object)

    def __init__(self, info, parent=None):
        super().__init__(parent)
        self.info = info
        self.cancelled = False

    def run(self):
        try:
            path = updater.download_update(
                self.info, str(APP_DIR / "updates"),
                progress=self.progress.emit,
                detail=self.detail.emit,
                should_cancel=lambda: self.cancelled)
            self.done.emit(path)
        except Exception as exc:
            guard.log(f"下载线程异常：{type(exc).__name__} {exc}")
            self.done.emit(None)


class QuotaDialog(QDialog):
    """额度耗尽弹窗：仅「联系作者」与「关闭并删除」两个选项。"""

    def __init__(self, parent, message, used_count):
        super().__init__(parent)
        self.choice = None
        self.setWindowTitle("免费额度已用完")
        self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
        self.setMinimumSize(500, 640)
        layout = QVBoxLayout(self)

        title = QLabel("🎵 免费下载额度已用完")
        title.setStyleSheet("font-size:18px;font-weight:700;color:#b91c1c;")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        body = QLabel(message + f"\n\n当前已下载 {used_count} 首，免费上限 {FREE_LIMIT} 首。")
        body.setWordWrap(True)
        body.setStyleSheet("font-size:13px;color:#334155;")
        layout.addWidget(body)

        if QR_PATH.exists():
            pix = QPixmap(str(QR_PATH)).scaled(
                165, 165, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation)
            qr = QLabel()
            qr.setPixmap(pix)
            qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(qr)

        tip = QLabel(f"微信扫码联系老陈（微信号：{WECHAT_ID}）")
        tip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tip.setStyleSheet("font-size:12px;color:#475569;")
        layout.addWidget(tip)

        plan = QGroupBox("授权说明与售后服务")
        plan_layout = QVBoxLayout(plan)
        plan_text = QLabel(
            "• 授权费用 20 元，终身授权，激活后下载不限量\n"
            "• 免费享受后续版本更新服务\n"
            "• 使用中的问题或功能建议，可随时微信沟通\n"
            "• 非重大结构调整与小众功能定制，免费提供\n"
            "• 特定功能或服务，按实际工程量商议费用")
        plan_text.setWordWrap(True)
        plan_text.setStyleSheet(
            "font-size:12px;color:#1e293b;line-height:150%;padding:2px 4px;")
        plan_layout.addWidget(plan_text)
        layout.addWidget(plan)

        row = QHBoxLayout()
        btn_contact = QPushButton("联系作者购买授权")
        btn_contact.setStyleSheet(
            "background:#2563eb;color:white;font-size:14px;font-weight:700;padding:9px;")
        btn_contact.clicked.connect(self._contact)
        btn_delete = QPushButton("关闭并删除超限文件")
        btn_delete.setStyleSheet(
            "background:#dc2626;color:white;font-size:14px;font-weight:700;padding:9px;")
        btn_delete.clicked.connect(self._delete)
        row.addWidget(btn_contact)
        row.addWidget(btn_delete)
        layout.addLayout(row)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            return
        super().keyPressEvent(event)

    def _contact(self):
        from PyQt6.QtWidgets import QApplication
        QApplication.clipboard().setText(WECHAT_ID)
        self.choice = "contact"
        self.accept()

    def _delete(self):
        self.choice = "delete"
        self.accept()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME}  v{APP_VERSION}  ·  老陈出品")
        self.setMinimumSize(760, 620)
        self._proc = None
        self._update_info = None
        self._quota_shown = False
        # 引擎退出后启动器是否跟随退出（托盘图标随之消失）
        self._auto_quit_on_engine_exit = False
        self._quit_pending = False
        self._pet = None  # 独立桌面宠物悬浮窗
        self._music_panel = None  # 音乐资讯面板
        self._clip_port = start_clip_bridge()  # 右键粘贴：本机剪贴板桥
        self._build_ui()
        self._build_tray()
        self.refresh()

    # ---------- 启动流程 ----------

    def bootstrap(self):
        """启动器入口：隐藏授权界面，直接拉起引擎并进入后台守护。"""
        guard.prepare_engine()
        rogues = guard.rogue_pids()
        if rogues:
            n = guard.kill_pids(rogues)
            self.log_line(f"已拦截 {n} 个非启动器拉起的引擎进程。")

        allowed, msg = use.can_download()
        if allowed:
            self.start_engine()
            self.hide()
            # 试用用户的轻量授权提醒：托盘气泡，不打断音乐工具
            QTimer.singleShot(2500, self._show_startup_hint)
        else:
            self.show()
            self._show_quota_dialog(msg)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._monitor)
        self._timer.start(MONITOR_MS)
        self._guard_timer = QTimer(self)
        self._guard_timer.timeout.connect(self._guard_check)
        self._guard_timer.start(GUARD_MS)
        QTimer.singleShot(1500, lambda: self._check_update(manual=False))

    # ---------- UI ----------

    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(10)

        title = QLabel(f"{APP_NAME}  专业版")
        title.setStyleSheet("font-size:20px;font-weight:700;color:#0f172a;")
        subtitle = QLabel("多音源无损音乐下载 · 直播 OBS 歌词字幕 · 制作人：老陈")
        subtitle.setStyleSheet("color:#64748b;font-size:12px;")
        layout.addWidget(title)
        layout.addWidget(subtitle)

        self.lbl_status = QLabel()
        self.lbl_status.setStyleSheet(
            "background:#eef2ff;border:1px solid #c7d2fe;border-radius:8px;"
            "padding:10px 12px;font-size:13px;color:#1e293b;")
        self.lbl_status.setWordWrap(True)
        layout.addWidget(self.lbl_status)

        row = QHBoxLayout()
        auth = QGroupBox("机器码授权（无账号）")
        auth_layout = QVBoxLayout(auth)
        auth_layout.addWidget(QLabel("本软件专属机器码（发给作者签发授权码）："))
        self.machine_edit = QLineEdit()
        self.machine_edit.setReadOnly(True)
        self.machine_edit.setStyleSheet("font-family:Consolas;font-size:13px;")
        auth_layout.addWidget(self.machine_edit)
        btn_copy = QPushButton("复制机器码")
        btn_copy.clicked.connect(self.copy_machine)
        auth_layout.addWidget(btn_copy)
        auth_layout.addWidget(QLabel("授权码："))
        self.key_edit = QLineEdit()
        self.key_edit.setPlaceholderText("粘贴 LA2. 开头的授权码")
        auth_layout.addWidget(self.key_edit)
        btn_row = QHBoxLayout()
        btn_activate = QPushButton("激活授权")
        btn_activate.clicked.connect(self.activate)
        btn_clear = QPushButton("清除授权")
        btn_clear.clicked.connect(self.clear_license)
        btn_row.addWidget(btn_activate)
        btn_row.addWidget(btn_clear)
        auth_layout.addLayout(btn_row)
        row.addWidget(auth, 3)

        qr_box = QGroupBox("联系作者")
        qr_layout = QVBoxLayout(qr_box)
        self.qr_label = QLabel()
        self.qr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if QR_PATH.exists():
            pix = QPixmap(str(QR_PATH)).scaled(
                150, 150, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation)
            self.qr_label.setPixmap(pix)
        else:
            self.qr_label.setText("（二维码图片缺失）")
        qr_layout.addWidget(self.qr_label)
        qr_tip = QLabel(f"微信扫码联系老陈\n微信号：{WECHAT_ID}\n购买授权 / 技术支持")
        qr_tip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        qr_tip.setStyleSheet("font-size:12px;color:#475569;")
        qr_layout.addWidget(qr_tip)
        btn_buy = QPushButton("联系作者（复制微信号）")
        btn_buy.clicked.connect(self.copy_wechat)
        qr_layout.addWidget(btn_buy)
        row.addWidget(qr_box, 1)
        layout.addLayout(row)

        self.lbl_quota = QLabel()
        self.lbl_quota.setWordWrap(True)
        self.lbl_quota.setStyleSheet("font-size:13px;color:#0f172a;")
        layout.addWidget(self.lbl_quota)

        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(110)
        layout.addWidget(self.log)

        btn_row2 = QHBoxLayout()
        btn_launch = QPushButton("启动音乐工具")
        btn_launch.setStyleSheet(
            "background:#2563eb;color:white;font-size:14px;font-weight:700;padding:9px;")
        btn_launch.clicked.connect(self.start_engine)
        btn_check = QPushButton("检查 / 下载更新")
        btn_check.clicked.connect(lambda: self._check_update(manual=True))
        btn_news = QPushButton("音乐资讯")
        btn_news.setStyleSheet(
            "background:#0891b2;color:white;font-weight:700;padding:9px;")
        btn_news.clicked.connect(self.show_music_panel)
        btn_row2.addWidget(btn_launch)
        btn_row2.addWidget(btn_news)
        btn_row2.addWidget(btn_check)
        layout.addLayout(btn_row2)

    def _make_note_icon(self):
        """自绘音符图标，替代系统「电脑」图标。"""
        pix = QPixmap(64, 64)
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # 蓝色圆底
        painter.setBrush(QColor("#2563eb"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(4, 4, 56, 56)
        # 白色音符 ♪
        painter.setPen(QColor("#ffffff"))
        font = QFont("Segoe UI Symbol", 40)
        painter.setFont(font)
        painter.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, "♪")
        painter.end()
        return QIcon(pix)

    def _build_tray(self):
        icon = self._make_note_icon()
        self.setWindowIcon(icon)
        self.tray = QSystemTrayIcon(icon, self)
        self.tray.setToolTip(f"{APP_NAME} · 老陈出品")
        menu = QMenu()
        act_auth = QAction("打开授权中心", menu)
        act_auth.triggered.connect(self.show_center)
        act_launch = QAction("启动音乐工具", menu)
        act_launch.triggered.connect(self.start_engine)
        act_pet = QAction("显示桌面宠物", menu)
        act_pet.triggered.connect(self.toggle_pet)
        self._tray_pet_action = act_pet
        act_news = QAction("音乐资讯（歌手/新歌/抖音热歌）", menu)
        act_news.triggered.connect(self.show_music_panel)
        act_update = QAction("检查更新 / 下载安装新版本", menu)
        act_update.triggered.connect(lambda: self._check_update(manual=True))
        act_quit = QAction("退出", menu)
        act_quit.triggered.connect(self.quit_app)
        menu.addAction(act_auth)
        menu.addAction(act_launch)
        menu.addAction(act_pet)
        menu.addAction(act_news)
        menu.addAction(act_update)
        menu.addSeparator()
        menu.addAction(act_quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.messageClicked.connect(self.show_center)
        self.tray.show()

    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.show_center()

    # ---------- 启动时的轻量授权提醒 ----------

    def _show_startup_hint(self):
        """试用用户启动后在桌面右下角显示提示卡，不依赖系统通知权限。"""
        info = lic.current()
        if info.get("valid") and not info.get("is_default"):
            return  # 已授权用户不提醒
        s = use.summary(info)
        if s["unlimited"]:
            return
        body = (
            f"当前为试用模式：已用 {s['used']} / 免费 {s['limit']} 首，"
            f"剩余 {s['remaining']} 首。\n"
            "微信扫码联系老陈购买终身授权（20 元），激活后不限量下载。"
        )
        self._toast = HintToast(
            f"{APP_NAME} · 试用提醒", body,
            on_click=self.show_center, duration=9000)
        self._toast.show()
        self.log_line("已在桌面右下角显示试用额度提示卡。")

    def show_center(self):
        # 用户主动打开授权中心，说明仍需操作，取消引擎退出后的跟随退出
        if self._quit_pending:
            self._quit_pending = False
            self.log_line("已取消自动退出（用户打开授权中心）。")
        self.refresh()
        self.show()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event):
        event.ignore()
        self.hide()

    def log_line(self, text):
        self.log.append(text)
        guard.log(text)

    def refresh(self):
        info = lic.current()
        s = use.summary(info)
        if info.get("valid") and not info.get("is_default"):
            state = "✅ 已授权：" + info.get("label", "")
        else:
            state = "🆓 试用模式（未授权）"
        self.lbl_status.setText(
            f"{state}\n"
            f"产品：{lic.product_name()}   授权类型：{info.get('label', '')}   "
            f"机器码：{lic.machine_code()}")
        if s["unlimited"]:
            self.lbl_quota.setText("🎵 下载额度：不限（全功能）")
        else:
            hint = CONTACT_HINT if s["remaining"] == 0 else "超出后微信扫码联系作者即可购买授权。"
            self.lbl_quota.setText(
                f"🎵 下载额度：已用 {s['used']} 首 / 免费 {s['limit']} 首，"
                f"剩余 {s['remaining']} 首。{hint}")
        self.machine_edit.setText(lic.machine_code())

    # ---------- 行为 ----------

    def start_engine(self):
        allowed, msg = use.can_download()
        if not allowed:
            self.show_center()
            self._show_quota_dialog(msg)
            return False
        if self._proc is not None and self._proc.poll() is None:
            self.log_line("音乐工具已在运行。")
            return True
        self._proc, err = guard.spawn_engine()
        if err:
            QMessageBox.critical(self, "启动失败", err)
            return False
        self.log_line("音乐工具已启动。免费额度用尽时会自动提示。")
        self._auto_quit_on_engine_exit = True
        self._ensure_pet()  # 桌面宠物随音乐工具一起出现
        self.hide()
        return True

    def _monitor(self):
        if self._proc is not None and self._proc.poll() is not None:
            self.log_line("音乐工具已关闭，授权中心将一并退出。")
            self._proc = None
            # 引擎自然退出 → 启动器跟随退出，托盘图标消失。
            # 延迟 1.5 秒，避免引擎异常重启时误杀，同时给用户看到日志的机会。
            if self._auto_quit_on_engine_exit and not self._quit_pending:
                self._quit_pending = True
                QTimer.singleShot(1500, self._follow_engine_exit)
        if self._proc is not None:
            allowed, msg = use.can_download()
            if not allowed:
                guard.stop_engine(self._proc)
                self._proc = None
                self._show_quota_dialog(msg)

    def _guard_check(self):
        allowed_pid = self._proc.pid if self._proc is not None else None
        rogues = guard.rogue_pids(allowed_pid)
        if rogues:
            n = guard.kill_pids(rogues)
            self.log_line(f"守护程序终止了 {n} 个绕过启动器的引擎进程。")

    def _show_quota_dialog(self, msg):
        if self._quota_shown:
            return
        self._quota_shown = True
        try:
            dlg = QuotaDialog(self, msg, use.used())
            dlg.exec()
            if dlg.choice == "contact":
                self.log_line(f"微信号 {WECHAT_ID} 已复制，请用微信联系作者。")
                QMessageBox.information(
                    self, "联系作者",
                    f"微信号「{WECHAT_ID}」已复制到剪贴板。\n"
                    "扫码或添加微信购买授权后，打开授权中心粘贴授权码激活。")
            elif dlg.choice == "delete":
                # 点击即执行：删除超限文件并退出，不再弹出二次确认框
                removed = use.purge_excess()
                msg = f"音乐工具已关闭，已自动删除 {removed} 个超出免费额度的音频文件。"
                self.log_line(msg)
                self.tray.showMessage(
                    "已关闭并清理", msg,
                    QSystemTrayIcon.MessageIcon.Information, 4000)
                QTimer.singleShot(1200, self.quit_app)
        finally:
            self._quota_shown = False

    def copy_machine(self):
        from PyQt6.QtWidgets import QApplication
        QApplication.clipboard().setText(lic.machine_code())
        self.log_line("机器码已复制。")

    def copy_wechat(self):
        from PyQt6.QtWidgets import QApplication
        QApplication.clipboard().setText(WECHAT_ID)
        self.log_line(f"微信号「{WECHAT_ID}」已复制。")

    def activate(self):
        key = self.key_edit.text().strip()
        if not key:
            QMessageBox.warning(self, "提示", "请先粘贴授权码。")
            return
        ok, info = lic.activate(key)
        if ok:
            use.sync(info)
            QMessageBox.information(self, "激活成功", f"授权已生效：{info.get('label')}")
            self.log_line("授权激活成功：" + info.get("label", ""))
            self.key_edit.clear()
            self.start_engine()
        else:
            QMessageBox.warning(self, "激活失败", info.get("reason") or "授权码无效")
            self.log_line("授权激活失败：" + str(info.get("reason", "")))
        self.refresh()

    def clear_license(self):
        if QMessageBox.question(self, "确认", "确定清除本机授权码？清除后将回到试用模式。") \
                == QMessageBox.StandardButton.Yes:
            guard.stop_engine(self._proc)
            self._proc = None
            lic.clear()
            self.log_line("已清除授权码。")
            self.refresh()

    # ---------- 更新 ----------

    def _check_update(self, manual=False):
        if manual:
            self.log_line("正在检查更新…")
        self._worker = UpdateWorker()
        self._worker.done.connect(lambda r: self._on_update(r, manual))
        self._worker.start()

    def _on_update(self, result, manual=False):
        status, info = result
        if status == "latest":
            text = f"当前已是最新版本（v{APP_VERSION}）。"
            self.log_line(text)
            if manual:
                QMessageBox.information(self, "检查更新", text)
            return
        if status == "failed":
            errors = "\n".join((info or {}).get("errors", [])[:3])
            text = "更新源均不可达，请检查网络。\n" + errors
            self.log_line(text)
            if manual:
                QMessageBox.warning(self, "检查更新失败", text)
            return

        self._update_info = info
        self.show()  # 启动器平时隐藏，先显示窗口，保证更新对话框可见
        self.raise_()
        ver = info.get("version", "")
        notes = info.get("notes", "")
        size_mb = (int(info.get("size") or 0) // (1024 * 1024)) or "约 55"
        ret = QMessageBox.information(
            self, f"发现新版本 v{ver}",
            f"{notes}\n\n安装包大小约 {size_mb} MB，下载完成后可一键自动安装。"
            "授权、额度记录和已下载歌曲都会保留。\n\n现在下载并安装吗？",
            QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Ok)
        if ret == QMessageBox.StandardButton.Ok:
            self._download_update(info)

    def _download_update(self, info):
        self.show()  # 确保进度和结果对话框可见（启动器平时在托盘后台）
        self.raise_()
        self.log_line("正在下载更新包（自动选择最快下载源）…")
        self._dl_dialog = QProgressDialog("正在准备下载…", "取消", 0, 100, self)
        self._dl_dialog.setWindowTitle("下载更新")
        self._dl_dialog.setWindowModality(Qt.WindowModality.WindowModal)
        self._dl_dialog.setMinimumDuration(0)
        self._dl_dialog.setValue(0)
        self._dl_worker = DownloadWorker(info, self)
        self._dl_worker.progress.connect(self._dl_dialog.setValue)
        self._dl_worker.detail.connect(self._dl_dialog.setLabelText)
        self._dl_worker.detail.connect(self.log_line)
        self._dl_worker.done.connect(self._on_downloaded)
        self._dl_dialog.canceled.connect(self._cancel_download)
        self._dl_worker.start()

    def _cancel_download(self):
        if getattr(self, "_dl_worker", None):
            self._dl_worker.cancelled = True
            self.log_line("已请求取消下载。")

    def _on_downloaded(self, path):
        dlg = getattr(self, "_dl_dialog", None)
        if dlg is not None:
            dlg.close()
            dlg.deleteLater()
            self._dl_dialog = None
        if not path:
            QMessageBox.warning(
                self, "下载失败",
                "所有下载源均失败。\n" + (updater.LAST_ERROR or "请检查网络后重试。") +
                "\n\n也可稍后从托盘菜单重新检查更新。")
            self.log_line("更新包下载失败：" + (updater.LAST_ERROR or "未知原因"))
            return
        ret = QMessageBox.question(
            self, "更新包已下载",
            f"安装包已保存到：\n{path}\n\n"
            "现在一键安装？安装时软件会退出，完成后自动打开新版本。\n"
            "授权码、额度记录和已下载歌曲都会保留。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes)
        if ret == QMessageBox.StandardButton.Yes:
            try:
                updater.install_package(path, APP_DIR, pid=os.getpid())
                self.log_line("正在安装更新，软件即将退出并自动重启…")
                QMessageBox.information(
                    self, "正在安装更新",
                    "软件即将退出，安装完成后会自动打开新版本。请稍候。")
                QTimer.singleShot(600, self.quit_app)
            except Exception as exc:
                QMessageBox.warning(self, "安装失败", f"{exc}\n安装包已保留，可手动解压覆盖。")
        else:
            QMessageBox.information(
                self, "手动安装提示",
                "安装包所在文件夹即将打开。\n\n"
                "若选择手动解压覆盖，请务必先在托盘图标点「退出」，"
                "等软件完全关闭后再解压覆盖；否则正在运行的程序文件不会被替换，"
                "版本看起来就没有升级。建议重新检查更新并选择「一键安装」。")
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))

    # ---------- 桌面宠物 ----------

    def _ensure_pet(self):
        if self._pet is None:
            self._pet = DesktopPet()
            self.log_line("桌面宠物已上桌：拖拽抛投、右键换性格、闲置会打盹。")
        if not self._pet.isVisible():
            self._pet.show()
        if self._tray_pet_action:
            self._tray_pet_action.setText("隐藏桌面宠物")

    def toggle_pet(self):
        if self._pet is None or not self._pet.isVisible():
            self._ensure_pet()
        else:
            self._pet.hide()
            if self._tray_pet_action:
                self._tray_pet_action.setText("显示桌面宠物")

    # ---------- 音乐资讯面板 ----------

    def show_music_panel(self):
        if self._music_panel is None:
            self._music_panel = MusicPanel(ensure_engine=self.start_engine)
        self._music_panel.show()
        self._music_panel.raise_()
        self._music_panel.activateWindow()
        # 用户正在资讯面板操作，取消引擎退出后的跟随退出
        if self._quit_pending:
            self._quit_pending = False

    # ---------- 退出 ----------

    def _follow_engine_exit(self):
        """引擎退出后的跟随退出：若期间用户又启动引擎或打开授权中心，则取消退出。"""
        # 延迟期间用户主动打开了授权中心（show_center 会清掉标志），取消退出
        if not self._quit_pending:
            return
        if self._proc is not None and self._proc.poll() is None:
            self.log_line("检测到引擎已重新启动，取消自动退出。")
            self._quit_pending = False
            return
        self.quit_app()

    def quit_app(self):
        guard.stop_engine(self._proc)
        self._proc = None
        if self._music_panel is not None:
            try:
                self._music_panel.close()
            except Exception:
                pass
            self._music_panel = None
        if self._pet is not None:
            try:
                self._pet.close()
            except Exception:
                pass
            self._pet = None
        self.tray.hide()
        from PyQt6.QtWidgets import QApplication
        QApplication.quit()
