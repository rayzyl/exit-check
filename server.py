#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
EXIT CHECK 本地服务

- 只监听 127.0.0.1
- GET  /                       index.html
- GET  /api/health             本地引擎状态
- POST /api/scan               {url} -> 创建扫描任务，返回 {jobId}
- GET  /api/scan/<jobId>       任务状态（轮询）：status / total / done / pending / results

启动：python server.py --open
"""
import argparse
import json
import os
import sys
import threading
import time
import urllib.parse
import uuid
import webbrowser
from concurrent.futures import ThreadPoolExecutor, as_completed
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import probe  # noqa: E402

try:
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

def _resource(name: str) -> str:
    base = getattr(sys, "_MEIPASS", BASE_DIR) if getattr(sys, "frozen", False) else BASE_DIR
    return os.path.join(base, name)


INDEX = _resource("index.html")
CONCURRENCY = 6
JOB_MAX = 40

_jobs = {}
_jobs_lock = threading.Lock()


def _now_ms():
    return int(time.time() * 1000)


def _new_job(url: str) -> str:
    jid = uuid.uuid4().hex[:12]
    job = {
        "id": jid, "status": "fetching", "error": None,
        "total": 0, "done": 0, "pending": [], "results": [],
        "startedAt": _now_ms(), "finishedAt": None, "elapsed": None,
    }
    with _jobs_lock:
        # 清理太老的已完成任务
        if len(_jobs) > JOB_MAX:
            old = sorted(
                ((k, v.get("finishedAt") or v["startedAt"]) for k, v in _jobs.items()),
                key=lambda x: x[1],
            )
            for k, _ in old[:len(_jobs) - JOB_MAX + 10]:
                _jobs.pop(k, None)
        _jobs[jid] = job
    threading.Thread(target=_run_job, args=(jid, url), daemon=True).start()
    return jid


def _fallback_result(node, index: int, err: str) -> dict:
    return {
        "id": f"n{index}", "fullName": node.get("fullName") or "", "name": node.get("name") or "",
        "flag": node.get("flag") or "", "tag": node.get("tag") or "", "type": node.get("type") or "",
        "proto": node.get("proto") or "", "server": node.get("server") or "", "port": node.get("port") or 0,
        "ip": None, "city": None, "country": None, "cc": None, "asn": None, "org": None,
        "latency": None, "status": "timeout", "google": "探测异常：" + (err[:60] if err else "未知错误"),
    }


def _run_job(jid: str, url: str):
    job = _jobs[jid]
    try:
        job["status"] = "fetching"
        nodes = probe.fetch_subscription(url)
        if not nodes:
            raise probe.EngineError("订阅里没有找到节点")
        job["total"] = len(nodes)
        job["pending"] = [n["fullName"] for n in nodes]
        job["status"] = "running"
        with ThreadPoolExecutor(max_workers=CONCURRENCY) as pool:
            futs = {pool.submit(probe.probe_node, n, i): i for i, n in enumerate(nodes)}
            for fut in as_completed(futs):
                idx = futs[fut]
                try:
                    res = fut.result()
                except Exception as e:
                    res = _fallback_result(nodes[idx], idx, repr(e))
                job["results"].append(res)
                try:
                    job["pending"].remove(res.get("fullName"))
                except ValueError:
                    pass
                job["done"] = len(job["results"])
        job["finishedAt"] = _now_ms()
        job["elapsed"] = round((job["finishedAt"] - job["startedAt"]) / 1000, 1)
        job["status"] = "done"
    except Exception as e:
        job["error"] = str(e) or type(e).__name__
        job["finishedAt"] = _now_ms()
        job["elapsed"] = round((job["finishedAt"] - job["startedAt"]) / 1000, 1)
        job["status"] = "error"


def _snapshot(job) -> dict:
    with _jobs_lock:
        return {
            "id": job["id"], "status": job["status"], "error": job["error"],
            "total": job["total"], "done": job["done"],
            "pending": list(job["pending"]), "results": list(job["results"]),
            "startedAt": job["startedAt"], "finishedAt": job["finishedAt"],
            "elapsed": job["elapsed"],
        }


CLASH_VERGE_PROFILES = [
    os.path.expandvars(r"%APPDATA%\io.github.clash-verge-rev.clash-verge-rev\profiles.yaml"),
    os.path.expandvars(r"%APPDATA%\clash-verge-rev\profiles.yaml"),
    os.path.join(os.path.expanduser("~"), "Library", "Application Support",
                 "io.github.clash-verge-rev.clash-verge-rev", "profiles.yaml"),
    os.path.join(os.path.expanduser("~"), ".config",
                 "io.github.clash-verge-rev.clash-verge-rev", "profiles.yaml"),
]


def _clash_profiles() -> dict:
    """读取 Clash Verge 的 profiles.yaml，列出其中的远程订阅（只读，不修改）。"""
    for p in CLASH_VERGE_PROFILES:
        if not os.path.exists(p):
            continue
        try:
            import yaml
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                doc = yaml.safe_load(f) or {}
            items = []
            for it in (doc.get("items") or []):
                if not isinstance(it, dict):
                    continue
                if it.get("type") == "remote" and it.get("url"):
                    host = urllib.parse.urlparse(it["url"]).netloc
                    items.append({
                        "uid": it.get("uid"),
                        "name": it.get("name") or host,
                        "url": it["url"],
                        "host": host,
                        "updated": it.get("updated") or 0,
                    })
            return {"ok": True, "source": p, "profiles": items}
        except Exception as e:
            return {"ok": False, "error": str(e), "profiles": []}
    return {"ok": False, "error": "未找到 Clash Verge 的 profiles.yaml", "profiles": []}


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class Handler(BaseHTTPRequestHandler):
    server_version = "ExitCheck/1.0"

    def log_message(self, fmt, *args):
        try:
            sys.stdout.write("[%s] %s\n" % (time.strftime("%H:%M:%S"), fmt % args))
            sys.stdout.flush()
        except Exception:
            pass

    # ---- helpers ----
    def _send_json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def _send_file(self, path, ctype):
        try:
            with open(path, "rb") as f:
                data = f.read()
        except Exception:
            self._send_json({"error": "not found"}, 404)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(data)
        except Exception:
            pass

    # ---- routes ----
    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path in ("/", "/index.html"):
            return self._send_file(INDEX, "text/html; charset=utf-8")
        if path == "/api/health":
            return self._send_json({
                "ok": True,
                "coreOk": os.path.exists(probe.CORE),
                "core": probe.CORE,
                "coreKind": probe.CORE_KIND,
                "version": "1.1.2",
            })
        if path == "/api/clash/profiles":
            return self._send_json(_clash_profiles())
        if path == "/api/settings":
            return self._send_json({
                "core": probe.CORE, "coreKind": probe.CORE_KIND,
                "settings": probe.load_settings(),
            })
        if path.startswith("/api/scan/"):
            jid = path[len("/api/scan/"):].strip("/")
            with _jobs_lock:
                job = _jobs.get(jid)
            if not job:
                return self._send_json({"error": "任务不存在"}, 404)
            return self._send_json(_snapshot(job))
        if path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        self._send_json({"error": "not found"}, 404)

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/scan":
            try:
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(min(n, 100000))
                data = json.loads(raw.decode("utf-8", errors="replace") or "{}")
                url = str(data.get("url", "")).strip()
                p = urllib.parse.urlparse(url)
                if p.scheme not in ("http", "https") or not p.netloc:
                    raise ValueError("请输入有效的 http(s) 订阅链接")
                jid = _new_job(url)
                return self._send_json({"jobId": jid})
            except Exception as e:
                return self._send_json({"error": str(e) or "请求无效"}, 400)
        if path == "/api/settings":
            try:
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(min(n, 10000))
                data = json.loads(raw.decode("utf-8", errors="replace") or "{}")
                core = str(data.get("core", "")).strip()
                if core:
                    probe.set_core(core)
                return self._send_json({"ok": True, "core": probe.CORE, "coreKind": probe.CORE_KIND})
            except Exception as e:
                return self._send_json({"error": str(e) or "请求无效"}, 400)
        self._send_json({"error": "not found"}, 404)


def make_server(port: int) -> Server:
    return Server(("127.0.0.1", port), Handler)


def main():
    ap = argparse.ArgumentParser(description="EXIT CHECK local server")
    ap.add_argument("--port", type=int, default=8787)
    ap.add_argument("--open", action="store_true", help="启动后自动打开浏览器")
    args = ap.parse_args()

    srv = Server(("127.0.0.1", args.port), Handler)
    url = f"http://127.0.0.1:{args.port}/"
    print("=" * 46)
    print(" EXIT CHECK 已启动")
    print(" 地址 :", url)
    print(" 内核 :", probe.CORE, probe.CORE_KIND, "OK" if os.path.exists(probe.CORE) else "!! 缺失")
    print(" 关闭此窗口即可停止服务")
    print("=" * 46)
    if args.open:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
