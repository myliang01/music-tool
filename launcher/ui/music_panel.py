"""音乐资讯面板：男女歌手分类 / 最新发布资讯 / 抖音热歌榜。

数据：内置种子 JSON（离线可用）+ 在线 JSON 可刷新。
点击歌曲：调用音乐工具引擎本地 HTTP API（/search -> /download），
通过引擎自身的下载逻辑与多音源救援能力完成下载，不改动引擎。
"""
import json
import re
import urllib.request
from pathlib import Path

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTabWidget, QListWidget, QListWidgetItem,
    QPushButton, QLabel, QLineEdit, QMessageBox, QAbstractItemView,
)

from core.config import APP_DIR, BASE_DIR

# 种子数据打进包内（BASE_DIR），在线更新后写回用户目录（APP_DIR）便于持久化
SEED_FILE = BASE_DIR / "data" / "music_news.json"
DATA_FILE = APP_DIR / "data" / "music_news.json"
ONLINE_URL = (
    "https://raw.githubusercontent.com/myliang01/music-tool/main/"
    "launcher/data/music_news.json"
)
ENGINE_BASE = "http://127.0.0.1:8080/music"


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

    def __init__(self, name, artist, parent=None):
        super().__init__(parent)
        self.name = name
        self.artist = artist

    def _opener(self):
        # 显式禁用代理，确保 127.0.0.1 回环直连
        return urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def run(self):
        opener = self._opener()
        try:
            from urllib.parse import urlencode, unquote
            keyword = f"{self.name} {self.artist}".strip()
            search_url = ENGINE_BASE + "/search?" + urlencode(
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
                link = ENGINE_BASE.split("/music")[0] + link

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
            self.done.emit(
                False,
                "下载失败（请先启动音乐工具）：" + str(exc)[:120])


class MusicPanel(QWidget):
    """独立资讯面板窗口。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("音乐资讯 · 歌手分类 / 新歌 / 抖音热歌")
        self.resize(860, 620)
        self.data = _load_data()
        self._fetch_thread = None
        self._dl_thread = None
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
            "提示：点击条目将调用「老陈的音乐工具」本地服务搜索并下载；"
            "请先启动音乐工具。抖音热歌走工具内置的多音源匹配，不直连抖音。")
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
        self.status.setText(f"正在搜索并下载：{name} …")
        self._dl_thread = DownloadThread(name, artist)
        self._dl_thread.done.connect(self._on_download_done)
        self._dl_thread.start()

    def _on_download_done(self, ok, msg):
        self.status.setText(msg)
        if not ok:
            QMessageBox.warning(self, "下载未完成", msg)
