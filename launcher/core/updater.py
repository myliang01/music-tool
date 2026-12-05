"""在线更新：多源探测、镜像测速、断点续传、可见进度、一键安装安装。

旧版问题：
- 只弹 GitHub 网页 / 没有进度，用户以为「下载不了」；
- 单一 GitHub 直链在国内常只有几十 KB/s，56MB 要十几分钟且极易超时；
- 下载后只保存 zip，用户还要手动解压覆盖。
本版：并行测速挑最快下载源 → 断点续传 → CRC 校验 → 下载完成后可一键
自动覆盖安装并重启（保留授权与下载记录）。
"""
import base64
import json
import os
import shutil
import subprocess
import tempfile
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

import requests

from .config import APP_VERSION, UPDATE_CONFIG
from .guard import log

LAST_ERROR = ""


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

# 国内可用加速前缀（运行时测速决定先后，不是写死顺序）
MIRROR_PREFIXES = [
    "https://gh-proxy.com/",
    "https://ghfast.top/",
    "https://ghproxy.net/",
    "https://gh.llkk.cc/",
]

RELEASE_BASE = "https://github.com/myliang01/music-tool/releases/download"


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
    data = json.loads(text)
    if "content" in data and data.get("encoding") == "base64":
        return json.loads(base64.b64decode(data["content"]).decode("utf-8"))
    raise ValueError("not a version.json payload")


def check_update(timeout=8):
    """返回 (status, info)：new=发现新版 / latest=已是最新 / failed=全部源失败。

    汇总所有可达源后取最高版本再判断。镜像 CDN 可能缓存旧的 version.json，
    若命中第一个源就下结论会误报「已是最新」。
    """
    global LAST_ERROR
    LAST_ERROR = ""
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
        LAST_ERROR = " | ".join(failures[:3])
        log("更新检查失败：" + " | ".join(failures))
        return "failed", {"errors": failures}

    _, info = max(found, key=lambda item: version_tuple(item[1].get("version", "")))
    version = str(info.get("version", ""))
    if version_tuple(version) <= version_tuple(APP_VERSION):
        return "latest", None

    # 下载直链：优先 version.json 声明，其次 Release 资产名拼接；再补充多个加速镜像
    pkg = str(info.get("package", "")).strip()
    direct = str(info.get("download_url", "")).strip()
    if direct.startswith(("http://", "https://")):
        primary = direct
    elif pkg:
        primary = f"{RELEASE_BASE}/v{version}/{quote(pkg)}"
    else:
        primary = f"{RELEASE_BASE}/v{version}/music-tool-v{version}.zip"

    urls = [primary]
    if primary.startswith("https://github.com/"):
        for prefix in MIRROR_PREFIXES:
            urls.append(prefix + primary)
    for m in info.get("mirrors") or []:
        m = str(m).strip()
        if m.startswith(("http://", "https://")) and m not in urls:
            urls.append(m)
    info["download_url"] = primary
    info["mirrors"] = urls[1:]
    try:
        info["size"] = int(info.get("size", 0) or 0)
    except Exception:
        info["size"] = 0
    return "new", info


def _probe_speed(url, budget=8.0):
    """用 Range 请求前 512KB 测速，返回 (url, 速度字节/秒, 错误)。"""
    start = time.time()
    try:
        resp = requests.get(
            url, stream=True, timeout=(5, 8),
            headers={"User-Agent": "Mozilla/5.0 (laochen-music-updater)",
                     "Range": "bytes=0-524287", "Accept-Encoding": "identity"},
        )
        if resp.status_code not in (200, 206):
            raise ValueError(f"HTTP {resp.status_code}")
        got = 0
        for chunk in resp.iter_content(65536):
            if not chunk:
                continue
            got += len(chunk)
            if time.time() - start > budget:
                break
        resp.close()
        elapsed = max(0.1, time.time() - start)
        if got < 16 * 1024:
            raise ValueError("响应过慢或数据为空")
        return url, got / elapsed, ""
    except Exception as exc:
        return url, 0.0, f"{type(exc).__name__}: {exc}"


def rank_sources(urls, detail=None):
    """并行测速，最快源优先；全部失败时按原顺序兜底。"""
    urls = [u for u in dict.fromkeys(urls) if u]
    if not urls:
        return []
    if detail:
        detail(f"正在测试 {len(urls)} 个下载源的速度…")
    scored = []
    with ThreadPoolExecutor(max_workers=min(8, len(urls))) as pool:
        futures = {pool.submit(_probe_speed, u): u for u in urls}
        for fut in as_completed(futures):
            try:
                scored.append(fut.result())
            except Exception:
                pass
    scored.sort(key=lambda row: row[1], reverse=True)
    good = [(u, s) for u, s, err in scored if s > 0]
    failed = [(u, s) for u, s, err in scored if s <= 0]
    if detail and good:
        detail(f"已选择最快下载源：{urlsplit(good[0][0]).netloc}（{int(good[0][1] / 1024)} KB/s）")
    return [u for u, _ in good] + [u for u, _ in failed]


def download_update(info, dest_dir, timeout=180, progress=None, detail=None,
                    should_cancel=None):
    """下载新版安装包；返回本地路径或 None。

    - 下载前并行测速选最快源
    - 同源断点续传（最多重试 2 次）
    - 下载完校验 zip CRC，损坏则换源重下
    """
    global LAST_ERROR
    LAST_ERROR = ""
    urls = []
    for u in [info.get("download_url")] + list(info.get("mirrors") or []):
        if u and u not in urls:
            urls.append(u)
    if not urls:
        LAST_ERROR = "版本信息中没有下载地址"
        log(LAST_ERROR)
        return None

    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    ranked = rank_sources(urls, detail)
    errors = []
    for url in ranked:
        name = Path(urlsplit(url).path.rstrip("/")).name or "update.zip"
        if not name.lower().endswith(".zip"):
            name += ".zip"
        target = dest_dir / name
        expected = int(info.get("size") or 0)
        for attempt in range(3):
            if should_cancel and should_cancel():
                LAST_ERROR = "用户取消下载"
                log(LAST_ERROR)
                return None
            done = 0
            try:
                if target.exists() and expected and 0 < target.stat().st_size < expected:
                    done = target.stat().st_size
                else:
                    done = 0
                    if target.exists():
                        target.unlink()
                headers = {"User-Agent": "Mozilla/5.0 (laochen-music-updater)",
                           "Accept-Encoding": "identity"}
                if done:
                    headers["Range"] = f"bytes={done}-"
                host = urlsplit(url).netloc
                if detail:
                    note = "（断点续传）" if done else ""
                    detail(f"正在从 {host} 下载更新包{note}…")
                log(f"开始下载更新包：{url}{' resume@' + str(done) if done else ''}")
                with requests.get(url, stream=True, timeout=(15, timeout), headers=headers) as resp:
                    if resp.status_code == 416 and done:
                        raise ValueError("服务器不支持续传，重新开始")
                    if resp.status_code not in (200, 206):
                        raise ValueError(f"HTTP {resp.status_code}")
                    if done and resp.status_code == 200:
                        # 服务器忽略 Range，从头重下
                        done = 0
                    total = 0
                    crange = resp.headers.get("Content-Range", "")
                    if crange and "/" in crange:
                        try:
                            total = int(crange.split("/")[-1])
                        except Exception:
                            pass
                    if not total:
                        try:
                            total = int(resp.headers.get("Content-Length", 0)) + done
                        except Exception:
                            total = 0
                    if expected:
                        total = expected
                    with target.open("ab" if done else "wb") as f:
                        for chunk in resp.iter_content(chunk_size=256 * 1024):
                            if should_cancel and should_cancel():
                                raise KeyboardInterrupt("用户取消下载")
                            if not chunk:
                                continue
                            f.write(chunk)
                            done += len(chunk)
                            if progress and total:
                                progress(min(99, int(done * 100 / total)))
                            elif progress:
                                progress(min(99, done // (1024 * 1024)))
                size = target.stat().st_size
                if expected and size != expected:
                    raise ValueError(f"文件大小不符：{size} / {expected}")
                if size < 1024 * 1024 or not zipfile.is_zipfile(target):
                    raise ValueError("下载内容不是有效的安装包")
                with zipfile.ZipFile(target) as zf:
                    bad = zf.testzip()
                    if bad:
                        raise ValueError(f"安装包校验失败：{bad}")
                if progress:
                    progress(100)
                log(f"下载完成：{target} ({size} bytes)")
                return target
            except KeyboardInterrupt:
                LAST_ERROR = "用户取消下载"
                log(LAST_ERROR)
                return None
            except Exception as exc:
                errors.append(f"{urlsplit(url).netloc}: {type(exc).__name__} {exc}")
                log(f"下载失败 {url}: {type(exc).__name__} {exc}")
                if attempt < 2 and target.exists() and expected and \
                        target.stat().st_size < expected:
                    continue  # 同源断点续传
                try:
                    if target.exists():
                        target.unlink()
                except Exception:
                    pass
                break
    LAST_ERROR = "；".join(errors[:4]) or "所有下载源均失败"
    return None


# 覆盖安装脚本：等待本进程退出 → 复制新版本 → 重启。用户数据（授权码、
# 额度记录、已下载歌曲）不在安装包内，因此覆盖不会丢失。
_PS_INSTALL = r'''param(
  [Parameter(Mandatory=$true)][string]$AppDir,
  [Parameter(Mandatory=$true)][string]$Staging,
  [Parameter(Mandatory=$true)][int]$ProcId,
  [Parameter(Mandatory=$true)][string]$ExeName
)
$ErrorActionPreference = 'Stop'
$logFile = Join-Path $env:TEMP 'laochen_update_install.log'
$resultFile = Join-Path $env:TEMP 'laochen_update_result.txt'
function W($msg) { Add-Content -LiteralPath $logFile -Value ((Get-Date -Format 'HH:mm:ss') + ' ' + $msg) }
function Result($msg) { Set-Content -LiteralPath $resultFile -Value $msg -Encoding UTF8 }
W "installer started, waiting pid $ProcId"
Result 'RUNNING'
for ($i = 0; $i -lt 60; $i++) {
  if (-not (Get-Process -Id $ProcId -ErrorAction SilentlyContinue)) { break }
  Start-Sleep -Milliseconds 500
}
Start-Sleep -Milliseconds 1200   # 等引擎进程完全释放文件
$targetExe = Join-Path $AppDir $ExeName
$sourceExe = Join-Path $Staging $ExeName
$backup = $targetExe + '.old.' + (Get-Date -Format 'yyyyMMddHHmmss')
W "replacing launcher exe"
try {
  if (Test-Path -LiteralPath $targetExe) {
    Rename-Item -LiteralPath $targetExe -NewName (Split-Path -Leaf $backup) -ErrorAction Stop
    W "old exe renamed to $backup"
  }
  Copy-Item -LiteralPath $sourceExe -Destination $targetExe -Force -ErrorAction Stop
  Copy-Item -Path (Join-Path $Staging '*') -Destination $AppDir -Recurse -Force -ErrorAction Stop
} catch {
  W "copy failed: $($_.Exception.Message)"
  if ((Test-Path -LiteralPath $backup) -and (-not (Test-Path -LiteralPath $targetExe))) {
    Rename-Item -LiteralPath $backup -NewName $ExeName -Force -ErrorAction SilentlyContinue
    W 'old exe restored'
  }
  Result 'FAILED: copy error'
  exit 1
}
# 校验关键文件哈希，避免「解压了但版本没变」
try {
  $srcHash = (Get-FileHash -LiteralPath $sourceExe -Algorithm SHA256).Hash
  $dstHash = (Get-FileHash -LiteralPath $targetExe -Algorithm SHA256).Hash
  if ($srcHash -ne $dstHash) { throw 'launcher hash mismatch' }
  $srcEng = Join-Path $Staging '_engine\engine.dat'
  $dstEng = Join-Path $AppDir '_engine\engine.dat'
  if ((Test-Path -LiteralPath $srcEng) -and (Test-Path -LiteralPath $dstEng)) {
    $e1 = (Get-FileHash -LiteralPath $srcEng -Algorithm SHA256).Hash
    $e2 = (Get-FileHash -LiteralPath $dstEng -Algorithm SHA256).Hash
    if ($e1 -ne $e2) { throw 'engine hash mismatch' }
  }
  W 'hash verification passed'
} catch {
  W "verify failed: $($_.Exception.Message)"
  Result ('FAILED: ' + $_.Exception.Message)
  exit 1
}
Start-Sleep -Milliseconds 800
Start-Process -FilePath $targetExe -WorkingDirectory $AppDir
W 'done, restarted'
Result 'OK'
Remove-Item -LiteralPath $Staging -Recurse -Force -ErrorAction SilentlyContinue
'''


def install_package(package_path, app_dir, pid=None):
    """校验并解压安装包，启动外部覆盖安装脚本。调用方随后应退出程序。"""
    global LAST_ERROR
    LAST_ERROR = ""
    pkg = Path(package_path)
    app_dir = Path(app_dir).resolve()
    if not zipfile.is_zipfile(pkg):
        LAST_ERROR = "安装包不是有效的 zip 文件"
        raise ValueError(LAST_ERROR)
    with zipfile.ZipFile(pkg) as zf:
        bad = zf.testzip()
        if bad:
            LAST_ERROR = f"安装包 CRC 校验失败：{bad}"
            raise ValueError(LAST_ERROR)
        names = zf.namelist()
        exe = next((n for n in names if n.endswith("启动器.exe")), None)
        engine = next((n for n in names if n.endswith("_engine/engine.dat") or
                       n.endswith("_engine\\engine.dat")), None)
        if not exe or not engine:
            LAST_ERROR = "安装包结构不完整（缺少启动器或引擎）"
            raise ValueError(LAST_ERROR)
        for n in names:
            normalized = n.replace("\\", "/")
            if normalized.startswith("/") or ".." in Path(normalized).parts:
                LAST_ERROR = f"安装包包含不安全路径：{n}"
                raise ValueError(LAST_ERROR)
        staging = app_dir.parent / (".update_staging_" + str(int(time.time())))
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        zf.extractall(staging)

    script = Path(tempfile.gettempdir()) / f"laochen_update_{int(time.time())}.ps1"
    script.write_text(_PS_INSTALL, encoding="utf-8-sig")
    exe_name = Path(exe).name
    args = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(script), str(app_dir), str(staging),
            str(int(pid or os.getpid())), exe_name]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    subprocess.Popen(args, creationflags=flags, close_fds=True)
    log(f"已启动覆盖安装：{staging} -> {app_dir}（重启exe：{exe_name}）")
    return True
