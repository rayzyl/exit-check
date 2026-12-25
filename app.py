#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
EXIT CHECK 入口（pyinstaller 打包用）

- 选一个可用端口（默认从 8787 开始找）
- 启动本地服务并自动打开浏览器
"""
import argparse
import os
import socket
import sys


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


def main():
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--no-open", action="store_true")
    args, _ = ap.parse_known_args()

    port = args.port or _free_port()
    sys.argv = [sys.argv[0], "--port", str(port)]
    if not args.no_open:
        sys.argv.append("--open")

    import server
    server.main()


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
