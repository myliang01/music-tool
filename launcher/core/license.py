"""授权状态封装：产品 mu、无账号、专属机器码"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from license_sdk import LicenseManager  # noqa: E402
from license_sdk.machine import get_machine_code  # noqa: E402
from license_sdk.products import registry  # noqa: E402

from .config import LICENSE_DIR, PRODUCT_ID

_mgr = LicenseManager(PRODUCT_ID, store_dir=LICENSE_DIR)


def machine_code():
    return _mgr.get_machine_code()


def current():
    """当前生效授权信息（含 limits / unlimited / label）"""
    return _mgr.current()


def limits_text(info=None):
    info = info or current()
    if info.get("unlimited"):
        return "全功能 · 不限下载数量"
    downloads = int(info.get("limits", {}).get("downloads", 20))
    return f"免费下载 {downloads} 首" if downloads > 0 else "不限下载数量"


def activate(key):
    """验证并写入授权码；返回 (是否成功, 信息)"""
    info = _mgr.verify_key(str(key or "").strip())
    if not info.get("valid"):
        return False, info
    _mgr.write_key(str(key).strip())
    return True, info


def clear():
    _mgr.clear()


def quota(info=None):
    """可用下载额度：None 表示不限"""
    info = info or current()
    if info.get("unlimited"):
        return None
    value = int(info.get("limits", {}).get("downloads", 20))
    return value if value > 0 else None


def product_name():
    return registry().name(PRODUCT_ID)
