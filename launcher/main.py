"""老陈的音乐工具启动器入口

启动即进入后台守护：授权界面默认关闭，托盘常驻，引擎直接拉起。
仅当额度耗尽或用户主动打开时才显示界面。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from PyQt6.QtWidgets import QApplication  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    window = MainWindow()
    window.bootstrap()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
