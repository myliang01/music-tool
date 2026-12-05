"""在线更新：多源探测、状态可见、可直接下载安装包

旧版问题：检查失败静默无提示；只弹出 GitHub 网页，用户拿不到安装包；
Release 资产中文名被上传工具剥离导致链接 404。
修复：状态三态返回 + 日志落盘 + 资产使用 ASCII 文件名 + 镜像直链下载。
"""
import json
import time
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

import requests

from .config import APP_VERSION, LOG_PATH, UPDATE_CONFIG
from .guard import log


def version_tuple(v):
    try:
        return tuple(int(x) for x in str(v).strip().lstrip("v").split("."))
    except Exception:
        return (0,)


# jsDelivr @main 会缓存旧版 version.json，故置于末位；判定逻辑会汇总所有源取最高版本
DEFAULT_SOURCES = [
    "https://raw.githubusercontent.com/myliang01/music-tool/main/update-hub",
    "https://api.github.com/repos/myliang01/music-tool/contents/update-hub",
    "https://cdn.jsdelivr.net/gh/myliang01/music-tool@main/update-hub",
]


def load_base_urls():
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


def _url_for(base, name, cache_bust=False):
    parts = urlsplit(base)
    path = parts.path.rstrip("/") + "/" + quote(name)
    query = parts.query
    if cache_bust:
        query = (query + "&" if query else "") + "t=" + str(int(time.time()))
    return urlunsplit((parts.scheme, parts.netloc, path, query, parts.fragment))


def _decode_contents_api(text):
    """GitHub Contents API 返回 base64 content 包装，解出原始 JSON。"""
    import base64
    data = json.loads(text)
    if "content" in data and data.get("encoding") == "base64":
        return json.loads(base64.b64decode(data["content"]).decode("utf-8"))
    raise ValueError("not a version.json payload")


def check_update(timeout=8):
    """返回 (status, info)：new=发现新版 / latest=已是最新 / failed=全部源失败。

    关键：汇总所有可达源后取最高版本再判断。镜像 CDN 可能缓存旧的
    version.json，若命中第一个源就下结论会误报「已是最新」。
    """
    failures, found = [], []
    for base in load_base_urls():
        url = _url_for(base, "version.json", cache_bust=True)
        try:
            resp = requests.get(
                url, timeout=timeout,
                headers={"User-Agent": "laochen-music-updater", "Cache-Control": "no-cache"},
            )
            resp.raise_for_status()
            text = resp.text
            info = _decode_contents_api(text) if "api.github.com" in base else json.loads(text)
            version = str(info.get("version", ""))
            if not version:
                raise ValueError("missing version")
            log(f"更新源可达：{base} -> v{version}")
            found.append((base, info))
        except Exception as exc:
            failures.append(f"{base}: {type(exc).__name__} {exc}")
            continue

    if not found:
        log("更新检查失败：" + " | ".join(failures))
        return "failed", {"errors": failures}

    _, info = max(found, key=lambda item: version_tuple(item[1].get("version", "")))
    version = str(info.get("version", ""))
    if version_tuple(version) <= version_tuple(APP_VERSION):
        return "latest", None

    # 下载直链：优先 version.json 声明，其次 Release 资产名拼接
    pkg = str(info.get("package", "")).strip()
    direct = str(info.get("download_url", "")).strip()
    if direct.startswith(("http://", "https://")):
        info["download_url"] = direct
    elif pkg:
        info["download_url"] = (
            f"https://github.com/myliang01/music-tool/releases/download/"
            f"v{version}/{quote(pkg)}")
    else:
        info["download_url"] = "https://github.com/myliang01/music-tool/releases/latest"
    mirrors = info.get("mirrors") or []
    info["mirrors"] = [m for m in mirrors if str(m).startswith(("http://", "https://"))]
    return "new", info


def download_update(info, dest_dir, timeout=120, progress=None):
    """下载新版安装包；返回本地路径或 None。"""
    urls = []
    for u in [info.get("download_url")] + list(info.get("mirrors") or []):
        if u and u not in urls:
            urls.append(u)
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    for url in urls:
        name = Path(urlsplit(url).path.rstrip("/")).name or "update.zip"
        target = dest_dir / name
        try:
            log(f"开始下载更新包：{url}")
            with requests.get(url, stream=True, timeout=(15, timeout),
                              headers={"User-Agent": "laochen-music-updater"}) as resp:
                resp.raise_for_status()
                total = int(resp.headers.get("Content-Length", 0))
                done = 0
                with target.open("wb") as f:
                    for chunk in resp.iter_content(chunk_size=256 * 1024):
                        if not chunk:
                            continue
                        f.write(chunk)
                        done += len(chunk)
                        if progress and total:
                            progress(min(100, int(done * 100 / total)))
            log(f"下载完成：{target} ({target.stat().st_size} bytes)")
            return target
        except Exception as exc:
            log(f"下载失败 {url}: {type(exc).__name__} {exc}")
            try:
                if target.exists():
                    target.unlink()
            except Exception:
                pass
    return None
