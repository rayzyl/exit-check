#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
EXIT CHECK 入口（桌面软件模式）

- 启动本地服务，弹出一个小的控制窗口，地址自动复制到剪贴板
- 不再自动拉起默认浏览器（避免触发 Edge 的 “existing instance is running with
  elevated privileges” 提示 —— 点 Yes 会重启 Edge 并关掉你已打开的标签页）
- 需要打开时由用户点「在浏览器打开」（或把剪贴板地址粘到自己的浏览器标签）
- 已有实例在运行时再次双击：提示地址并复制，不会再起新服务
- --no-open / --no-window：无界面模式（测试或自动化用）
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
    return False


def _copy_clipboard(text):
    try:
        import tkinter as tk
        r = tk.Tk()
        r.withdraw()
        r.clipboard_clear()
        r.clipboard_append(text)
        r.update()
        r.destroy()
        return True
    except Exception:
        return False


def _make_root(title, bg="#0b0d0c"):
    try:
        import tkinter as tk
    except Exception:
        return None
    try:
        root = tk.Tk()
    except Exception:
        return None
    root.title(title)
    root.configure(bg=bg)
    return root


def _show_window(url, on_quit):
    """显示控制窗口（tkinter）。返回 False 表示创建失败。"""
    root = _make_root("EXIT CHECK")
    if root is None:
        return False
    import tkinter as tk

    bg, fg, amber, muted, faint = "#0b0d0c", "#ece5d4", "#f0b443", "#8d9389", "#5f665e"
    root.geometry("460x230")
    root.resizable(False, False)

    tk.Label(root, text="EXIT CHECK", bg=bg, fg=amber,
             font=("Bahnschrift", 18, "bold")).pack(pady=(16, 2))
    copied = _copy_clipboard(url)
    sub = "本地服务已启动 · 地址已复制到剪贴板，粘贴到浏览器即可打开" if copied else "本地服务已启动 · 点「复制地址」后粘贴到浏览器打开"
    tk.Label(root, text=sub, bg=bg, fg=muted, font=("Microsoft YaHei UI", 9)).pack()

    url_var = tk.StringVar(value=url)
    ent = tk.Entry(root, textvariable=url_var, bg="#131715", fg=fg, insertbackground=fg,
                   relief="flat", font=("Consolas", 10), justify="center", width=44,
                   state="readonly")
    ent.pack(pady=12)

    def copy_url():
        if _copy_clipboard(url):
            btn_copy.configure(text="已复制")
            root.after(1200, lambda: btn_copy.configure(text="复制地址"))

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
    tk.Button(frm, text="在浏览器打开", command=lambda: _open_browser(url), bg=amber, fg="#15120a",
              activebackground="#ffc45a", relief="flat", padx=14, pady=5,
              font=("Microsoft YaHei UI", 9, "bold")).pack(side="left", padx=4)
    btn_copy = tk.Button(frm, text="复制地址", command=copy_url, bg="#232a26", fg=fg,
                         activebackground="#2c3530", relief="flat", padx=14, pady=5,
                         font=("Microsoft YaHei UI", 9))
    btn_copy.pack(side="left", padx=4)
    tk.Button(frm, text="退出", command=quit_app, bg="#232a26", fg=fg,
              activebackground="#2c3530", relief="flat", padx=14, pady=5,
              font=("Microsoft YaHei UI", 9)).pack(side="left", padx=4)

    tk.Label(root, text="关闭此窗口将停止本地服务", bg=bg, fg=faint,
             font=("Microsoft YaHei UI", 8)).pack(pady=(8, 0))
    root.protocol("WM_DELETE_WINDOW", quit_app)
    try:
        root.attributes("-topmost", True)
        root.after(800, lambda: root.attributes("-topmost", False))
    except Exception:
        pass
    root.mainloop()
    return True


def _show_existing(port):
    """已有实例在跑时：复制地址并提示。"""
    url = f"http://127.0.0.1:{port}/"
    _copy_clipboard(url)
    root = _make_root("EXIT CHECK 已在运行")
    if root is None:
        return
    import tkinter as tk
    bg, fg, amber, muted = "#0b0d0c", "#ece5d4", "#f0b443", "#8d9389"
    root.geometry("460x160")
    root.resizable(False, False)
    tk.Label(root, text="EXIT CHECK 已在运行", bg=bg, fg=amber,
             font=("Bahnschrift", 16, "bold")).pack(pady=(16, 4))
    tk.Label(root, text="地址已复制到剪贴板，粘贴到浏览器即可打开：", bg=bg, fg=muted,
             font=("Microsoft YaHei UI", 9)).pack()
    tk.Label(root, text=url, bg=bg, fg=fg, font=("Consolas", 10)).pack(pady=6)
    frm = tk.Frame(root, bg=bg)
    frm.pack(pady=6)
    tk.Button(frm, text="在浏览器打开", command=lambda: _open_browser(url), bg=amber, fg="#15120a",
              relief="flat", padx=14, pady=5, font=("Microsoft YaHei UI", 9, "bold")).pack(side="left", padx=4)
    tk.Button(frm, text="关闭", command=root.destroy, bg="#232a26", fg=fg,
              relief="flat", padx=14, pady=5, font=("Microsoft YaHei UI", 9)).pack(side="left", padx=4)
    root.mainloop()


def main():
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--no-open", action="store_true")
    ap.add_argument("--no-window", action="store_true")
    args, _ = ap.parse_known_args()

    # 单实例：已有实例在跑就直接提示并复制地址，不再重复起服务
    if not args.port and not args.no_open:
        existing = _find_running()
        if existing:
            _show_existing(existing)
            return

    port = args.port or _free_port()
    import server
    srv = server.make_server(port)
    url = f"http://127.0.0.1:{port}/"
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    if args.no_open or args.no_window:
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
        return

    if not _show_window(url, srv.shutdown):
        try:
            _copy_clipboard(url)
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
