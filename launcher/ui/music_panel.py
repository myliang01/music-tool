"""音乐资讯面板：男女歌手分类 / 最新发布资讯 / 抖音热歌榜。

数据：内置种子 JSON（离线可用）+ 在线 JSON 可刷新。
点击歌曲：调用音乐工具引擎本地 HTTP API（/search -> /download），
通过引擎自身的下载逻辑与多音源救援能力完成下载，不改动引擎。
"""
import hashlib
import json
import re
import socket
import urllib.request
from pathlib import Path

from PyQt6.QtCore import Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTabWidget, QListWidget, QListWidgetItem,
    QPushButton, QLabel, QLineEdit, QMessageBox, QAbstractItemView,
)

from core.config import APP_DIR, BASE_DIR, ENGINE_EXE

# 种子数据打进包内（BASE_DIR），在线更新后写回用户目录（APP_DIR）便于持久化
SEED_FILE = BASE_DIR / "data" / "music_news.json"
DATA_FILE = APP_DIR / "data" / "music_news.json"
ONLINE_URL = (
    "https://raw.githubusercontent.com/myliang01/music-tool/main/"
    "launcher/data/music_news.json"
)
# 默认端口仅作为候选，最终以本机实际监听端口为准（见 _engine_ports）。
ENGINE_BASES = (
    "http://127.0.0.1:37777/music",
    "http://127.0.0.1:8080/music",
)
ENGINE_BASE = ENGINE_BASES[0]
# 常见备用端口：覆盖用户手动用 web 模式改端口的情况
EXTRA_PORTS = (8081, 8000, 8888, 9000, 3000, 5000, 37778)


def _opener():
    # 显式禁用代理，保证 127.0.0.1 回环直连
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _port_open(port, timeout=0.25):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        return sock.connect_ex(("127.0.0.1", port)) == 0
    except OSError:
        return False
    finally:
        try:
            sock.close()
        except OSError:
            pass


def _health_ok(port, timeout=0.6):
    """用引擎健康检查确认端口后面确实是音乐工具，而不是别的服务。"""
    url = f"http://127.0.0.1:{port}/music/healthz"
    try:
        with _opener().open(
                urllib.request.Request(url, headers={"User-Agent": "LaoChenMusic/1.7"}),
                timeout=timeout) as resp:
            body = resp.read(300).decode("utf-8", "replace")
            return resp.status == 200 and '"status":"ok"' in body.replace(" ", "")
    except Exception:
        return False


def _candidate_ports():
    """优先取引擎进程实际监听端口，再退回默认/常见端口。"""
    ports = []
    seen = set()

    def add(port):
        try:
            port = int(port)
        except (TypeError, ValueError):
            return
        if 1 <= port <= 65535 and port not in seen:
            seen.add(port)
            ports.append(port)

    # 1) 从本机音乐引擎进程的监听 socket / 启动参数读取真实端口
    try:
        from core import guard
        if guard.psutil is not None:
            fp = guard.engine_fingerprint()
            for proc in guard.psutil.process_iter(["pid", "exe", "cmdline"]):
                info = proc.info or {}
                exe = info.get("exe") or ""
                if not exe:
                    continue
                try:
                    path = Path(exe)
                    # 同目录、临时副本或同指纹文件才认为是本软件的引擎
                    same = (path.name.lower() in ("engine.dat", "engine.exe")
                            and (guard.ENGINE_DIR in path.parents
                                 or "lc_music_engine" in str(path).lower()))
                    if not same and fp:
                        if path.stat().st_size != fp[0]:
                            continue
                        h = hashlib.sha256(path.read_bytes()).hexdigest()
                        same = h == fp[1]
                    if not same:
                        continue
                    for conn in proc.connections(kind="inet"):
                        if getattr(conn.status, "name", conn.status) == "LISTEN":
                            add(conn.laddr.port)
                    argv = info.get("cmdline") or []
                    for i, arg in enumerate(argv):
                        if arg.startswith("--port="):
                            add(arg.split("=", 1)[1])
                        elif arg in ("-p", "--port") and i + 1 < len(argv):
                            add(argv[i + 1])
                except Exception:
                    continue
    except Exception:
        pass

    # 2) 兜底：读取本机所有监听端口，再用 /music/healthz 过滤出音乐工具。
    #    即使引擎被手动改成任意端口，也能被发现，不依赖硬编码。
    try:
        from core import guard
        if guard.psutil is not None:
            for conn in guard.psutil.net_connections(kind="inet"):
                if getattr(conn.status, "name", conn.status) != "LISTEN":
                    continue
                addr = getattr(conn, "laddr", None)
                if addr and addr.ip in ("127.0.0.1", "0.0.0.0", "::1", "::"):
                    add(addr.port)
    except Exception:
        pass

    # 3) 默认端口 + 旧版端口 + 常见备用端口
    for base in ENGINE_BASES:
        add(base.rsplit(":", 1)[1].split("/")[0])
    for port in EXTRA_PORTS:
        add(port)
    return ports


def probe_engine_base():
    """自适应发现本机音乐引擎 API 地址，找不到返回空串。"""
    for port in _candidate_ports():
        if _port_open(port) and _health_ok(port):
            return f"http://127.0.0.1:{port}/music"
    return ""


def _load_data():
    """优先用户目录（在线更新过的），其次包内种子数据。"""
    for path in (DATA_FILE, SEED_FILE):
        try:
            if path.exists():
                return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
    return {"artist_categories": {}, "new_releases": [], "douyin_hot": []}


class FetchThread(QThread):
    """在线拉取资讯 JSON，失败时回退内置数据。"""
    done = pyqtSignal(object, str)

    def __init__(self, url=ONLINE_URL, parent=None):
        super().__init__(parent)
        self.url = url

    def run(self):
        try:
            req = urllib.request.Request(
                self.url, headers={"User-Agent": "LaoChenMusic/1.5"})
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            self.done.emit(data, "")
        except Exception as exc:
            self.done.emit(None, f"在线资讯获取失败：{exc}")


class DownloadThread(QThread):
    """调用引擎本地 API 搜索 -> 下载，文件保存到工具的真实下载目录。

    复用引擎 /download 的音源救援、音质选择与歌词生成逻辑；
    下载目录与引擎一致，才能被启动器的额度计数正确统计。
    """
    done = pyqtSignal(bool, str)

    def __init__(self, name, artist, base=None, parent=None):
        super().__init__(parent)
        self.name = name
        self.artist = artist
        self.base = base or ENGINE_BASE

    def _opener(self):
        # 显式禁用代理，确保 127.0.0.1 回环直连
        return urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def run(self):
        opener = self._opener()
        try:
            from urllib.parse import urlencode, unquote
            keyword = f"{self.name} {self.artist}".strip()
            search_url = self.base + "/search?" + urlencode(
                {"q": keyword, "type": "song"})
            with opener.open(
                    urllib.request.Request(
                        search_url, headers={"User-Agent": "LaoChenMusic/1.5"}),
                    timeout=20) as resp:
                html = resp.read().decode("utf-8", errors="replace")

            import html as html_mod
            page = html_mod.unescape(html)
            matches = re.findall(r'href="([^"]*/download\?[^"]+)"', page)
            if not matches:
                self.done.emit(False, "未找到匹配歌曲，请稍后重试或换一首")
                return
            link = matches[0]
            if link.startswith("/"):
                # 引擎页面里的链接是相对根路径（/download），需补上 /music 前缀
                link = self.base.split("/music")[0] + link

            # 确定下载目录：优先设置里的自定义目录，否则默认目录
            from core.usage import download_dirs
            dirs = download_dirs()
            target_dir = next((d for d in dirs if d.exists()), dirs[0] if dirs else None)
            if target_dir is None:
                self.done.emit(False, "无法确定下载目录")
                return
            target_dir.mkdir(parents=True, exist_ok=True)

            with opener.open(
                    urllib.request.Request(
                        link, headers={"User-Agent": "LaoChenMusic/1.5"}),
                    timeout=90) as resp:
                data = resp.read()
                disposition = resp.headers.get("Content-Disposition", "")
                filename = None
                m = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)"?', disposition, re.I)
                if m:
                    filename = unquote(m.group(1))
                if not filename:
                    filename = f"{self.name} - {self.artist}.mp3"
                filename = re.sub(r'[\\/:*?"<>|]', "_", filename).strip()

            out = target_dir / filename
            out.write_bytes(data)
            self.done.emit(True, f"下载完成：{out.name}（{len(data)//1024} KB）")
        except Exception as exc:
            self.done.emit(False, "下载失败：" + str(exc)[:140])


class MusicPanel(QWidget):
    """独立资讯面板窗口。"""

    def __init__(self, ensure_engine=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("音乐资讯 · 歌手分类 / 新歌 / 抖音热歌")
        self.resize(860, 620)
        self.data = _load_data()
        self._fetch_thread = None
        self._dl_thread = None
        self._ensure_engine = ensure_engine
        self._pending = None          # (name, artist)
        self._engine_wait_tries = 0
        self._engine_timer = QTimer(self)
        self._engine_timer.setInterval(400)
        self._engine_timer.timeout.connect(self._wait_engine)
        self._build_ui()
        self._render()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        head = QHBoxLayout()
        title = QLabel("🎵 音乐资讯中心")
        title.setStyleSheet("font-size:20px;font-weight:700;color:#0f172a;")
        head.addWidget(title)
        head.addStretch(1)
        btn_refresh = QPushButton("刷新在线资讯")
        btn_refresh.clicked.connect(self.refresh_online)
        head.addWidget(self._note_label())
        head.addWidget(btn_refresh)
        root.addLayout(head)

        self.tabs = QTabWidget()
        self.list_artist = QListWidget()
        self.list_new = QListWidget()
        self.list_douyin = QListWidget()
        for lst in (self.list_artist, self.list_new, self.list_douyin):
            lst.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
            lst.setStyleSheet(
                "QListWidget{font-size:14px;padding:4px;}"
                "QListWidget::item{padding:8px;border-bottom:1px solid #eef2f7;}"
                "QListWidget::item:selected{background:#dbeafe;}")
            lst.itemDoubleClicked.connect(self._on_download)

        self.tabs.addTab(self._wrap(self.list_artist, "双击歌手可搜索其热门歌曲"), "男女歌手分类")
        self.tabs.addTab(self._wrap(self.list_new, "双击歌曲可搜索并下载"), "最新发布资讯")
        self.tabs.addTab(self._wrap(self.list_douyin, "双击歌曲可搜索并下载（走现有音源）"), "抖音热歌榜")
        root.addWidget(self.tabs)

        foot = QLabel(
            "提示：双击条目即可下载。程序会自动识别本机服务端口；若音乐工具未运行会自动启动，无需手动操作。"
            "抖音热歌走工具内置的多音源匹配，不直连抖音。")
        foot.setWordWrap(True)
        foot.setStyleSheet("font-size:12px;color:#64748b;")
        root.addWidget(foot)

        self.status = QLabel("")
        self.status.setStyleSheet("font-size:12px;color:#2563eb;")
        root.addWidget(self.status)

    def _note_label(self):
        self.lbl_version = QLabel("内置数据")
        self.lbl_version.setStyleSheet("font-size:12px;color:#64748b;")
        return self.lbl_version

    def _wrap(self, lst, tip):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        lab = QLabel(tip)
        lab.setStyleSheet("font-size:12px;color:#64748b;")
        lay.addWidget(lab)
        lay.addWidget(lst)
        return w

    def _render(self):
        self.lbl_version.setText("数据版本：" + str(self.data.get("version", "内置")))
        self.list_artist.clear()
        for gender, artists in (self.data.get("artist_categories") or {}).items():
            header = QListWidgetItem(f"—— {gender} ——")
            header.setFlags(Qt.ItemFlag.NoItemFlags)
            f = QFont(); f.setBold(True)
            header.setFont(f)
            self.list_artist.addItem(header)
            for a in artists:
                name = a.get("name", "").strip() if isinstance(a, dict) else str(a)
                self.list_artist.addItem(QListWidgetItem(f"  {name}"))

        self.list_new.clear()
        for s in self.data.get("new_releases", []):
            self.list_new.addItem(QListWidgetItem(
                f"[{s.get('tag', '歌曲')}] {s.get('name', '')} — {s.get('artist', '')}  ({s.get('date', '')})"))

        self.list_douyin.clear()
        for s in self.data.get("douyin_hot", []):
            self.list_douyin.addItem(QListWidgetItem(
                f"#{s.get('rank', '?')}  {s.get('name', '')} — {s.get('artist', '')}  热度 {s.get('heat', '')}"))

    def refresh_online(self):
        self.status.setText("正在获取在线资讯…")
        self._fetch_thread = FetchThread()
        self._fetch_thread.done.connect(self._on_fetched)
        self._fetch_thread.start()

    def _on_fetched(self, data, err):
        if data:
            self.data = data
            try:
                DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
                DATA_FILE.write_text(
                    json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception:
                pass
            self._render()
            self.status.setText("在线资讯已更新")
        else:
            self.status.setText(err or "在线资讯获取失败，继续使用内置数据")

    def _on_download(self, item):
        text = item.text()

        # 歌手分类条目：只监听歌手名，搜索其热门歌曲
        if text.startswith("  "):
            query = text.strip()
            self._run_download(query, "")
            return

        # 歌曲类条目统一用「歌名 — 歌手」结构解析
        if " — " in text:
            song_part = text.split("] ", 1)[-1] if "]" in text else text
            name = song_part.split(" — ", 1)[0].strip()
            artist_part = song_part.split(" — ", 1)[1]
            # 去掉尾部热度/日期信息
            artist = re.split(r"\s{2,}|\(", artist_part)[0].strip()
            query = f"{name} {artist}".strip()
            self._run_download(query, "")
            return

        self.status.setText("无法识别该条目")

    def _run_download(self, name, artist):
        if not name:
            return
        if self._engine_timer.isActive():
            self.status.setText("音乐工具正在启动，请稍候…")
            return
        base = probe_engine_base()
        if base:
            self._start_download(name, artist, base)
            return

        # 引擎未运行：优先用安装包自带引擎拉起（受启动器托管，额度逻辑一致）
        if not ENGINE_EXE.exists():
            msg = ("安装包不完整：未找到内置音乐引擎。\n"
                   "请重新下载并解压完整安装包，再运行启动器。")
            self.status.setText(msg.splitlines()[0])
            QMessageBox.warning(self, "需要修复安装", msg)
            return

        self._pending = (name, artist)
        self._engine_wait_tries = 0
        self.status.setText("音乐工具未运行，正在自动启动…")
        if self._ensure_engine:
            try:
                started = self._ensure_engine()
            except Exception as exc:
                started = False
                self.status.setText("自动启动音乐工具失败：" + str(exc)[:100])
            if started is False:  # 额度不足/启动失败时不再空等 16 秒
                self._pending = None
                return
        self._engine_timer.start()

    def _wait_engine(self):
        base = probe_engine_base()
        if base:
            self._engine_timer.stop()
            pending = self._pending
            self._pending = None
            if pending:
                self._start_download(pending[0], pending[1], base)
            return
        self._engine_wait_tries += 1
        self.status.setText(
            f"正在等待音乐工具启动…（{self._engine_wait_tries}/40）")
        if self._engine_wait_tries >= 40:  # 约 16 秒
            self._engine_timer.stop()
            self._pending = None
            msg = ("音乐工具已启动但服务未就绪，可能是端口被其他程序占用。\n"
                   "请关闭占用端口的程序后重启软件，或从启动器点「启动音乐工具」重试。")
            self.status.setText(msg.splitlines()[0])
            QMessageBox.warning(self, "下载未完成", msg)

    def _start_download(self, name, artist, base):
        self.status.setText(f"正在搜索并下载：{name} …")
        self._dl_thread = DownloadThread(name, artist, base=base)
        self._dl_thread.done.connect(self._on_download_done)
        self._dl_thread.start()

    def _on_download_done(self, ok, msg):
        self.status.setText(msg)
        if not ok:
            QMessageBox.warning(self, "下载未完成", msg)
