"""启动器主窗口：授权 / 额度 / 二维码 / 更新 / 启动原工具"""
import subprocess
import sys
from pathlib import Path

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QTextEdit, QGroupBox, QMessageBox, QFileDialog,
)

from core import license as lic
from core import usage as use
from core import updater
from core.config import APP_NAME, APP_VERSION, ENGINE_EXE, QR_PATH, CONTACT_HINT, APP_DIR


class UpdateWorker(QThread):
    done = pyqtSignal(object)

    def run(self):
        self.done.emit(updater.check_update())


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME}  v{APP_VERSION}  ·  老陈出品")
        self.setMinimumSize(760, 640)
        self._proc = None
        self._update_info = None
        self._build_ui()
        self.refresh()
        self._check_update()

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

        # 状态区
        self.lbl_status = QLabel()
        self.lbl_status.setStyleSheet(
            "background:#eef2ff;border:1px solid #c7d2fe;border-radius:8px;"
            "padding:10px 12px;font-size:13px;color:#1e293b;")
        self.lbl_status.setWordWrap(True)
        layout.addWidget(self.lbl_status)

        # 授权 + 二维码并排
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
        qr_tip = QLabel("微信扫码联系老陈\n购买授权 / 技术支持")
        qr_tip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        qr_tip.setStyleSheet("font-size:12px;color:#475569;")
        qr_layout.addWidget(qr_tip)
        btn_buy = QPushButton("联系作者（复制微信号）")
        btn_buy.clicked.connect(self.copy_wechat)
        qr_layout.addWidget(btn_buy)
        row.addWidget(qr_box, 1)
        layout.addLayout(row)

        # 额度说明
        self.lbl_quota = QLabel()
        self.lbl_quota.setWordWrap(True)
        self.lbl_quota.setStyleSheet("font-size:13px;color:#0f172a;")
        layout.addWidget(self.lbl_quota)

        # 日志
        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(120)
        layout.addWidget(self.log)

        # 启动按钮
        btn_launch = QPushButton("启动音乐工具")
        btn_launch.setStyleSheet(
            "background:#2563eb;color:white;font-size:15px;font-weight:700;"
            "padding:10px;border-radius:8px;")
        btn_launch.clicked.connect(self.launch_engine)
        layout.addWidget(btn_launch)

        btn_check = QPushButton("检查更新")
        btn_check.clicked.connect(self._check_update)
        layout.addWidget(btn_check)

    # ---------- 行为 ----------
    def log_line(self, text):
        self.log.append(text)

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
        if s["unlimited"] or s["remaining"] == "∞":
            self.lbl_quota.setText("🎵 下载额度：不限（全功能）")
        else:
            hint = CONTACT_HINT if s["remaining"] == 0 else "超出后微信扫码联系作者即可购买授权。"
            self.lbl_quota.setText(
                f"🎵 下载额度：已用 {s['used']} 首 / 免费 {s['limit']} 首，"
                f"剩余 {s['remaining']} 首。{hint}")
        self.machine_edit.setText(lic.machine_code())

    def copy_machine(self):
        from PyQt6.QtWidgets import QApplication
        QApplication.clipboard().setText(lic.machine_code())
        self.log_line("机器码已复制。")

    def copy_wechat(self):
        from PyQt6.QtWidgets import QApplication
        QApplication.clipboard().setText("老陈")
        self.log_line("微信号「老陈」已复制，请在微信中添加并联系作者。")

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
        else:
            QMessageBox.warning(self, "激活失败", info.get("reason") or "授权码无效")
            self.log_line("授权激活失败：" + str(info.get("reason", "")))
        self.refresh()

    def clear_license(self):
        if QMessageBox.question(self, "确认", "确定清除本机授权码？清除后将回到试用模式。") \
                == QMessageBox.StandardButton.Yes:
            lic.clear()
            self.log_line("已清除授权码。")
            self.refresh()

    def launch_engine(self):
        if not ENGINE_EXE.exists():
            QMessageBox.critical(self, "错误", f"找不到主程序：{ENGINE_EXE}")
            return
        allowed, msg = use.can_download()
        if not allowed:
            QMessageBox.warning(self, "额度已用完", msg)
            return
        try:
            self._proc = subprocess.Popen([str(ENGINE_EXE)], cwd=str(ENGINE_EXE.parent))
            self.log_line("音乐工具已启动，下载达到免费上限时请购买授权。")
        except Exception as exc:
            QMessageBox.critical(self, "启动失败", str(exc))

    def _check_update(self):
        self.log_line("正在检查更新…")
        self._worker = UpdateWorker()
        self._worker.done.connect(self._on_update)
        self._worker.start()

    def _on_update(self, info):
        if not info:
            self.log_line("当前已是最新版本，或暂时无法连接更新源。")
            return
        self._update_info = info
        ver = info.get("version", "")
        notes = info.get("notes", "")
        ret = QMessageBox.information(
            self, "发现新版本",
            f"发现新版本 v{ver}\n\n{notes}\n\n点击“打开下载页”获取新版安装包。",
            QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel)
        if ret == QMessageBox.StandardButton.Ok:
            import webbrowser
            webbrowser.open(info.get("download_url", ""))
