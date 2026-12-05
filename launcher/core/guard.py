"""引擎隐藏与进程守护

防绕过策略（软限制加固，非加密级）：
1. 引擎以 engine.dat 交付，资源管理器双击不会运行；
2. 启动器直接以进程方式拉起该 PE 文件；
3. 守护线程定期扫描所有进程，凡可执行文件与引擎指纹一致、且不是
   启动器本人拉起的 PID，一律终止 —— 覆盖「复制引擎到别处改名运行」。
"""
import hashlib
import shutil
import subprocess
import tempfile
from pathlib import Path

try:
    import psutil
except ImportError:  # 打包遗漏时降级为无守护，不影响主流程
    psutil = None

from .config import ENGINE_DIR, ENGINE_EXE, ENGINE_LEGACY, LOG_PATH

_hash_cache = {}


def log(text):
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as f:
            from datetime import datetime
            f.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {text}\n")
    except Exception:
        pass


def prepare_engine():
    """旧版本升级兼容：把可双击的 exe 改名为隐藏数据文件。"""
    try:
        if ENGINE_LEGACY.exists() and not ENGINE_EXE.exists():
            ENGINE_LEGACY.replace(ENGINE_EXE)
            log("引擎文件已隐藏为 engine.dat")
            return True
    except Exception as exc:
        log(f"引擎隐藏失败: {exc}")
    return False


def engine_fingerprint():
    """返回 (大小, sha256)，结果缓存。"""
    if not ENGINE_EXE.exists():
        return None
    key = str(ENGINE_EXE)
    if key in _hash_cache:
        return _hash_cache[key]
    try:
        h = hashlib.sha256()
        with ENGINE_EXE.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        val = (ENGINE_EXE.stat().st_size, h.hexdigest())
        _hash_cache[key] = val
        return val
    except Exception:
        return None


def spawn_engine():
    """拉起引擎，返回 (Popen 对象, 错误说明)。"""
    if not ENGINE_EXE.exists():
        return None, f"找不到引擎文件：{ENGINE_EXE}"
    try:
        proc = subprocess.Popen([str(ENGINE_EXE)], cwd=str(ENGINE_DIR))
        log(f"引擎已启动 pid={proc.pid}")
        return proc, ""
    except OSError as exc:
        # 极少数系统拒绝无扩展名 PE：回退到临时目录加 .exe
        try:
            tmp = Path(tempfile.gettempdir()) / "lc_music_engine"
            tmp.mkdir(exist_ok=True)
            target = tmp / "engine.exe"
            shutil.copy2(ENGINE_EXE, target)
            proc = subprocess.Popen([str(target)], cwd=str(tmp))
            log(f"引擎已启动（临时副本） pid={proc.pid}")
            return proc, ""
        except Exception as exc2:
            return None, f"引擎启动失败：{exc} / {exc2}"


def rogue_pids(allowed_pid=None):
    """找出运行同一引擎、但非启动器拉起的进程 PID 列表。"""
    if psutil is None:
        return []
    fp = engine_fingerprint()
    if not fp:
        return []
    size, digest = fp
    found = []
    for proc in psutil.process_iter(["pid", "exe"]):
        pid = proc.info.get("pid")
        if pid == allowed_pid or pid is None:
            continue
        exe = proc.info.get("exe")
        if not exe:
            continue
        try:
            p = Path(exe)
            if not p.exists() or p.stat().st_size != size:
                continue
            h = hashlib.sha256()
            with p.open("rb") as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    h.update(chunk)
            if h.hexdigest() == digest:
                found.append(pid)
        except (OSError, psutil.AccessDenied, psutil.NoSuchProcess):
            continue
    return found


def kill_pids(pids):
    if psutil is None:
        return 0
    killed = 0
    for pid in pids:
        try:
            p = psutil.Process(pid)
            p.terminate()
            try:
                p.wait(timeout=2)
            except psutil.TimeoutExpired:
                p.kill()
            killed += 1
            log(f"已终止非法引擎进程 pid={pid}")
        except Exception:
            pass
    return killed


def stop_engine(proc):
    """终止启动器拉起的引擎进程。"""
    if proc is None:
        return
    try:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
        log(f"引擎已退出 pid={proc.pid}")
    except Exception:
        pass
