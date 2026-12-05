"""路径与常量配置

启动器为唯一受控入口：原工具 exe 放在 _engine/ 子目录，
启动器 exe 位于外层，用户看到的只有启动器。
"""
import sys
from pathlib import Path

PRODUCT_ID = "mu"
APP_NAME = "老陈的音乐工具"
APP_VERSION = "1.3.0"
AUTHOR = "老陈"
CONTACT_HINT = "免费额度已用完，请微信扫码联系作者购买授权，激活后可不限量下载。"

if getattr(sys, "frozen", False):
    APP_DIR = Path(sys.executable).resolve().parent
    BASE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))
else:
    APP_DIR = Path(__file__).resolve().parent.parent
    BASE_DIR = APP_DIR

ENGINE_DIR = APP_DIR / "_engine"
ENGINE_EXE = ENGINE_DIR / "老陈的音乐工具.exe"
ENGINE_DATA = ENGINE_DIR / "music-dl" / "data"
DOWNLOAD_DIR = ENGINE_DATA / "downloads"
QR_PATH = BASE_DIR / "assets" / "wechat_qr.png"
USAGE_PATH = APP_DIR / "usage.json"
UPDATE_CONFIG = APP_DIR / "update.json"
LICENSE_DIR = APP_DIR / ".license"
