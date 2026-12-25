#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
EXIT CHECK 探测引擎

流程：订阅链接 -> 下载内容 -> 解析成节点（Clash YAML 优先，base64/sing-box 走 HiddifyCli 转换）->
每个节点用 Clash Verge 自带的 mihomo 内核起一个临时实例（本地随机端口）->
经它请求 ipify/ipinfo 拿到出口 IP 与归属 -> 请求 google.com 判断地区 -> 关闭实例。

依赖 PyYAML（解析 clash yaml）。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CREATE_NO_WINDOW = 0x08000000


def _app_dir() -> str:
    """打包后为 exe 所在目录，否则为脚本目录。"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return BASE_DIR


def _settings_file() -> str:
    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, "ExitCheck", "settings.json")
    return os.path.join(os.path.expanduser("~"), ".config", "exitcheck", "settings.json")


def load_settings() -> dict:
    try:
        with open(_settings_file(), "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save_settings(d: dict):
    try:
        p = _settings_file()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def _kind_from_path(p: str) -> str:
    return "mihomo" if "mihomo" in os.path.basename(p).lower() else "singbox"


def _core_candidates():
    cands = []
    saved = load_settings().get("core")
    if saved:
        cands.append(saved)
    env = os.environ.get("EXITCHECK_CORE")
    if env:
        cands.append(env)
    appdir = _app_dir()
    for name in ("verge-mihomo.exe", "verge-mihomo-alpha.exe", "mihomo.exe", "mihomo", "HiddifyCli.exe"):
        cands.append(os.path.join(appdir, name))
    # Clash Verge 常见安装目录
    localapp = os.environ.get("LOCALAPPDATA", "")
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    dirs = [
        r"D:\Clash Verge",
        r"C:\Clash Verge",
        os.path.join(pf, "Clash Verge"),
        os.path.join(pf86, "Clash Verge"),
        os.path.join(localapp, "Programs", "Clash Verge"),
        os.path.join(localapp, "Programs", "clash-verge"),
        os.path.join(localapp, "Programs", "clash-verge-rev"),
        "/Applications/Clash Verge.app/Contents/MacOS",
        "/usr/local/bin",
    ]
    for d in dirs:
        if d:
            for name in ("verge-mihomo.exe", "mihomo", "verge-mihomo"):
                cands.append(os.path.join(d, name))
    for exe in ("verge-mihomo.exe", "mihomo.exe", "mihomo", "verge-mihomo", "HiddifyCli.exe", "HiddifyCli"):
        w = shutil.which(exe)
        if w:
            cands.append(w)
    return cands


def find_core():
    """返回 (路径, 类型)。优先 Clash Verge 自带的 mihomo 内核。"""
    for c in _core_candidates():
        if c and os.path.exists(c):
            return c, _kind_from_path(c)
    return r"D:\Clash Verge\verge-mihomo.exe", "mihomo"


def set_core(path: str):
    global CORE, CORE_KIND
    path = os.path.abspath(path)
    if not os.path.exists(path):
        raise EngineError("内核路径不存在：" + path)
    CORE = path
    CORE_KIND = _kind_from_path(path)
    s = load_settings()
    s["core"] = path
    save_settings(s)
    return CORE, CORE_KIND


CORE, CORE_KIND = find_core()


def _find_hiddify():
    if os.name == "nt":
        for p in (r"D:\Hiddify\HiddifyCli.exe",
                  os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Hiddify", "HiddifyCli.exe"),
                  os.path.join(_app_dir(), "HiddifyCli.exe")):
            if p and os.path.exists(p):
                return p
    return shutil.which("HiddifyCli.exe") or shutil.which("HiddifyCli") or ""


HIDDIFY_CORE = _find_hiddify()
# 仅用于把 base64 节点串 / sing-box JSON 转成节点（存在就用）
PARSE_CORE = HIDDIFY_CORE

CLASH_TYPES = {
    "ss", "ssr", "vmess", "vless", "trojan", "hysteria", "hysteria2",
    "tuic", "wireguard", "socks5", "http", "snell", "anytls",
}

REAL_TYPES = {
    "vless", "vmess", "trojan", "shadowsocks", "shadowsocksr", "hysteria",
    "hysteria2", "tuic", "wireguard", "anytls", "ssh", "socks", "http",
}
INFO_RE = re.compile(
    r"(剩余流量|距离下次|套餐到期|导航页|官网|客服|过期|到期|重置|流量|expire|traffic|website|订阅?)",
    re.I,
)

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

_CC_NAME = {
    "US": "美国", "GB": "英国", "UK": "英国", "DE": "德国", "FR": "法国",
    "JP": "日本", "KR": "韩国", "SG": "新加坡", "HK": "中国香港",
    "TW": "中国台湾", "CA": "加拿大", "AU": "澳大利亚", "IN": "印度",
    "RU": "俄罗斯", "ID": "印度尼西亚", "TH": "泰国", "MY": "马来西亚",
    "PH": "菲律宾", "TR": "土耳其", "VN": "越南", "NL": "荷兰",
    "SE": "瑞典", "CH": "瑞士", "IT": "意大利", "ES": "西班牙",
    "PL": "波兰", "UA": "乌克兰", "BR": "巴西", "MX": "墨西哥",
    "AR": "阿根廷", "AE": "阿联酋", "IL": "以色列", "SA": "沙特阿拉伯",
    "ZA": "南非", "NZ": "新西兰", "IE": "爱尔兰", "FI": "芬兰",
    "NO": "挪威", "DK": "丹麦", "AT": "奥地利", "BE": "比利时",
    "CZ": "捷克", "PT": "葡萄牙", "RO": "罗马尼亚", "KZ": "哈萨克斯坦",
    "PK": "巴基斯坦", "BD": "孟加拉国", "IR": "伊朗", "EG": "埃及",
    "NG": "尼日利亚", "KE": "肯尼亚", "CN": "中国", "MO": "中国澳门",
}


class EngineError(Exception):
    pass


# --------------------------------------------------------------------------
# 订阅抓取 / 解析
# --------------------------------------------------------------------------
def http_get_text(url: str, ua: str, timeout: float = 20.0, max_bytes: int = 8 * 1024 * 1024) -> str:
    """抓取订阅内容。先直连，失败再走系统代理（注册表/环境变量）。"""
    last_err = None
    for handlers in ([urllib.request.ProxyHandler({})], None):
        try:
            if handlers is None:
                opener = urllib.request.build_opener()
            else:
                opener = urllib.request.build_opener(*handlers)
            req = urllib.request.Request(url, headers={
                "User-Agent": ua,
                "Accept": "*/*",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            })
            with opener.open(req, timeout=timeout) as r:
                data = r.read(max_bytes + 1)
            if len(data) > max_bytes:
                raise EngineError("订阅内容过大（超过 8MB）")
            return data.decode("utf-8", errors="replace")
        except EngineError:
            raise
        except Exception as e:
            last_err = e
    raise EngineError("下载订阅失败：" + _short_err(last_err))


def _short_err(e) -> str:
    if e is None:
        return "未知错误"
    msg = str(e)
    msg = msg.replace("\n", " ")[:80]
    return f"{type(e).__name__}: {msg}" if msg else type(e).__name__


def _extract_json_from_parse(stdout: str):
    """HiddifyCli parse 输出的第一行是 'Convert using json' 之类的提示，后面才是 JSON。"""
    dec = json.JSONDecoder()
    idx = stdout.find("{")
    while idx != -1:
        try:
            obj, end = dec.raw_decode(stdout, idx)
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
        idx = stdout.find("{", idx + 1)
    return None


def _split_label(full: str):
    """把 '🇹🇭 泰国A[BGP]' 拆成 flag / name / tag。"""
    s = (full or "").strip()
    flag = ""
    rest = s
    m = re.match(r"^([\U0001F1E6-\U0001F1FF]{2})\s*", s)
    if m:
        flag = m.group(1)
        rest = s[m.end():]
    else:
        # 其它 emoji 前缀（如 🚀）
        m2 = re.match(r"^([^\w\s\u4e00-\u9fff]+)\s*", s)
        if m2 and len(m2.group(1)) <= 4:
            flag = m2.group(1)
            rest = s[m2.end():]
    m = re.match(r"^(.*?)\s*[\[\(（]([^\]\)）]+)[\]\)）]\s*$", rest)
    if m and m.group(1).strip():
        name, tag = m.group(1).strip(), m.group(2).strip()
    else:
        name, tag = rest.strip(), ""
    return flag, name or rest or s, tag


def _type_label(t: str) -> str:
    t = (t or "").lower()
    return {
        "vless": "VLESS", "vmess": "VMess", "trojan": "Trojan",
        "shadowsocks": "Shadowsocks", "hysteria2": "Hysteria2",
        "hysteria": "Hysteria", "tuic": "TUIC", "wireguard": "WireGuard",
        "anytls": "AnyTLS", "socks": "SOCKS", "http": "HTTP",
    }.get(t, t)


def _proto_label(ob: dict) -> str:
    base = _type_label(ob.get("type", ""))
    tls = ob.get("tls") or {}
    if tls.get("reality", {}).get("enabled"):
        return base + " · REALITY"
    if tls.get("enabled"):
        return base + " · TLS"
    return base


def _clash_type_label(t: str) -> str:
    return {
        "ss": "Shadowsocks", "ssr": "ShadowsocksR", "vmess": "VMess",
        "vless": "VLESS", "trojan": "Trojan", "hysteria": "Hysteria",
        "hysteria2": "Hysteria2", "tuic": "TUIC", "wireguard": "WireGuard",
        "socks5": "SOCKS5", "http": "HTTP", "snell": "Snell", "anytls": "AnyTLS",
    }.get((t or "").lower(), t)


def _clash_proto_label(p: dict) -> str:
    base = _clash_type_label(str(p.get("type", "")).lower())
    if p.get("reality-opts"):
        return base + " · REALITY"
    if p.get("tls") or str(p.get("type", "")).lower() in ("trojan", "hysteria2", "hysteria", "tuic"):
        return base + " · TLS"
    return base


def _nodes_from_clash_text(text: str) -> list:
    """解析 Clash / Clash Verge 的 YAML（含 proxies 列表）。"""
    try:
        import yaml
        doc = yaml.safe_load(text)
    except Exception:
        return []
    if not isinstance(doc, dict):
        return []
    proxies = doc.get("proxies")
    if not isinstance(proxies, list):
        return []
    nodes, seen = [], set()
    for p in proxies:
        if not isinstance(p, dict):
            continue
        name = str(p.get("name") or "").strip()
        if not name or INFO_RE.search(name):
            continue
        t = str(p.get("type") or "").lower()
        if t not in CLASH_TYPES:
            continue
        server, port = p.get("server"), p.get("port")
        if not server or not port:
            continue
        key = (name, server, port)
        if key in seen:
            continue
        seen.add(key)
        flag, short, tag = _split_label(name)
        nodes.append({
            "fullName": name, "name": short, "flag": flag, "tag": tag,
            "type": t, "proto": _clash_proto_label(p),
            "server": server, "port": port, "proxy": p,
        })
    return nodes


def _singbox_to_clash(ob: dict):
    """sing-box outbound -> Clash proxy dict（仅覆盖常见协议，作为兜底）。"""
    t = (ob.get("type") or "").lower()
    name = ob.get("tag") or ob.get("name") or "node"
    server, port = ob.get("server"), ob.get("server_port")
    if not server or not port:
        return None
    p = {"name": name, "server": server, "port": port}
    tls = ob.get("tls") or {}
    network = (ob.get("network") or "tcp").lower()
    if t == "shadowsocks":
        p.update({"type": "ss", "cipher": ob.get("method") or "chacha20-ietf-poly1305",
                  "password": ob.get("password") or "", "udp": True})
        if ob.get("plugin"):
            p["plugin"] = ob["plugin"]
            if ob.get("plugin_opts"):
                p["plugin-opts"] = ob["plugin_opts"]
        return p
    if t == "vless":
        p.update({"type": "vless", "uuid": ob.get("uuid") or "", "udp": True})
        if ob.get("flow"):
            p["flow"] = ob["flow"]
        if tls.get("enabled"):
            p["tls"] = True
            if tls.get("server_name"):
                p["servername"] = tls["server_name"]
            fp = (tls.get("utls") or {}).get("fingerprint")
            if fp:
                p["client-fingerprint"] = fp
            reality = tls.get("reality") or {}
            if reality.get("enabled"):
                p["reality-opts"] = {"public-key": reality.get("public_key") or "",
                                      "short-id": reality.get("short_id") or ""}
        if network != "tcp":
            p["network"] = network
            if network == "ws":
                ws = ob.get("ws") or {}
                p["ws-opts"] = {"path": ws.get("path") or "/"}
                if ws.get("headers"):
                    p["ws-opts"]["headers"] = ws["headers"]
            elif network == "grpc":
                p["grpc-opts"] = {"grpc-service-name": (ob.get("grpc") or {}).get("service_name") or ""}
        return p
    if t == "vmess":
        p.update({"type": "vmess", "uuid": ob.get("uuid") or "", "alterId": 0, "cipher": "auto", "udp": True})
        if tls.get("enabled"):
            p["tls"] = True
            if tls.get("server_name"):
                p["servername"] = tls["server_name"]
        if network == "ws":
            ws = ob.get("ws") or {}
            p["network"] = "ws"
            p["ws-opts"] = {"path": ws.get("path") or "/"}
        return p
    if t == "trojan":
        p.update({"type": "trojan", "password": ob.get("password") or "", "udp": True})
        if tls.get("server_name"):
            p["sni"] = tls["server_name"]
        return p
    if t == "hysteria2":
        p.update({"type": "hysteria2", "password": ob.get("password") or ""})
        if tls.get("server_name"):
            p["sni"] = tls["server_name"]
        return p
    if t == "tuic":
        p.update({"type": "tuic", "uuid": ob.get("uuid") or "", "password": ob.get("password") or ""})
        if tls.get("server_name"):
            p["sni"] = tls["server_name"]
        return p
    if t == "socks":
        p.update({"type": "socks5", "username": ob.get("username") or "", "password": ob.get("password") or ""})
        return p
    if t == "http":
        p.update({"type": "http", "username": ob.get("username") or "", "password": ob.get("password") or ""})
        return p
    return None


def _parse_singbox_with_hiddify(text: str) -> list:
    """用 HiddifyCli parse 把订阅文本（base64 节点串 / sing-box JSON / Clash YAML）转成节点。"""
    if not PARSE_CORE or not os.path.exists(PARSE_CORE):
        return []
    fd, path = tempfile.mkstemp(prefix="exitcheck_sub_", suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", errors="replace") as f:
            f.write(text)
        try:
            out = subprocess.run(
                [PARSE_CORE, "parse", path],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=40, creationflags=CREATE_NO_WINDOW,
            )
        except subprocess.TimeoutExpired:
            return []
        obj = _extract_json_from_parse(out.stdout or "")
        if obj is None:
            return []
        nodes = []
        for ob in obj.get("outbounds", []):
            if not isinstance(ob, dict):
                continue
            if ob.get("type") not in REAL_TYPES:
                continue
            tag = ob.get("tag", "")
            if INFO_RE.search(tag):
                continue
            if not ob.get("server"):
                continue
            flag, name, short_tag = _split_label(tag)
            nodes.append({
                "fullName": tag, "name": name, "flag": flag, "tag": short_tag,
                "type": ob.get("type", ""), "proto": _proto_label(ob),
                "server": ob.get("server"), "port": ob.get("server_port"),
                "outbound": ob,
            })
        seen, uniq = set(), []
        for n in nodes:
            k = (n["fullName"], n["server"], n["port"])
            if k in seen:
                continue
            seen.add(k)
            uniq.append(n)
        return uniq
    finally:
        try:
            os.remove(path)
        except Exception:
            pass


def parse_text_to_nodes(text: str, hint: str = "") -> list:
    """自动识别 Clash YAML / base64 节点串 / sing-box JSON，返回统一节点列表。"""
    clash_nodes = _nodes_from_clash_text(text)
    sb_nodes = []
    if not clash_nodes or CORE_KIND == "singbox":
        try:
            sb_nodes = _parse_singbox_with_hiddify(text)
        except Exception:
            sb_nodes = []
    if clash_nodes:
        if sb_nodes:
            by = {n["fullName"]: n for n in sb_nodes}
            for n in clash_nodes:
                if by.get(n["fullName"], {}).get("outbound"):
                    n["outbound"] = by[n["fullName"]]["outbound"]
        return clash_nodes
    if sb_nodes:
        for n in sb_nodes:
            pr = _singbox_to_clash(n["outbound"])
            if pr:
                n["proxy"] = pr
        return sb_nodes
    if not PARSE_CORE:
        raise EngineError("订阅格式无法识别（需要 Clash YAML，或安装 HiddifyCli 用于解析 base64/sing-box 订阅）")
    raise EngineError("订阅格式无法识别（未找到可解析的节点）")


def fetch_subscription(url: str) -> list:
    """抓取订阅并解析节点。按常见客户端 UA 依次尝试。"""
    uas = [
        "clash-verge/v1.7.7",
        "ClashMetaForAndroid/2.10.0",
        "Hiddify/4.1.0",
        "sing-box 1.10.0",
        "v2rayN/6.0",
        BROWSER_UA,
    ]
    last_err = None
    for ua in uas:
        try:
            text = http_get_text(url, ua)
            if not text or not text.strip():
                last_err = EngineError("订阅内容为空")
                continue
            nodes = parse_text_to_nodes(text, hint=ua)
            if nodes:
                return nodes
            last_err = EngineError("订阅里没有解析到节点")
        except EngineError as e:
            last_err = e
        except Exception as e:
            last_err = e
    msg = str(last_err) if last_err else "订阅解析失败"
    if "下载订阅失败" in msg:
        msg += "（请确认链接能在浏览器打开；必要时先开启代理后再试）"
    raise EngineError(msg)


# --------------------------------------------------------------------------
# 单节点探测
# --------------------------------------------------------------------------
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _opener(port: int, no_redirect: bool = False):
    ph = urllib.request.ProxyHandler({
        "http": f"http://127.0.0.1:{port}",
        "https": f"http://127.0.0.1:{port}",
    })
    if no_redirect:
        return urllib.request.build_opener(ph, _NoRedirect())
    return urllib.request.build_opener(ph)


def _free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _wait_port(port: int, timeout: float) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return True
        except Exception:
            time.sleep(0.15)
    return False


def _flag_from_cc(cc: str) -> str:
    cc = (cc or "").upper()
    if len(cc) != 2 or not cc.isalpha():
        return ""
    return chr(0x1F1E6 + ord(cc[0]) - 65) + chr(0x1F1E6 + ord(cc[1]) - 65)


def _get_json(opener, url: str, timeout: float):
    req = urllib.request.Request(url, headers={"User-Agent": "exitcheck/1.0"})
    with opener.open(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", errors="replace"))


def _parse_geo(data: dict, source: str):
    """统一成 {ip, city, country(cc), asn, org}。"""
    if not isinstance(data, dict):
        return {}
    if source == "ipinfo":
        org_full = data.get("org", "") or ""
        m = re.match(r"^(AS\d+)\s*(.*)$", org_full)
        asn, org = (m.group(1), m.group(2)) if m else ("", org_full)
        cc = (data.get("country") or "").upper()
        return {
            "ip": data.get("ip"), "city": data.get("city") or "",
            "country": _CC_NAME.get(cc, cc), "cc": cc, "asn": asn, "org": org,
        }
    if source == "ipsb":
        cc = (data.get("country_code") or "").upper()
        asn_num = data.get("asn")
        return {
            "ip": data.get("ip"), "city": data.get("city") or "",
            "country": _CC_NAME.get(cc, data.get("country") or cc), "cc": cc,
            "asn": f"AS{asn_num}" if asn_num else "",
            "org": data.get("asn_organization") or data.get("organization") or data.get("isp") or "",
        }
    if source == "ipapi":
        cc = (data.get("country_code") or "").upper()
        org_full = data.get("org", "") or ""
        m = re.match(r"^(AS\d+)\s*(.*)$", org_full)
        asn, org = (m.group(1), m.group(2)) if m else ("", org_full)
        return {
            "ip": data.get("ip"), "city": data.get("city") or "",
            "country": _CC_NAME.get(cc, data.get("country_name") or cc), "cc": cc,
            "asn": asn, "org": org or data.get("org") or "",
        }
    return {}


def lookup_geo(port: int, ip: str | None = None) -> dict:
    """通过代理查 IP 归属；多个数据源依次尝试。"""
    op = _opener(port)
    for url, src in (
        ("https://ipinfo.io/json", "ipinfo"),
        ("https://api.ip.sb/geoip", "ipsb"),
        ("https://ipapi.co/json/", "ipapi"),
    ):
        try:
            data = _get_json(op, url, 7)
            g = _parse_geo(data, src)
            if g.get("ip") or ip:
                g["ip"] = g.get("ip") or ip
                return g
        except Exception:
            continue
    # 代理内拿不到归属时，直接查 ipinfo（本机直连）
    if ip:
        try:
            op2 = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            data = _get_json(op2, f"https://ipinfo.io/{ip}/json", 5)
            g = _parse_geo(data, "ipinfo")
            if g.get("ip") or g.get("cc"):
                g["ip"] = ip
                return g
        except Exception:
            pass
    return {"ip": ip, "city": "", "country": "", "cc": "", "asn": "", "org": ""}


def check_google(port: int) -> dict:
    """请求 google.com 看是否 302 到 google.com.hk。"""
    op = _opener(port, no_redirect=True)
    try:
        req = urllib.request.Request("https://www.google.com/", headers={"User-Agent": BROWSER_UA})
        with op.open(req, timeout=9) as r:
            return {"status": "ok", "text": f"HTTP {r.status} · 无跳转"}
    except urllib.error.HTTPError as e:
        code = e.code
        loc = e.headers.get("Location") or ""
        host = loc.split("?")[0]
        if "google.com.hk" in loc:
            return {"status": "blocked", "text": f"{code} → www.google.com.hk · 判 CN/HK"}
        if 300 <= code < 400:
            return {"status": "ok", "text": f"{code} → {host}" if host else f"HTTP {code}"}
        return {"status": "timeout", "text": f"Google 返回 HTTP {code}"}
    except Exception as e:
        return {"status": "timeout", "text": "Google 判定失败：" + _short_err(e)[:60]}


def build_single_config(node: dict, port: int) -> dict:
    ob = json.loads(json.dumps(node.get("outbound") or node, ensure_ascii=False))
    ob["tag"] = "out"
    ob.pop("detour", None)
    return {
        "log": {"level": "error"},
        "dns": {
            "servers": [
                {"type": "udp", "tag": "ali", "server": "223.5.5.5"},
                {"type": "udp", "tag": "dnspod", "server": "119.29.29.29"},
            ],
            "final": "ali",
        },
        "inbounds": [{"type": "mixed", "tag": "in", "listen": "127.0.0.1", "listen_port": port}],
        "outbounds": [ob, {"type": "direct", "tag": "direct"}],
        "route": {"default_domain_resolver": "ali", "final": "out"},
    }


def build_mihomo_config(node: dict, port: int) -> dict:
    proxy = json.loads(json.dumps(node.get("proxy") or {}, ensure_ascii=False))
    if not proxy:
        pr = _singbox_to_clash(node.get("outbound") or node)
        if not pr:
            raise EngineError("无法转换为 Clash 节点")
        proxy = pr
    pname = str(proxy.get("name") or "probe-node")
    proxy["name"] = pname
    proxy.pop("dialer-proxy", None)
    return {
        "mixed-port": port,
        "allow-lan": False,
        "mode": "rule",
        "log-level": "error",
        "ipv6": False,
        "dns": {
            "enable": True, "ipv6": False, "enhanced-mode": "normal", "use-hosts": True,
            "default-nameserver": ["system", "223.5.5.5", "119.29.29.29"],
            # 节点域名解析走 DoH，避免 UDP 53 被拦导致 "dns resolve failed"
            "nameserver": ["https://223.5.5.5/dns-query", "https://doh.pub/dns-query",
                           "https://dns.alidns.com/dns-query"],
            "proxy-server-nameserver": ["https://doh.pub/dns-query", "https://dns.alidns.com/dns-query",
                                        "tls://223.5.5.5", "https://223.5.5.5/dns-query"],
        },
        "proxies": [proxy],
        "proxy-groups": [{"name": "PROBE", "type": "select", "proxies": [pname]}],
        "rules": ["MATCH,PROBE"],
    }


_port_lock = threading.Lock()
_used_ports = set()


def _alloc_port() -> int:
    with _port_lock:
        for _ in range(30):
            p = _free_port()
            if p not in _used_ports and p not in (12401, 12334, 12399):
                _used_ports.add(p)
                return p
    return _free_port()


def _release_port(p: int):
    with _port_lock:
        _used_ports.discard(p)


def probe_node(node: dict, index: int = 0) -> dict:
    """实测一个节点：出口 IP / 归属 / 延迟 / Google 判定。"""
    result = {
        "id": f"n{index}",
        "fullName": node.get("fullName") or node.get("name") or "",
        "name": node.get("name") or "",
        "flag": node.get("flag") or "",
        "tag": node.get("tag") or "",
        "type": node.get("type") or "",
        "proto": node.get("proto") or "",
        "server": node.get("server") or "",
        "port": node.get("port") or 0,
        "ip": None, "city": None, "country": None, "cc": None,
        "asn": None, "org": None,
        "latency": None,
        "status": "timeout",
        "google": "出口探测失败",
    }
    if not os.path.exists(CORE):
        result["google"] = "找不到内核：" + os.path.basename(CORE)
        return result
    port = _alloc_port()
    proc = None
    cfg_path = None
    tmp_dir = None
    try:
        try:
            if CORE_KIND == "mihomo":
                import yaml
                cfg = build_mihomo_config(node, port)
                tmp_dir = tempfile.mkdtemp(prefix="exitcheck_mihomo_")
                cfg_path = os.path.join(tmp_dir, "config.yaml")
                with open(cfg_path, "w", encoding="utf-8") as f:
                    yaml.safe_dump(cfg, f, allow_unicode=True, sort_keys=False)
                proc = subprocess.Popen(
                    [CORE, "-d", tmp_dir, "-f", cfg_path],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=CREATE_NO_WINDOW, cwd=tmp_dir,
                )
            else:
                cfg = build_single_config(node, port)
                fd, cfg_path = tempfile.mkstemp(prefix="exitcheck_node_", suffix=".json")
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(cfg, f, ensure_ascii=False)
                proc = subprocess.Popen(
                    [CORE, "srun", "-c", cfg_path],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=CREATE_NO_WINDOW, cwd=BASE_DIR,
                )
        except Exception as e:
            result["google"] = "启动内核失败：" + _short_err(e)[:50]
            return result

        if not _wait_port(port, 9):
            result["google"] = "节点未就绪（启动超时）"
            return result

        # 1) 出口 IP（主：ipify；备：ipinfo）
        ip_data = None
        try:
            t0 = time.time()
            d = _get_json(_opener(port), "https://api.ipify.org?format=json", 8)
            ip = (d or {}).get("ip")
            if ip:
                result["ip"] = ip
                result["latency"] = round((time.time() - t0) * 1000)
        except Exception:
            pass
        if not result["ip"]:
            try:
                t0 = time.time()
                ip_data = _get_json(_opener(port), "https://ipinfo.io/json", 8)
                ip = (ip_data or {}).get("ip")
                if ip:
                    result["ip"] = ip
                    result["latency"] = round((time.time() - t0) * 1000)
            except Exception:
                pass
        if not result["ip"]:
            result["google"] = "出口探测失败（代理超时或连接被拒）"
            return result

        # 2) 归属
        geo = _parse_geo(ip_data, "ipinfo") if ip_data else {}
        if not geo.get("cc"):
            geo = lookup_geo(port, result["ip"])
        result["city"] = geo.get("city") or ""
        result["country"] = geo.get("country") or ""
        result["cc"] = geo.get("cc") or ""
        result["asn"] = geo.get("asn") or ""
        result["org"] = geo.get("org") or ""
        if not result["flag"] and result["cc"]:
            result["flag"] = _flag_from_cc(result["cc"])

        # 3) Google 判定
        g = check_google(port)
        result["status"] = g["status"]
        result["google"] = g["text"]
        # 有出口 IP 但 Google 判定超时/非跳转时，归为 timeout
        if g["status"] not in ("ok", "blocked"):
            result["status"] = "timeout"
        return result
    finally:
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        if cfg_path:
            try:
                os.remove(cfg_path)
            except Exception:
                pass
        if tmp_dir:
            shutil.rmtree(tmp_dir, ignore_errors=True)
        _release_port(port)


# --------------------------------------------------------------------------
# 命令行调试入口
# --------------------------------------------------------------------------
def _cli():
    import argparse
    ap = argparse.ArgumentParser(description="EXIT CHECK probe engine")
    ap.add_argument("--url", help="订阅链接")
    ap.add_argument("--config", help="本地 sing-box 配置（调试用）")
    ap.add_argument("--limit", type=int, default=0, help="只测前 N 个节点")
    args = ap.parse_args()
    if args.url:
        nodes = fetch_subscription(args.url)
    elif args.config:
        text = open(args.config, "r", encoding="utf-8", errors="replace").read()
        nodes = parse_text_to_nodes(text)
    else:
        ap.print_help()
        return
    print(f"解析出 {len(nodes)} 个节点")
    if args.limit:
        nodes = nodes[:args.limit]
    for i, n in enumerate(nodes, 1):
        print(f"[{i}/{len(nodes)}] {n['fullName']} ...", flush=True)
        r = probe_node(n, i)
        print(f"    ip={r['ip']} {r['city']} {r['country']} {r['asn']} {r['org']}  {r['latency']}ms  {r['status']}  {r['google']}", flush=True)


if __name__ == "__main__":
    _cli()
