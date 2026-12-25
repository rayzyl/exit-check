#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
EXIT CHECK 入口（桌面软件模式）

- 已有实例在运行：直接把浏览器打开到它，不再重复启动
- 否则：选端口启动本地服务 → 自动打开浏览器 → 显示一个小控制窗口
  （窗口里可以再次打开浏览器 / 复制地址 / 退出）
- 也可以加 --no-open 以无界面方式运行（用于测试或自动化）
"""
import argparse
import json
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser


def _free_port(start=8787, end=8800):
    for p in range(start, end + 1):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind(("127.0.0.1", p))
            s.close()
            return p
        except OSError:
            try:
                s.close()
            except Exception:
                pass
    return start


def _find_running(start=8787, end=8800):
    """已有 EXIT CHECK 实例在跑？返回端口。"""
    for p in range(start, end + 1):
        try:
            op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with op.open(f"http://127.0.0.1:{p}/api/health", timeout=0.3) as r:
                d = json.loads(r.read().decode("utf-8", "replace"))
            if isinstance(d, dict) and d.get("ok") is True:
                return p
        except Exception:
            pass
    return None


def _open_browser(url):
    try:
        if webbrowser.open(url):
            return True
    except Exception:
        pass
    if os.name == "nt":
        try:
            os.startfile(url)  # noqa: S606
            return True
        except Exception:
            pass
        try:
            import subprocess
            subprocess.Popen(["cmd", "/c", "start", "", url], shell=True)
            return True
        except Exception:
            pass
    return False


def _show_window(url, on_quit):
    """显示一个小的控制窗口（tkinter），返回 False 表示创建失败。"""
    try:
        import tkinter as tk
    except Exception:
        return False
    try:
        root = tk.Tk()
    except Exception:
        return False

    bg, fg, amber, muted, faint = "#0b0d0c", "#ece5d4", "#f0b443", "#8d9389", "#5f665e"
    root.title("EXIT CHECK")
    root.configure(bg=bg)
    root.geometry("440x210")
    root.resizable(False, False)

    tk.Label(root, text="EXIT CHECK", bg=bg, fg=amber,
             font=("Bahnschrift", 18, "bold")).pack(pady=(18, 2))
    tk.Label(root, text="本地服务已启动 · 打开网页即可开始检测", bg=bg, fg=muted,
             font=("Microsoft YaHei UI", 9)).pack()

    url_var = tk.StringVar(value=url)
    ent = tk.Entry(root, textvariable=url_var, bg="#131715", fg=fg, insertbackground=fg,
                   relief="flat", font=("Consolas", 10), justify="center", width=42)
    ent.pack(pady=12)
    ent.configure(state="readonly")

    def copy_url():
        try:
            root.clipboard_clear()
            root.clipboard_append(url)
            root.update()
            btn_copy.configure(text="已复制")
            root.after(1200, lambda: btn_copy.configure(text="复制地址"))
        except Exception:
            pass

    def quit_app():
        try:
            on_quit()
        except Exception:
            pass
        try:
            root.destroy()
        except Exception:
            pass

    frm = tk.Frame(root, bg=bg)
    frm.pack(pady=2)
    tk.Button(frm, text="打开浏览器", command=lambda: _open_browser(url), bg=amber, fg="#15120a",
              activebackground="#ffc45a", relief="flat", padx=14, pady=5,
              font=("Microsoft YaHei UI", 9, "bold")).pack(side="left", padx=5)
    btn_copy = tk.Button(frm, text="复制地址", command=copy_url, bg="#232a26", fg=fg,
                         activebackground="#2c3530", relief="flat", padx=14, pady=5,
                         font=("Microsoft YaHei UI", 9))
    btn_copy.pack(side="left", padx=5)
    tk.Button(frm, text="退出", command=quit_app, bg="#232a26", fg=fg,
              activebackground="#2c3530", relief="flat", padx=14, pady=5,
              font=("Microsoft YaHei UI", 9)).pack(side="left", padx=5)

    tk.Label(root, text="关闭此窗口将停止本地服务", bg=bg, fg=faint,
             font=("Microsoft YaHei UI", 8)).pack(pady=(8, 0))
    root.protocol("WM_DELETE_WINDOW", quit_app)
    try:
        root.attributes("-topmost", True)
        root.after(600, lambda: root.attributes("-topmost", False))
    except Exception:
        pass
    root.mainloop()
    return True


def main():
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--no-open", action="store_true")
    ap.add_argument("--no-window", action="store_true")
    args, _ = ap.parse_known_args()

    # 单实例：已有实例在跑就直接打开它，不再重复起服务
    if not args.port and not args.no_open:
        existing = _find_running()
        if existing:
            _open_browser(f"http://127.0.0.1:{existing}/")
            return

    port = args.port or _free_port()
    import server
    srv = server.make_server(port)
    url = f"http://127.0.0.1:{port}/"
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    if not args.no_open:
        threading.Timer(0.8, lambda: _open_browser(url)).start()

    if args.no_open or args.no_window:
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
        return

    if not _show_window(url, srv.shutdown):
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as e:
        if os.name == "nt":
            try:
                import ctypes
                ctypes.windll.user32.MessageBoxW(None, str(e), "EXIT CHECK", 16)
            except Exception:
                pass
        raise
