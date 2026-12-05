"""路径与常量配置

启动器为唯一受控入口：原工具引擎以无扩展名数据文件隐藏在 _engine/，
用户无法直接双击运行；启动器复制到临时目录后以进程方式拉起。
"""
import os
import sys
from pathlib import Path

PRODUCT_ID = "mu"
APP_NAME = "老陈的音乐工具"
APP_VERSION = "1.8.1"
AUTHOR = "老陈"
WECHAT_ID = "老陈"
CONTACT_HINT = "免费额度已用完，请微信扫码联系作者购买授权，激活后可不限量下载。"

if getattr(sys, "frozen", False):
    APP_DIR = Path(sys.executable).resolve().parent
    BASE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))
else:
    APP_DIR = Path(__file__).resolve().parent.parent
    BASE_DIR = APP_DIR

ENGINE_DIR = APP_DIR / "_engine"
# 引擎本体：交付时为无扩展名数据文件，用户无法直接运行
ENGINE_EXE = ENGINE_DIR / "engine.dat"
# 兼容旧版本的可执行文件名（升级时自动改名）
ENGINE_LEGACY = ENGINE_DIR / "老陈的音乐工具.exe"

# 原工具默认数据目录（实测：exe 同目录 data/，配置库 data/settings.db）
ENGINE_DATA = ENGINE_DIR / "data"
DOWNLOAD_DIR = ENGINE_DATA / "downloads"
SETTINGS_DB = ENGINE_DATA / "settings.db"

QR_PATH = BASE_DIR / "assets" / "wechat_qr.png"
LICENSE_DIR = APP_DIR / ".license"

# 计数多副本：安装目录 + 隐藏文件 + APPDATA + LOCALAPPDATA + ProgramData + 注册表。
# 只要同一台机器（同一机器码）任一副本存在，重装/换目录安装都无法刷免费额度。
USAGE_PATH = APP_DIR / "usage.json"
USAGE_MIRROR_DIR = Path(os.environ.get("APPDATA", str(APP_DIR))) / "LaoChenMusic"
USAGE_MIRROR = USAGE_MIRROR_DIR / "usage.json"
USAGE_HIDDEN = APP_DIR / ".usage"
USAGE_LOCAL = Path(os.environ.get("LOCALAPPDATA", str(APP_DIR))) / "LaoChenMusic" / "usage.json"
USAGE_PROGRAM = Path(os.environ.get("PROGRAMDATA", str(APP_DIR))) / "LaoChenMusic" / "usage.json"
REG_PATH = r"Software\LaoChen\MusicTool"
REG_NAME = "Usage"

UPDATE_CONFIG = APP_DIR / "update.json"
LOG_PATH = APP_DIR / "launcher.log"

# 监控周期（毫秒）
MONITOR_MS = 3000
GUARD_MS = 5000
# 单用户免费下载上限（与 products.json 中 mu.trial_limits.downloads 保持一致）
FREE_LIMIT = 20
