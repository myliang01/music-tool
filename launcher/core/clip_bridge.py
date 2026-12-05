"""本机剪贴板桥：让 WebView2 页面无需 Clipboard API 权限即可右键粘贴。

只监听 127.0.0.1，带固定 token；返回 Windows 系统剪贴板文本。
engine_slot.js 的右键菜单通过 fetch 读取后再插入输入框，全程不弹
「127.0.0.1 想要查看剪贴板」授权框。
"""
import ctypes
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

TOKEN = "laochen-clip-v1"
PORTS = (49877, 49878, 49879, 49880)

_server = None


def read_clipboard_text():
    """读取 Windows 剪贴板纯文本；非 Windows 或失败时返回空串。"""
    if not sys.platform.startswith("win"):
        return ""
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        cf_unicodetext = 13
        user32.OpenClipboard.argtypes = [ctypes.c_void_p]
        user32.OpenClipboard.restype = ctypes.c_int
        user32.GetClipboardData.argtypes = [ctypes.c_uint]
        user32.GetClipboardData.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        if not user32.OpenClipboard(0):
            return ""
        try:
            handle = user32.GetClipboardData(cf_unicodetext)
            if not handle:
                return ""
            ptr = kernel32.GlobalLock(handle)
            if not ptr:
                return ""
            try:
                return ctypes.wstring_at(ptr)
            finally:
                kernel32.GlobalUnlock(handle)
        finally:
            user32.CloseClipboard()
    except Exception:
        return ""


class _Handler(BaseHTTPRequestHandler):
    def _json(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def do_GET(self):
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        if (parsed.path != "/clipboard"
                or query.get("token", [""])[0] != TOKEN):
            self._json(403, {"error": "denied"})
            return
        self._json(200, {"text": read_clipboard_text()})

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def log_message(self, fmt, *args):
        pass


def start_clip_bridge():
    """启动剪贴板桥，返回实际端口；全部端口占用时返回 None。"""
    global _server
    if _server is not None:
        return _server.server_address[1]
    for port in PORTS:
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            _server = srv
            return port
        except OSError:
            continue
    return None
