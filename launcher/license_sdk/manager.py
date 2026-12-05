"""授权管理器 - 每个软件一个产品 ID、一个专属机器码，共用同一套验证逻辑

新软件接入示例：
    from license_sdk import LicenseManager
    mgr = LicenseManager("my_app")          # 机器码按产品派生，跨软件不通用
    info = mgr.current()                    # 无授权时自动给出试用档
    if not info["unlimited"] and info["limits"].get("tasks", 0) <= used:
        ...
"""
from datetime import date
from pathlib import Path

from .codec import LABELS, LicenseError, parse
from .machine import (
    LEGACY_CODE_LEN, get_machine_code, is_product_machine_code,
    normalize_machine_code, product_token,
)
from .products import registry
from .public_key import PUBLIC_KEY_PEM

DEFAULT_STORE = Path.home() / ".license_center" / "licenses"


class LicenseManager:
    def __init__(self, product, store_dir=None, public_key_pem=PUBLIC_KEY_PEM, machine=None):
        self.product = str(product or "la").strip().lower()
        self.store_dir = Path(store_dir) if store_dir else DEFAULT_STORE
        self.path = self.store_dir / (self.product + ".key")
        self.public_key_pem = public_key_pem
        self._machine = machine

    # ---------- 机器码 ----------
    def get_machine_code(self):
        """本产品专属机器码；构造时传入 machine 则视为已是本产品码"""
        if self._machine:
            return self._machine if is_product_machine_code(self._machine) \
                else get_machine_code(self.product)
        return get_machine_code(self.product)

    # ---------- 授权文件 ----------
    def read_key(self):
        try:
            return self.path.read_text(encoding="utf-8").strip()
        except Exception:
            return ""

    def write_key(self, key):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(str(key or "").strip(), encoding="utf-8")

    def clear(self):
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass

    # ---------- 默认试用档 ----------
    def default_info(self, reason=""):
        reg = registry()
        return {
            "valid": True,
            "reason": reason,
            "product": self.product,
            "product_name": reg.name(self.product),
            "type": "trial",
            "label": "未授权（试用模式）",
            "limits": dict(reg.trial_limits(self.product)),
            "expires": "",
            "id": "",
            "note": "",
            "account": "",
            "machine": self.get_machine_code(),
            "unlimited": False,
            "is_default": True,
        }

    def _invalid(self, reason):
        info = self.default_info(reason)
        info["valid"] = False
        info["is_default"] = False
        return info

    # ---------- 验签 ----------
    def verify_key(self, key, machine=None, account=None):
        """验证授权码，返回信息字典；无效时 valid=False 且 reason 说明原因。
        account 为当前登录的中转服务账号名；正式授权码必须与其绑定账号一致。
        """
        machine = machine or self.get_machine_code()
        try:
            data = parse(key, self.public_key_pem)
        except LicenseError as exc:
            info = self.default_info(str(exc))
            info["valid"] = False
            info["is_default"] = False
            return info

        # 产品隔离：一个软件的授权码不能用在另一个软件上
        reg = registry()
        expected = reg.get(self.product)
        actual = reg.get(data["product"])
        if not expected or not actual or expected.get("id") != actual.get("id"):
            return self._invalid("授权码不属于本软件")

        # 账号绑定：正式授权必须写明账号名，且与客户端当前登录账号一致
        bound_account = str(data.get("note") or "").strip()
        if data["type"] in ("pro", "super") and reg.account_required(self.product):
            if not bound_account:
                return self._invalid("授权码未绑定账号名，请联系作者重新签发")
            if not account:
                return self._invalid(f"请先登录账号 {bound_account} 后再激活授权码")
            if bound_account.lower() != str(account).strip().lower():
                return self._invalid(
                    f"授权码绑定账号 {bound_account}，与当前登录账号 {account} 不一致")

        bound = data["machine"]
        if data["type"] == "super":
            if bound != "*":
                info = self.default_info("超级授权码格式不正确")
                info["valid"] = False
                info["is_default"] = False
                return info
        elif bound != "*":
            bound_norm = normalize_machine_code(bound)
            machine_norm = normalize_machine_code(machine)
            token = product_token(self.product)
            if is_product_machine_code(bound_norm) and not bound_norm.startswith(token):
                info = self.default_info("授权码绑定的机器码属于其他软件")
            elif is_product_machine_code(machine_norm) and not machine_norm.startswith(token):
                info = self.default_info("当前机器码属于其他软件，请复制本软件专属机器码")
            elif len(bound_norm) == LEGACY_CODE_LEN or len(machine_norm) == LEGACY_CODE_LEN:
                info = self.default_info("旧版通用机器码已停用，请在软件中复制本软件专属机器码后重新签发")
            elif bound_norm != machine_norm:
                info = self.default_info("授权码与本软件机器码不匹配")
            else:
                info = None
            if info is not None:
                info["valid"] = False
                info["is_default"] = False
                return info

        expires = data["expires"]
        if data["type"] != "super" and expires:
            try:
                if date.fromisoformat(expires) < date.today():
                    info = self.default_info("授权码已过期")
                    info["valid"] = False
                    info["is_default"] = False
                    return info
            except ValueError:
                info = self.default_info("授权码有效期格式错误")
                info["valid"] = False
                info["is_default"] = False
                return info

        unlimited = data["type"] == "super"
        return {
            "valid": True,
            "reason": "",
            "product": expected.get("id", self.product),
            "product_name": reg.name(self.product),
            "type": data["type"],
            "label": LABELS.get(data["type"], "试用授权"),
            "limits": {} if unlimited else dict(data["limits"]),
            "expires": "" if unlimited else expires,
            "id": data["id"],
            "note": data["note"],
            "account": bound_account,
            "machine": bound,
            "unlimited": unlimited,
            "is_default": False,
            "version": data["version"],
        }

    def current(self, account=None):
        """当前生效授权：无授权或无效时回退到试用档"""
        key = self.read_key()
        if not key:
            return self.default_info()
        info = self.verify_key(key, account=account)
        return info if info["valid"] else self.default_info(info["reason"])

    def limits_text(self, info):
        if info.get("unlimited"):
            return "全功能 · 无时间与次数限制"
        return registry().limits_text(info.get("product", self.product), info.get("limits", {}))


__all__ = ["LicenseManager", "DEFAULT_STORE"]
