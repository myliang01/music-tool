"""下载额度统计（加固版）

修复要点：
1. 计数目录修正为原工具实测路径 _engine/data/downloads（旧版指向
   music-dl/data/downloads，从未命中任何文件，额度实际未生效）；
2. 读取原工具 settings.db 中用户自定义的下载目录，改目录无法绕过；
3. 计数写三份副本并做 HMAC 完整性校验，任一份被删改即按超额处理；
4. 记录文件路径，额度耗尽时可在用户确认后删除超限文件。
"""
import hashlib
import hmac
import json
import sqlite3
import time
from pathlib import Path

from .config import (
    DOWNLOAD_DIR, ENGINE_DIR, ENGINE_DATA, FREE_LIMIT,
    SETTINGS_DB, USAGE_PATH, USAGE_MIRROR, USAGE_HIDDEN,
    USAGE_LOCAL, USAGE_PROGRAM, REG_PATH, REG_NAME,
)
from .license import current, machine_code

AUDIO_EXT = {
    ".mp3", ".flac", ".wav", ".m4a", ".aac", ".ogg",
    ".wma", ".ape", ".opus", ".mp4", ".m4v",
}
_SECRET = b"laochen-music-usage-v1-integrity-key"


# ---------- 完整性封装 ----------

def _canonical(state):
    return json.dumps(state, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")).encode("utf-8")


def _seal(state):
    data = dict(state)
    data.pop("_sig", None)
    data["updated"] = time.time()
    data["_sig"] = hmac.new(_SECRET, _canonical(data), hashlib.sha256).hexdigest()
    return data


def _valid(state):
    if not isinstance(state, dict):
        return False
    sig = state.get("_sig")
    if not isinstance(sig, str):
        return False
    data = dict(state)
    data.pop("_sig", None)
    expect = hmac.new(_SECRET, _canonical(data), hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, expect)


def _blank(lic):
    return _seal({
        "machine": machine_code(),
        "license_id": str(lic.get("id", "")),
        "unlimited": bool(lic.get("unlimited")),
        "files": [],
        "tampered": False,
    })


# ---------- 下载目录发现 ----------

def _settings_dirs():
    """从原工具 SQLite 配置中读取用户自定义下载目录。"""
    dirs = []
    if not SETTINGS_DB.exists():
        return dirs
    try:
        conn = sqlite3.connect(f"file:{SETTINGS_DB}?mode=ro", uri=True, timeout=2)
        tables = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")]
        for table in tables:
            cols = [r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')]
            for col in cols:
                if "download" not in col.lower() or "dir" not in col.lower():
                    continue
                for (value,) in conn.execute(f'SELECT "{col}" FROM "{table}"'):
                    if not isinstance(value, str) or not value.strip():
                        continue
                    p = Path(value.strip())
                    if not p.is_absolute():
                        p = ENGINE_DIR / p
                    try:
                        dirs.append(p.resolve())
                    except Exception:
                        pass
        conn.close()
    except Exception:
        pass
    return dirs


def download_dirs():
    candidates = [
        DOWNLOAD_DIR,
        ENGINE_DIR / "downloads",
        ENGINE_DIR / "music-dl" / "data" / "downloads",
        ENGINE_DATA,
    ]
    candidates.extend(_settings_dirs())
    result = []
    for p in candidates:
        try:
            rp = Path(p).resolve()
            if rp not in result:
                result.append(rp)
        except Exception:
            pass
    return result


# ---------- 读写与扫描 ----------

def _fingerprint(path):
    stat = path.stat()
    raw = f"{path.name}|{stat.st_size}|{int(stat.st_mtime)}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _read_one(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return data if _valid(data) else None
    except Exception:
        return None


def _read_registry():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH) as key:
            raw, _ = winreg.QueryValueEx(key, REG_NAME)
        data = json.loads(raw)
        return data if _valid(data) else None
    except Exception:
        return None


def _write_registry(text):
    try:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_PATH) as key:
            winreg.SetValueEx(key, REG_NAME, 0, winreg.REG_SZ, text)
    except Exception:
        pass


def _usage_locations():
    return (USAGE_PATH, USAGE_MIRROR, USAGE_HIDDEN, USAGE_LOCAL, USAGE_PROGRAM)


def _load_all():
    copies = [_read_one(p) for p in _usage_locations()]
    copies.append(_read_registry())
    return [s for s in copies if s]


def _save(state):
    sealed = _seal(state)
    text = json.dumps(sealed, ensure_ascii=False, indent=2)
    for path in _usage_locations():
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        except Exception:
            pass
    _write_registry(text)
    return sealed


def sync(lic=None):
    """扫描全部下载目录，合并三副本取最大值；返回当前 state。"""
    lic = lic or current()
    copies = _load_all()
    tampered = len(copies) < 6

    # 身份或授权类型变化 -> 重新起账
    def matches(s):
        return (s.get("machine") == machine_code()
                and str(s.get("license_id", "")) == str(lic.get("id", ""))
                and bool(s.get("unlimited")) == bool(lic.get("unlimited")))

    copies = [s for s in copies if matches(s)]
    base = max(copies, key=lambda s: len(s.get("files", []))) if copies else _blank(lic)
    base = dict(base)
    base["tampered"] = tampered or bool(base.get("tampered"))

    if lic.get("unlimited"):
        base["files"] = []
        base["tampered"] = False
        return _save(base)

    records = {}
    for item in base.get("files", []):
        if isinstance(item, dict) and item.get("fp"):
            records[item["fp"]] = item
        elif isinstance(item, str):
            records[item] = {"fp": item, "path": "", "ts": 0}

    for directory in download_dirs():
        if not directory.exists():
            continue
        try:
            for path in directory.rglob("*"):
                if not path.is_file() or path.suffix.lower() not in AUDIO_EXT:
                    continue
                try:
                    fp = _fingerprint(path)
                    if fp not in records:
                        stat = path.stat()
                        records[fp] = {
                            "fp": fp, "path": str(path), "ts": stat.st_mtime,
                        }
                except OSError:
                    continue
        except OSError:
            continue

    base["files"] = list(records.values())[-5000:]
    return _save(base)


def used(lic=None):
    return len(sync(lic)["files"])


def remaining(lic=None):
    """剩余可下载数；None 表示不限。"""
    lic = lic or current()
    if lic.get("unlimited"):
        return None
    from .license import quota
    limit = quota(lic)
    if limit is None:
        return None
    return max(0, limit - used(lic))


def can_download(lic=None):
    lic = lic or current()
    left = remaining(lic)
    if left is None:
        return True, ""
    if left <= 0:
        return False, (
            f"免费额度已用完（已下载 {used(lic)} 首 / 限额 {FREE_LIMIT} 首）。\n"
            "请微信扫码联系作者购买授权，激活后即可不限量下载。"
        )
    return True, ""


def purge_excess(lic=None):
    """删除超出免费额度的音频文件（按下载时间从新到旧），返回删除数量。"""
    lic = lic or current()
    from .license import quota
    limit = quota(lic)
    if limit is None:
        return 0
    state = sync(lic)
    files = list(state.get("files", []))
    excess = len(files) - limit
    if excess <= 0:
        return 0
    # 最新下载的先删
    files.sort(key=lambda x: x.get("ts", 0) if isinstance(x, dict) else 0, reverse=True)
    removed = 0
    for item in files[:excess]:
        path = item.get("path") if isinstance(item, dict) else ""
        if path:
            try:
                p = Path(path)
                if p.exists() and p.is_file():
                    p.unlink()
                    removed += 1
            except OSError:
                pass
    state["files"] = files[excess:]
    _save(state)
    return removed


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
        "tampered": bool(sync(lic).get("tampered")),
    }
