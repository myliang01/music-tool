"""聚合授权中心 Python SDK

一套机器码、一个签发工具、所有软件共用。
"""
from .codec import LicenseError, build_payload, new_id, parse, sign
from .machine import get_machine_code, normalize_machine_code
from .manager import LicenseManager
from .products import ProductRegistry, registry

__version__ = "2.0.0"
__all__ = [
    "LicenseManager", "ProductRegistry", "registry", "get_machine_code",
    "normalize_machine_code", "build_payload", "sign", "parse", "LicenseError", "new_id",
]
