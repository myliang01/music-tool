"""下载额度统计

- 未授权：免费下载 20 首（累计，跨会话不重复计数）
- 授权后：全功能不限下载
- 计数基于下载目录音频文件的指纹（相对路径 + 大小 + 修改时间），
  删除文件后不会重复放行，避免删档绕过。
- 授权激活后重置计数（从授权时刻起不限，无需统计）。
"""
import hashlib
import json
import time
from pathlib import Path

from .config import DOWNLOAD_DIR, USAGE_PATH
from .license import current, machine_code

AUDIO_EXT = {".mp3", ".flac", ".wav", ".m4a", ".aac", ".ogg", ".wma", ".ape", ".opus", ".mp4"}


def _blank(lic):
    return {
        "machine": machine_code(),
        "license_id": str(lic.get("id", "")),
        "unlimited": bool(lic.get("unlimited")),
        "files": [],
        "updated": time.time(),
    }


def _load():
    try:
        data = json.loads(USAGE_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def _save(state):
    state["updated"] = time.time()
    USAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
    USAGE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def _fingerprint(path):
    stat = path.stat()
    raw = f"{path.name}|{stat.st_size}|{int(stat.st_mtime)}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def sync(lic=None):
    """扫描下载目录，把新文件计入统计；返回当前 state。授权后清空统计。"""
    lic = lic or current()
    state = _load()
    if (state.get("machine") != machine_code()
            or str(state.get("license_id", "")) != str(lic.get("id", ""))
            or bool(state.get("unlimited")) != bool(lic.get("unlimited"))
            or not isinstance(state.get("files"), list)):
        state = _blank(lic)
    if lic.get("unlimited"):
        state["files"] = []
        _save(state)
        return state
    seen = set(state["files"])
    if DOWNLOAD_DIR.exists():
        for path in DOWNLOAD_DIR.rglob("*"):
            if path.is_file() and path.suffix.lower() in AUDIO_EXT:
                fp = _fingerprint(path)
                if fp not in seen:
                    seen.add(fp)
                    state["files"].append(fp)
    state["files"] = state["files"][-5000:]
    _save(state)
    return state


def used(lic=None):
    return len(sync(lic)["files"])


def remaining(lic=None):
    """返回剩余可下载数；None 表示不限"""
    lic = lic or current()
    if lic.get("unlimited"):
        return None
    from .license import quota
    limit = quota(lic)
    if limit is None:
        return None
    return max(0, limit - used(lic))


def can_download(lic=None):
    """检查是否还能继续下载，返回 (是否允许, 提示语)"""
    lic = lic or current()
    left = remaining(lic)
    if left is None:
        return True, ""
    if left <= 0:
        return False, (
            f"免费额度已用完（已下载 {used(lic)} 首）。\n"
            "微信扫码联系作者购买授权，激活后即可不限量下载。"
        )
    return True, ""


def summary(lic=None):
    lic = lic or current()
    left = remaining(lic)
    from .license import quota
    limit = quota(lic)
    return {
        "used": used(lic),
        "limit": "∞" if limit is None else limit,
        "remaining": "∞" if left is None else left,
        "unlimited": bool(lic.get("unlimited")),
        "label": lic.get("label", ""),
    }
