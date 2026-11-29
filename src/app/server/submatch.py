#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
字幕匹配助手 —— 飞牛 fnOS 应用服务入口
纯标准库实现：HTTP 服务 + Web UI + 扫描引擎调度
"""
import argparse
import json
import mimetypes
import os
import posixpath
import signal
import sys
import threading
import time
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import engine  # noqa: E402

ARGS = None
MATCHER = None
WWW_ROOT = ""
PREFIX = os.environ.get("SUBMATCH_PREFIX", "").rstrip("/")


def json_bytes(obj):
    return json.dumps(obj, ensure_ascii=False).encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    server_version = "SubMatch/" + engine.VERSION
    protocol_version = "HTTP/1.1"

    # ---------------- 输出工具 ----------------
    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra:
            for k, v in extra.items():
                self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, obj, code=200):
        self._send(code, json_bytes(obj))

    def _err(self, msg, code=400):
        self._json({"ok": False, "error": msg}, code)

    def log_message(self, fmt, *args):  # 静音默认访问日志
        return

    # ---------------- 路由 ----------------
    def do_GET(self):
        try:
            self._route("GET")
        except Exception as e:  # noqa: BLE001
            MATCHER.log("HTTP 处理异常：%s" % e, "error")
            self._err("internal error: %s" % e, 500)

    def do_POST(self):
        try:
            self._route("POST")
        except Exception as e:  # noqa: BLE001
            MATCHER.log("HTTP 处理异常：%s" % e, "error")
            self._err("internal error: %s" % e, 500)

    def _route(self, method):
        raw = self.path
        parsed = urllib.parse.urlparse(raw)
        path = urllib.parse.unquote(parsed.path)
        qs = urllib.parse.parse_qs(parsed.query)
        if PREFIX and path.startswith(PREFIX):
            path = path[len(PREFIX):] or "/"

        if method == "GET":
            if path == "/api/status":
                return self._json(self._status())
            if path == "/api/config":
                return self._json({"ok": True, "config": MATCHER.cfg})
            if path == "/api/logs":
                since = float(qs.get("since", ["0"])[0] or 0)
                return self._json({"ok": True, "logs": MATCHER.get_logs(since),
                                   "now": time.time()})
            if path == "/api/browse":
                target = qs.get("path", ["/"])[0]
                return self._json(engine.list_dirs(target))
            if path == "/api/volumes":
                vols = []
                roots = []
                for i in range(1, 33):
                    roots.append("/vol%d" % i)
                    roots.append("/volume%d" % i)
                if os.path.isdir("/mnt"):
                    try:
                        roots.extend(sorted(os.listdir("/mnt")))
                    except OSError:
                        pass
                for name in roots:
                    p = name if name.startswith("/") else os.path.join("/mnt", name)
                    if not os.path.isdir(p) or p in vols:
                        continue
                    vols.append(p)
                    try:
                        for entry in sorted(os.scandir(p), key=lambda x: x.name.lower()):
                            if entry.is_dir(follow_symlinks=False) and not entry.name.startswith("."):
                                if entry.path not in vols:
                                    vols.append(entry.path)
                    except OSError:
                        pass
                if not vols:
                    vols = ["/"]
                return self._json({"ok": True, "items": vols})
            return self._serve_static(path)

        # ---- POST ----
        length = int(self.headers.get("Content-Length") or 0)
        payload = {}
        if length:
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8", "replace") or "{}")
            except Exception:
                payload = {}
        if path == "/api/config":
            cfg = MATCHER.save_cfg(payload if isinstance(payload, dict) else {})
            MATCHER.log("配置已更新：目录 %s，间隔 %s 小时" % (
                cfg.get("dirs"), cfg.get("interval_hours")))
            return self._json({"ok": True, "config": cfg})
        if path == "/api/scan":
            MATCHER.trigger("Web 手动触发")
            return self._json({"ok": True})
        if path == "/api/stop":
            stopped = MATCHER.stop_current()
            return self._json({"ok": True, "stopped": stopped})
        return self._err("未知接口", 404)

    # ---------------- 静态文件 ----------------
    def _serve_static(self, path):
        if path in ("/", ""):
            path = "/index.html"
        norm = posixpath.normpath(path)
        if norm.startswith("..") or norm.startswith("/../"):
            return self._err("非法路径", 403)
        full = os.path.join(WWW_ROOT, norm.lstrip("/"))
        if not os.path.isfile(full):
            return self._err("Not Found", 404)
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        with open(full, "rb") as f:
            body = f.read()
        self._send(200, body, ctype)

    # ---------------- 状态 ----------------
    def _status(self):
        with MATCHER.lock:
            st = json.loads(json.dumps(MATCHER.state))
            cfg = dict(MATCHER.cfg)
        st["version"] = engine.VERSION
        st["interval_hours"] = cfg.get("interval_hours")
        st["dirs"] = cfg.get("dirs")
        st["enable_xunlei"] = cfg.get("enable_xunlei")
        st["enable_subtitlecat"] = cfg.get("enable_subtitlecat")
        st["force_overwrite"] = cfg.get("force_overwrite")
        st["min_size_mb"] = cfg.get("min_size_mb")
        st["now"] = time.time()
        return {"ok": True, "status": st}


def _prepare(var_dir):
    os.makedirs(var_dir, exist_ok=True)
    cfg_path = os.path.join(var_dir, "config.json")
    log_path = os.path.join(var_dir, "app.log")
    return cfg_path, log_path


def main():
    global ARGS, MATCHER, WWW_ROOT
    ap = argparse.ArgumentParser()
    ap.add_argument("--var", default=os.environ.get("TRIM_PKGVAR", "/tmp/submatch"))
    ap.add_argument("--www", default=os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "www"))
    ap.add_argument("--port", type=int, default=0)
    ARGS = ap.parse_args()

    WWW_ROOT = os.path.abspath(ARGS.www)
    cfg_path, log_path = _prepare(ARGS.var)
    MATCHER = engine.Matcher(cfg_path, log_path)

    port = ARGS.port or int(MATCHER.cfg.get("port") or
                            os.environ.get("TRIM_SERVICE_PORT") or 18086)
    MATCHER.log("字幕匹配助手 v%s 启动，端口 %d，数据目录 %s" % (
        engine.VERSION, port, ARGS.var))
    if not MATCHER.cfg.get("dirs"):
        MATCHER.log("尚未配置影音目录，请在网页里添加后再扫描", "warn")

    httpd = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    httpd.daemon_threads = True

    def shutdown(signum, frame):
        MATCHER.log("收到退出信号，正在关闭")
        MATCHER.cancel_flag.set()
        threading.Thread(target=httpd.shutdown, daemon=True).start()

    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(sig, shutdown)
        except Exception:
            pass

    MATCHER.start()
    if MATCHER.cfg.get("dirs"):
        MATCHER.trigger("服务启动")
    try:
        httpd.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            httpd.server_close()
        except Exception:
            pass


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
