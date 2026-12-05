"""授权码编解码与 RSA-SHA256 验签

LA2（聚合版）：LA2.<base64url(载荷)>.<base64url(签名)>
载荷字段顺序固定为 v,p,i,n,m,t,l,e，l 为通用额度对象，字段顺序由产品定义决定。
n 字段现作为「账号名」：正式授权必须填写中转服务注册的用户名，并与登录账号一致。
LA1（旧版单产品）格式仍可解析，自动映射到产品 la 与 rooms/minutes 额度；
但 v2 密钥轮换后，旧钥签发的 LA1/LA2 授权码一律验签失败。
"""
import base64
import json
import uuid

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from .products import registry
from .public_key import PUBLIC_KEY_PEM

PREFIX_V2 = "LA2"
PREFIX_V1 = "LA1"
DEFAULT_PRODUCT = "la"
LABELS = {"trial": "试用授权", "pro": "专业授权", "super": "作者超级账号"}


class LicenseError(Exception):
    """授权码无效"""


def _b64encode(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(text):
    return base64.urlsafe_b64decode(str(text) + "=" * (-len(str(text)) % 4))


def new_id():
    return uuid.uuid4().hex[:8].upper()


def build_payload(product, lic_type, machine, limits, note="", expires="", license_id=None):
    """构造载荷 dict；字段顺序固定，保证 JS 与 Python 签发结果字节一致"""
    if lic_type not in LABELS:
        lic_type = "trial"
    ordered = registry().ordered_limits(product, limits or {})
    return {
        "v": 2,
        "p": str(product or DEFAULT_PRODUCT).strip().lower(),
        "i": str(license_id or new_id()),
        "n": str(note or ""),
        "m": "*" if lic_type == "super" else str(machine or ""),
        "t": lic_type,
        "l": ordered,
        "e": "" if lic_type == "super" else str(expires or ""),
    }


def payload_bytes(payload):
    keys = ["v", "p", "i", "n", "m", "t", "l", "e"]
    data = {key: payload.get(key) for key in keys}
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def sign(payload, private_key_pem):
    """用作者私钥签发授权码，private_key_pem 为 PEM 文本"""
    raw = payload_bytes(payload)
    private_key = serialization.load_pem_private_key(
        private_key_pem.encode("ascii") if isinstance(private_key_pem, str) else private_key_pem,
        password=None,
    )
    signature = private_key.sign(raw, padding.PKCS1v15(), hashes.SHA256())
    return PREFIX_V2 + "." + _b64encode(raw) + "." + _b64encode(signature)


def parse(key, public_key_pem=PUBLIC_KEY_PEM):
    """验签并解析载荷；失败抛 LicenseError。返回规范化后的 dict。"""
    parts = str(key or "").strip().split(".")
    if len(parts) != 3 or parts[0] not in (PREFIX_V1, PREFIX_V2):
        raise LicenseError("授权码格式不正确")
    try:
        raw = _b64decode(parts[1])
        signature = _b64decode(parts[2])
        public_key = serialization.load_pem_public_key(public_key_pem.encode("ascii"))
        public_key.verify(signature, raw, padding.PKCS1v15(), hashes.SHA256())
        data = json.loads(raw.decode("utf-8"))
    except (InvalidSignature, ValueError, TypeError, KeyError, UnicodeDecodeError):
        raise LicenseError("授权码无效或已损坏")
    except Exception:
        raise LicenseError("授权码验证失败")
    if not isinstance(data, dict):
        raise LicenseError("授权码载荷格式错误")

    version = parts[0]
    product = str(data.get("p") or DEFAULT_PRODUCT).strip().lower()
    limits = data.get("l")
    if not isinstance(limits, dict):
        # LA1 兼容：旧的 r/d 字段映射为通用额度
        limits = {}
        if "r" in data:
            limits["rooms"] = data["r"]
        if "d" in data:
            limits["minutes"] = data["d"]
    clean_limits = {}
    for name, value in limits.items():
        try:
            clean_limits[str(name)] = max(0, int(value))
        except (TypeError, ValueError):
            pass

    lic_type = str(data.get("t", "trial"))
    return {
        "version": version,
        "product": product,
        "id": str(data.get("i", "")),
        "note": str(data.get("n", "")),
        "machine": str(data.get("m", "")),
        "type": lic_type if lic_type in LABELS else "trial",
        "limits": clean_limits,
        "expires": str(data.get("e", "")),
    }


if __name__ == "__main__":
    import sys
    from pathlib import Path
    key = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        print(json.dumps(parse(key), ensure_ascii=False, indent=2))
    except LicenseError as exc:
        print("INVALID:", exc, file=sys.stderr)
        sys.exit(1)
