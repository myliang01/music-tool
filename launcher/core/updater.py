"""在线更新检查：读取 exe 同目录 update.json，拉取 version.json 对比版本"""
import json
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit, quote

import requests

from .config import APP_VERSION, UPDATE_CONFIG


def version_tuple(v):
    try:
        return tuple(int(x) for x in str(v).strip().lstrip("v").split("."))
    except Exception:
        return (0,)


def load_base_url():
    try:
        data = json.loads(UPDATE_CONFIG.read_text(encoding="utf-8"))
        url = str(data.get("base_url", "")).strip()
        return url if url.startswith(("http://", "https://")) else ""
    except Exception:
        return ""


def _url_for(base, name):
    parts = urlsplit(base)
    path = parts.path.rstrip("/") + "/" + quote(name)
    return urlunsplit((parts.scheme, parts.netloc, path, parts.query, parts.fragment))


def check_update(timeout=6):
    """返回新版本 dict 或 None（离线/已是最新静默忽略）"""
    base = load_base_url()
    if not base:
        return None
    try:
        resp = requests.get(_url_for(base, "version.json"), timeout=timeout)
        resp.raise_for_status()
        info = resp.json()
        if version_tuple(info.get("version", "")) <= version_tuple(APP_VERSION):
            return None
        pkg = str(info.get("package", "")).strip()
        info["download_url"] = _url_for(base, pkg) if pkg else info.get("download_url", base)
        return info
    except Exception:
        return None
