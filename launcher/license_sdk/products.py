"""产品注册表 - 聚合授权中心支持的所有软件定义

产品定义来自 SDK 根目录的 products.json，新增软件只需追加一条记录，
无需改动 SDK 代码或签发工具。
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRODUCTS_PATH = ROOT / "products.json"

_FALLBACK = {
    "author": "老陈",
    "products": [{
        "id": "la",
        "name": "直播拆解工作台",
        "description": "",
        "trial_limits": {"rooms": 2, "minutes": 60},
        "default_limits": {"rooms": 6, "minutes": 0},
        "limit_labels": {"rooms": "最多直播间", "minutes": "累计分钟"},
        "limit_template": "最多 {rooms} 个直播间 · 累计 {minutes} 分钟",
        "account_required": True,
        "legacy_ids": ["live_analyzer", ""],
    }],
}


class ProductRegistry:
    def __init__(self, path=None):
        self.path = Path(path) if path else PRODUCTS_PATH
        self.data = _FALLBACK
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and isinstance(loaded.get("products"), list) and loaded["products"]:
                self.data = loaded
        except Exception:
            pass

    @property
    def author(self):
        return str(self.data.get("author", "老陈"))

    def all(self):
        return list(self.data.get("products", []))

    def get(self, product_id):
        target = str(product_id or "").strip().lower()
        for item in self.all():
            ids = [str(item.get("id", "")).lower()]
            ids += [str(x).lower() for x in item.get("legacy_ids", [])]
            if target in ids:
                return item
        return None

    def name(self, product_id):
        item = self.get(product_id)
        return str(item.get("name", product_id)) if item else str(product_id)

    def _limits(self, product_id, field):
        item = self.get(product_id) or {}
        limits = item.get(field) or item.get("default_limits") or {}
        return dict(limits) if isinstance(limits, dict) else {}

    def trial_limits(self, product_id):
        return self._limits(product_id, "trial_limits")

    def default_limits(self, product_id):
        return self._limits(product_id, "default_limits")

    def account_required(self, product_id):
        item = self.get(product_id) or {}
        return bool(item.get("account_required", False))

    def limit_labels(self, product_id):
        item = self.get(product_id) or {}
        labels = item.get("limit_labels") or {}
        return dict(labels) if isinstance(labels, dict) else {}

    def ordered_limits(self, product_id, limits):
        """按产品定义的字段顺序排列额度，保证 Python 与 JS 生成的 JSON 字节一致"""
        labels = self.limit_labels(product_id)
        result = {}
        for key in labels:
            if key in limits:
                result[key] = limits[key]
        for key, value in limits.items():
            if key not in result:
                result[key] = value
        return result

    def limits_text(self, product_id, limits):
        item = self.get(product_id) or {}
        try:
            minutes = int(limits.get("minutes", -1))
        except (TypeError, ValueError):
            minutes = -1
        if minutes == 0:
            return f"最多 {limits.get('rooms', '-')} 个直播间 · 无累计时长（按积分消耗）"
        template = str(item.get("limit_template", ""))
        if template:
            try:
                return template.format(**limits)
            except Exception:
                pass
        labels = self.limit_labels(product_id)
        if labels:
            return " · ".join(f"{name} {limits.get(key, 0)}" for key, name in labels.items())
        return " · ".join(f"{key} {value}" for key, value in limits.items())


_registry = None


def registry():
    global _registry
    if _registry is None:
        _registry = ProductRegistry()
    return _registry
