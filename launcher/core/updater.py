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


DEFAULT_SOURCES = [
    "https://cdn.jsdelivr.net/gh/myliang01/music-tool@main/update-hub",
    "https://raw.githubusercontent.com/myliang01/music-tool/main/update-hub",
]


def load_base_urls():
    """返回更新源列表：优先 exe 旁 update.json，其次内置 CDN 源"""
    urls = []
    try:
        data = json.loads(UPDATE_CONFIG.read_text(encoding="utf-8"))
        for key in ("base_url", "base_urls"):
            value = data.get(key, [])
            if isinstance(value, str):
                urls.append(value)
            elif isinstance(value, list):
                urls.extend([str(x) for x in value])
    except Exception:
        pass
    urls.extend(DEFAULT_SOURCES)
    result = []
    for url in urls:
        url = str(url).strip()
        if url.startswith(("http://", "https://")) and url not in result:
            result.append(url)
    return result


def _url_for(base, name):
    parts = urlsplit(base)
    path = parts.path.rstrip("/") + "/" + quote(name)
    return urlunsplit((parts.scheme, parts.netloc, path, parts.query, parts.fragment))


def check_update(timeout=6):
    """返回新版本 dict 或 None（离线/已是最新静默忽略）
    依次尝试多个更新源，任一可达即返回；安装包始终指向 GitHub Release。
    """
    for base in load_base_urls():
        try:
            resp = requests.get(_url_for(base, "version.json"), timeout=timeout)
            resp.raise_for_status()
            info = resp.json()
            if version_tuple(info.get("version", "")) <= version_tuple(APP_VERSION):
                return None
            pkg = str(info.get("package", "")).strip()
            if pkg:
                info["download_url"] = (
                    "https://github.com/myliang01/music-tool/releases/latest")
            else:
                info["download_url"] = _url_for(base, "")
            return info
        except Exception:
            continue
    return None
