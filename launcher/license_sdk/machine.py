"""机器码 - 一个软件一个专属机器码（v2）

底层硬件指纹与旧版完全一致（MachineGuid / CPU / 磁盘 / MAC / 主机名），
但对外不再直接暴露“全软件通用码”：每个产品按 product_id 派生自己的
专属机器码，格式带 4 位产品前缀，例如 LAXX-A1B2-C3D4-E5F6-7890。

这样：
- 使用者在 A 软件看到的机器码，复制到 B 软件会直接验签失败；
- A 软件的授权码也无法用 B 软件的机器码激活；
- 作者仍可把使用者报送的旧版通用机器码一键换算成任意产品的专属码，
  不需要使用者重新跑软件或换电脑。

兼容旧接口：get_machine_code() 不带参数时返回旧版通用码（供老脚本使用）。
"""
import hashlib
import platform
import subprocess
import sys
import uuid

DEFAULT_PRODUCT = "la"
LEGACY_CODE_LEN = 16      # 旧版通用码：4 组 × 4 位
PRODUCT_CODE_LEN = 20     # 新版专属码：产品前缀 4 位 + 4 组 × 4 位


def _reg_value(root, path, name):
    try:
        import winreg
        with winreg.OpenKey(root, path) as key:
            value, _ = winreg.QueryValueEx(key, name)
        return str(value).strip()
    except Exception:
        return ""


def _wmic(command):
    try:
        out = subprocess.run(
            command, shell=True, capture_output=True, timeout=6,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        text = out.stdout.decode("utf-8", "ignore")
        lines = [x.strip() for x in text.splitlines() if x.strip() and "=" not in x]
        return lines[0] if lines else ""
    except Exception:
        return ""


def hardware_parts():
    parts = []
    if sys.platform == "win32":
        import winreg
        guid = _reg_value(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Cryptography", "MachineGuid")
        if guid:
            parts.append("G:" + guid)
        cpu = _reg_value(
            winreg.HKEY_LOCAL_MACHINE,
            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0", "ProcessorNameString")
        if cpu:
            parts.append("C:" + cpu)
        disk = _wmic("wmic diskdrive get serialnumber /value")
        if disk:
            parts.append("D:" + disk)
    parts.append("M:" + ("%012x" % uuid.getnode()))
    parts.append("N:" + platform.node())
    return parts


def normalize_machine_code(code):
    """去掉分隔符、统一大小写，便于比较"""
    return "".join(ch for ch in str(code or "").upper() if ch.isalnum())


def legacy_machine_code():
    """旧版全软件通用机器码（XXXX-XXXX-XXXX-XXXX），仅用于兼容/换算"""
    raw = "|".join(hardware_parts())
    digest = hashlib.sha256(raw.encode("utf-8", "ignore")).hexdigest()[:LEGACY_CODE_LEN].upper()
    return "-".join(digest[i:i + 4] for i in range(0, LEGACY_CODE_LEN, 4))


def product_token(product):
    """产品码前缀：固定 4 位大写字母数字（不足补 X）"""
    raw = "".join(ch for ch in str(product or DEFAULT_PRODUCT).upper() if ch.isalnum())
    return ((raw or "P") + "XXXX")[:4]


def is_product_machine_code(code):
    """判断是否是新版产品专属码（前缀 4 + 摘要 16）"""
    return len(normalize_machine_code(code)) == PRODUCT_CODE_LEN


def _format_code(token, digest):
    return "-".join([token] + [digest[i:i + 4] for i in range(0, 16, 4)])


def machine_code_for(product, source=None):
    """把旧版通用码换算成产品专属码；已是本产品专属码时原样返回。

    source 为空时读取本机硬件指纹。跨产品的专属码会被拒绝，避免作者签错产品。
    """
    product = str(product or DEFAULT_PRODUCT).strip().lower()
    token = product_token(product)
    raw = normalize_machine_code(source) if source is not None else ""
    if not raw:
        raw = normalize_machine_code(legacy_machine_code())
    if len(raw) == PRODUCT_CODE_LEN:
        if not raw.startswith(token):
            raise ValueError("该机器码属于其他软件，不能用于产品 " + product)
        return _format_code(token, raw[4:])
    if len(raw) != LEGACY_CODE_LEN:
        raise ValueError("机器码格式不正确（应为 4 组或 5 组 4 位字符）")
    digest = hashlib.sha256((raw + "|" + product).encode("utf-8")).hexdigest()[:16].upper()
    return _format_code(token, digest)


def get_machine_code(product=None):
    """不带参数返回旧版通用码；传入产品 ID 返回该产品专属机器码"""
    if product is None:
        return legacy_machine_code()
    return machine_code_for(product)


if __name__ == "__main__":
    print("legacy:", legacy_machine_code())
    print("la    :", get_machine_code("la"))
