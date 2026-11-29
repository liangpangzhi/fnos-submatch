# -*- coding: utf-8 -*-
"""生成 fpk 骨架文件（cmd/config/wizard/ui + 图标）并打包为 .fpk

用法：python packaging/build_fpk.py
输出：dist/submatch-<version>-fnos.fpk
"""
import hashlib
import io
import json
import os
import struct
import tarfile
import zlib

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.dirname(_HERE)
ROOT = os.path.join(_REPO, "src")            # 工作目录：源码 + 由本脚本生成的 cmd/config/wizard/manifest/图标
_DIST = os.path.join(_REPO, "dist")
os.makedirs(_DIST, exist_ok=True)
APPNAME = "submatch"
VERSION = "1.0.0"
PORT = 18086
OUT_FPK = os.path.join(_DIST, "submatch-%s-fnos.fpk" % VERSION)

# --------------------------------------------------------------------------- #
# PNG 图标
# --------------------------------------------------------------------------- #
def _png(size):
    bg_a = (47, 107, 255)
    bg_b = (125, 59, 255)
    px = bytearray()
    rows = []
    r = int(size * 0.2)          # 圆角半径
    for y in range(size):
        row = bytearray()
        row.append(0)            # filter type
        for x in range(size):
            # 圆角裁切
            inside = True
            for cx, cy in ((r, r), (size - 1 - r, r), (r, size - 1 - r), (size - 1 - r, size - 1 - r)):
                if ((x < r and y < r) or (x > size - 1 - r and y < r) or
                        (x < r and y > size - 1 - r) or (x > size - 1 - r and y > size - 1 - r)):
                    if (x - cx) ** 2 + (y - cy) ** 2 > r * r:
                        inside = False
            if not inside:
                row += bytes((0, 0, 0, 0))
                continue
            t = (x + y) / float(2 * size)
            base = tuple(int(bg_a[i] + (bg_b[i] - bg_a[i]) * t) for i in range(3))
            col = base + (255,)
            # 播放三角
            tx0, tx1 = int(size * 0.36), int(size * 0.70)
            ty0, ty1 = int(size * 0.26), int(size * 0.64)
            if tx0 <= x <= tx1 and ty0 <= y <= ty1:
                # 三角：左边竖线，向右收敛
                frac = (x - tx0) / float(max(1, tx1 - tx0))
                half = (1.0 - frac) * (ty1 - ty0) / 2.0
                mid = (ty0 + ty1) / 2.0
                if abs(y - mid) <= half:
                    col = (255, 255, 255, 255)
            # 字幕双横条
            for (ya, yb, xa, xb) in ((0.74, 0.80, 0.22, 0.78), (0.85, 0.91, 0.30, 0.62)):
                if int(size * ya) <= y <= int(size * yb) and int(size * xa) <= x <= int(size * xb):
                    col = (255, 255, 255, 235)
            row += bytes(col)
        rows.append(bytes(row))
    raw = b"".join(rows)
    comp = zlib.compress(raw, 9)

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", comp) + chunk(b"IEND", b""))


def write(path, data):
    full = os.path.join(ROOT, path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    mode = "wb" if isinstance(data, bytes) else "w"
    if isinstance(data, bytes):
        with open(full, mode) as f:
            f.write(data)
    else:
        with open(full, mode, encoding="utf-8", newline="\n") as f:
            f.write(data)
    return full


# --------------------------------------------------------------------------- #
# 生命周期脚本
# --------------------------------------------------------------------------- #
MAIN_SH = r'''#!/bin/bash
# 字幕匹配助手 服务控制脚本
set -u

APP_DIR="${TRIM_APPDEST:-/var/apps/submatch/target}"
VAR_DIR="${TRIM_PKGVAR:-/var/apps/submatch/var}"
PORT="${TRIM_SERVICE_PORT:-__PORT__}"
PIDFILE="$VAR_DIR/app.pid"
LOGFILE="$VAR_DIR/service.log"

mkdir -p "$VAR_DIR" 2>/dev/null

find_python() {
    for p in /var/apps/python312/target/bin/python3 "$APP_DIR/runtime/bin/python3" \
             /usr/bin/python3 /usr/local/bin/python3; do
        if [ -x "$p" ]; then
            echo "$p"
            return 0
        fi
    done
    command -v python3 2>/dev/null && return 0
    return 1
}

is_running() {
    [ -f "$PIDFILE" ] || return 1
    pid=$(cat "$PIDFILE" 2>/dev/null)
    [ -n "${pid:-}" ] || return 1
    kill -0 "$pid" 2>/dev/null || return 1
    if [ -r "/proc/$pid/cmdline" ]; then
        tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null | grep -q "submatch.py" || return 1
    fi
    return 0
}

case "$1" in
    start)
        if is_running; then
            exit 0
        fi
        PY=$(find_python) || { echo "未找到 python3，请在应用中心安装 python312 运行时" >&2; exit 1; }
        echo "[$(date '+%F %T')] starting with $PY on port $PORT" >> "$LOGFILE"
        cd "$APP_DIR/server" || exit 1
        nohup "$PY" "$APP_DIR/server/submatch.py" --var "$VAR_DIR" --www "$APP_DIR/www" --port "$PORT" >> "$LOGFILE" 2>&1 &
        echo $! > "$PIDFILE"
        sleep 2
        if is_running; then
            exit 0
        fi
        echo "服务启动失败，请查看 $LOGFILE" >&2
        exit 1
        ;;
    stop)
        if is_running; then
            pid=$(cat "$PIDFILE" 2>/dev/null)
            kill "$pid" 2>/dev/null
            i=0
            while [ $i -lt 20 ]; do
                is_running || break
                sleep 0.5
                i=$((i + 1))
            done
            if is_running; then
                kill -9 "$pid" 2>/dev/null
            fi
        fi
        rm -f "$PIDFILE"
        exit 0
        ;;
    status)
        if is_running; then
            exit 0
        fi
        exit 3
        ;;
    *)
        echo "usage: $0 {start|stop|status}" >&2
        exit 1
        ;;
esac
'''.replace("__PORT__", str(PORT))

INSTALL_INIT = r'''#!/bin/bash
# 安装前：确认运行环境
set -u
if ! command -v python3 >/dev/null 2>&1 && [ ! -x /var/apps/python312/target/bin/python3 ]; then
    echo "未检测到 python3 运行时，应用将无法启动，请先安装 python312 运行时应用。" >&2
fi
exit 0
'''

INSTALL_CALLBACK = r'''#!/bin/bash
# 安装后：初始化数据目录与配置
set -u
APP_DIR="${TRIM_APPDEST:-/var/apps/submatch/target}"
VAR_DIR="${TRIM_PKGVAR:-/var/apps/submatch/var}"
HOME_DIR="${TRIM_PKGHOME:-}"
PY=$(command -v python3 2>/dev/null || true)
[ -z "$PY" ] && [ -x /var/apps/python312/target/bin/python3 ] && PY=/var/apps/python312/target/bin/python3

mkdir -p "$VAR_DIR" 2>/dev/null
[ -n "$HOME_DIR" ] && mkdir -p "$HOME_DIR" 2>/dev/null
chown -R "${TRIM_UID:-0}:${TRIM_GID:-0}" "$VAR_DIR" 2>/dev/null

if [ -n "$PY" ] && [ -f "$APP_DIR/server/setup_cfg.py" ]; then
    "$PY" "$APP_DIR/server/setup_cfg.py" --var "$VAR_DIR" || true
fi

if [ -n "${TRIM_TEMP_LOGFILE:-}" ]; then
    echo "影音目录：${wizard_media_dirs:-（未设置，安装后在网页添加）}" >> "$TRIM_TEMP_LOGFILE"
fi
exit 0
'''

UPGRADE_INIT = r'''#!/bin/bash
# 升级前：停止旧服务
set -u
APP_DIR="${TRIM_APPDEST:-/var/apps/submatch/target}"
VAR_DIR="${TRIM_PKGVAR:-/var/apps/submatch/var}"
if [ -f "$VAR_DIR/app.pid" ]; then
    pid=$(cat "$VAR_DIR/app.pid" 2>/dev/null || true)
    if [ -n "${pid:-}" ] && kill -0 "$pid" 2>/dev/null; then
        kill "$pid" 2>/dev/null
        sleep 1
        kill -9 "$pid" 2>/dev/null
    fi
    rm -f "$VAR_DIR/app.pid"
fi
exit 0
'''

UPGRADE_CALLBACK = r'''#!/bin/bash
# 升级后：迁移配置并重启
set -u
APP_DIR="${TRIM_APPDEST:-/var/apps/submatch/target}"
VAR_DIR="${TRIM_PKGVAR:-/var/apps/submatch/var}"
PY=$(command -v python3 2>/dev/null || true)
[ -z "$PY" ] && [ -x /var/apps/python312/target/bin/python3 ] && PY=/var/apps/python312/target/bin/python3
if [ -n "$PY" ] && [ -f "$APP_DIR/server/setup_cfg.py" ]; then
    "$PY" "$APP_DIR/server/setup_cfg.py" --var "$VAR_DIR" || true
fi
exit 0
'''

UNINSTALL_INIT = r'''#!/bin/bash
# 卸载前：停止服务
set -u
VAR_DIR="${TRIM_PKGVAR:-/var/apps/submatch/var}"
if [ -f "$VAR_DIR/app.pid" ]; then
    pid=$(cat "$VAR_DIR/app.pid" 2>/dev/null || true)
    if [ -n "${pid:-}" ] && kill -0 "$pid" 2>/dev/null; then
        kill "$pid" 2>/dev/null
        sleep 1
        kill -9 "$pid" 2>/dev/null
    fi
    rm -f "$VAR_DIR/app.pid"
fi
exit 0
'''

UNINSTALL_CALLBACK = r'''#!/bin/bash
set -u
exit 0
'''

CONFIG_INIT = r'''#!/bin/bash
set -u
exit 0
'''

CONFIG_CALLBACK = r'''#!/bin/bash
# 配置变更后：同步向导参数并重启服务
set -u
APP_DIR="${TRIM_APPDEST:-/var/apps/submatch/target}"
VAR_DIR="${TRIM_PKGVAR:-/var/apps/submatch/var}"
PY=$(command -v python3 2>/dev/null || true)
[ -z "$PY" ] && [ -x /var/apps/python312/target/bin/python3 ] && PY=/var/apps/python312/target/bin/python3
if [ -n "$PY" ] && [ -f "$APP_DIR/server/setup_cfg.py" ]; then
    "$PY" "$APP_DIR/server/setup_cfg.py" --var "$VAR_DIR" || true
fi
"$APP_DIR/cmd/main" stop || true
"$APP_DIR/cmd/main" start || true
exit 0
'''

SETUP_CFG = r'''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把安装/配置向导中的参数写入 config.json（幂等）"""
import argparse
import json
import os

DEFAULTS = {
    "dirs": [],
    "interval_hours": 6,
    "enable_xunlei": True,
    "enable_subtitlecat": True,
    "force_overwrite": False,
    "min_size_mb": 20,
    "request_delay": 1.0,
    "port": int(os.environ.get("TRIM_SERVICE_PORT") or 18086),
    "subcat_max_items": 8,
}


def split_dirs(raw):
    for sep in ("；", ",", "，", "\n"):
        raw = raw.replace(sep, ";")
    return [p.strip().rstrip("/") for p in raw.split(";") if p.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--var", default=os.environ.get("TRIM_PKGVAR", "/tmp/submatch"))
    a = ap.parse_args()
    os.makedirs(a.var, exist_ok=True)
    cfg_path = os.path.join(a.var, "config.json")

    cfg = dict(DEFAULTS)
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                old = json.load(f)
            if isinstance(old, dict):
                cfg.update(old)
        except Exception:
            pass

    raw = os.environ.get("wizard_media_dirs")
    if raw and raw.strip():
        dirs = split_dirs(raw)
        if dirs:
            cfg["dirs"] = dirs

    raw = os.environ.get("wizard_interval")
    if raw and raw.strip():
        try:
            cfg["interval_hours"] = max(0.0, float(raw))
        except ValueError:
            pass

    raw = os.environ.get("wizard_subtitlecat")
    if raw is not None and str(raw).strip() != "":
        cfg["enable_subtitlecat"] = str(raw).strip().lower() in ("1", "true", "on", "yes")

    port = os.environ.get("TRIM_SERVICE_PORT")
    if port:
        try:
            cfg["port"] = int(port)
        except ValueError:
            pass

    tmp = cfg_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, cfg_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

MANIFEST_TMPL = """appname = {appname}
version = {version}
display_name = 字幕匹配助手
desc = 自动扫描影音目录，用迅雷 GCID 精确匹配与片名字幕搜索兜底，找到中文字幕后下载到视频所在目录，并重命名为视频同名文件，播放器可直接加载。支持定时自动扫描与 Web 界面管理。
maintainer = liangpangzhi
maintainer_url = https://github.com/liangpangzhi
source = thirdparty
platform = all
os_min_version = 0.9.0
service_port = {port}
checkport = true
ctl_stop = true
desktop_uidir = ui
desktop_applaunchname = {appname}.main
changelog = 1.0.0 首次发布：目录递归扫描、迅雷 GCID 精确匹配、片名搜索兜底、中文字幕按视频同名落盘、定时扫描与 Web 管理界面
checksum = {checksum}
"""

UI_CONFIG = {
    ".url": {
        APPNAME + ".main": {
            "title": "字幕匹配助手",
            "icon": "images/icon_{0}.png",
            "type": "url",
            "protocol": "http",
            "port": str(PORT),
            "url": "/",
            "allUsers": True,
            "noDisplay": False,
        }
    }
}

PRIVILEGE = {
    "defaults": {"run-as": "root"},
}

RESOURCE = {}

WIZARD_INSTALL = [
    {
        "stepTitle": "影音目录",
        "items": [
            {"type": "tips",
             "helpText": "填写 NAS 上存放影视文件的绝对路径，多个目录用英文分号 ; 分隔，例如 /vol1/1000/Media/电影。留空可以安装后在网页界面里添加。"},
            {"type": "text", "field": "wizard_media_dirs", "label": "影音目录",
             "initValue": "", "rules": []},
            {"type": "text", "field": "wizard_interval", "label": "自动扫描间隔（小时，0 = 仅手动）",
             "initValue": "6",
             "rules": [{"pattern": "^[0-9]+(\\.[0-9]+)?$", "message": "请填写数字"}]},
            {"type": "radio", "field": "wizard_subtitlecat", "label": "启用 subtitlecat 兜底搜索",
             "initValue": "1",
             "options": [{"label": "启用", "value": "1"}, {"label": "关闭", "value": "0"}]},
        ],
    }
]

WIZARD_CONFIG = [
    {
        "stepTitle": "扫描设置",
        "items": [
            {"type": "text", "field": "wizard_media_dirs", "label": "影音目录（分号分隔）",
             "initValue": "", "rules": []},
            {"type": "text", "field": "wizard_interval", "label": "自动扫描间隔（小时，0 = 仅手动）",
             "initValue": "6",
             "rules": [{"pattern": "^[0-9]+(\\.[0-9]+)?$", "message": "请填写数字"}]},
            {"type": "radio", "field": "wizard_subtitlecat", "label": "启用 subtitlecat 兜底搜索",
             "initValue": "1",
             "options": [{"label": "启用", "value": "1"}, {"label": "关闭", "value": "0"}]},
        ],
    }
]

WIZARD_UNINSTALL = [
    {
        "stepTitle": "卸载确认",
        "items": [
            {"type": "tips", "helpText": "卸载后将删除应用本体，日志与配置保存在应用数据目录中，可手动清理。"}
        ],
    }
]

WIZARD_UPGRADE = [
    {
        "stepTitle": "升级说明",
        "items": [
            {"type": "tips", "helpText": "升级会保留影音目录配置与运行日志，服务将在升级完成后自动重启。"}
        ],
    }
]


# --------------------------------------------------------------------------- #
# 打包
# --------------------------------------------------------------------------- #
def build_app_tgz(dest):
    src = os.path.join(ROOT, "app")
    with tarfile.open(dest, "w:gz", format=tarfile.GNU_FORMAT) as tf:
        for base in ("ui", "server", "www"):
            bpath = os.path.join(src, base)
            if not os.path.isdir(bpath):
                continue
            for cur, dirs, files in os.walk(bpath):
                dirs[:] = sorted(d for d in dirs if d not in ("__pycache__", ".git"))
                rel_dir = os.path.relpath(cur, src).replace("\\", "/")
                ti = tarfile.TarInfo(rel_dir)
                ti.type = tarfile.DIRTYPE
                ti.mode = 0o755
                ti.uid = ti.gid = 0
                ti.uname = ti.gname = "root"
                ti.mtime = 1764000000
                tf.addfile(ti)
                for fn in sorted(files):
                    if fn.endswith(".pyc"):
                        continue
                    fp = os.path.join(cur, fn)
                    rel = rel_dir + "/" + fn
                    data = open(fp, "rb").read()
                    ti = tarfile.TarInfo(rel)
                    ti.size = len(data)
                    ti.mode = 0o755 if fn.endswith(".py") else 0o644
                    ti.uid = ti.gid = 0
                    ti.uname = ti.gname = "root"
                    ti.mtime = 1764000000
                    tf.addfile(ti, io.BytesIO(data))
    return dest


def md5_of(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def add_file(tf, arcname, data, mode=0o644):
    if isinstance(data, str):
        data = data.encode("utf-8")
    ti = tarfile.TarInfo(arcname)
    ti.size = len(data)
    ti.mode = mode
    ti.uid = ti.gid = 0
    ti.uname = ti.gname = "root"
    ti.mtime = 1764000000
    tf.addfile(ti, io.BytesIO(data))


def main():
    # 1) 生命周期脚本
    write("cmd/main", MAIN_SH)
    write("cmd/install_init", INSTALL_INIT)
    write("cmd/install_callback", INSTALL_CALLBACK)
    write("cmd/upgrade_init", UPGRADE_INIT)
    write("cmd/upgrade_callback", UPGRADE_CALLBACK)
    write("cmd/uninstall_init", UNINSTALL_INIT)
    write("cmd/uninstall_callback", UNINSTALL_CALLBACK)
    write("cmd/config_init", CONFIG_INIT)
    write("cmd/config_callback", CONFIG_CALLBACK)
    # 2) 应用内配置工具
    write("app/server/setup_cfg.py", SETUP_CFG)
    # 3) config / wizard / ui
    write("config/privilege", json.dumps(PRIVILEGE, ensure_ascii=False, indent=2))
    write("config/resource", json.dumps(RESOURCE, ensure_ascii=False, indent=2))
    write("wizard/install", json.dumps(WIZARD_INSTALL, ensure_ascii=False, indent=2))
    write("wizard/config", json.dumps(WIZARD_CONFIG, ensure_ascii=False, indent=2))
    write("wizard/uninstall", json.dumps(WIZARD_UNINSTALL, ensure_ascii=False, indent=2))
    write("wizard/upgrade", json.dumps(WIZARD_UPGRADE, ensure_ascii=False, indent=2))
    write("app/ui/config", json.dumps(UI_CONFIG, ensure_ascii=False, indent=2))
    # 4) 图标
    p64, p256 = _png(64), _png(256)
    write("ICON.PNG", p64)
    write("ICON_256.PNG", p256)
    write("app/ui/images/icon_1.png", p64)
    write("app/ui/images/icon_2.png", p256)
    write("app/ui/images/icon_64.png", p64)
    write("app/ui/images/icon_256.png", p256)
    write("app/ui/images/icon_0.png", p64)

    # 5) app.tgz
    build_dir = os.path.join(ROOT, "build")
    os.makedirs(build_dir, exist_ok=True)
    app_tgz = os.path.join(build_dir, "app.tgz")
    build_app_tgz(app_tgz)
    checksum = md5_of(app_tgz)

    # 6) manifest
    manifest = MANIFEST_TMPL.format(appname=APPNAME, version=VERSION,
                                    port=PORT, checksum=checksum)
    write("manifest", manifest)

    # 7) 外层 fpk（已存在则追加序号，不覆盖旧产物）
    out_fpk = OUT_FPK
    n = 2
    while os.path.exists(out_fpk):
        out_fpk = OUT_FPK.replace(".fpk", "_%d.fpk" % n)
        n += 1
    with tarfile.open(out_fpk, "w:gz", format=tarfile.GNU_FORMAT) as tf:
        add_file(tf, "manifest", manifest)
        add_file(tf, "ICON.PNG", p64)
        add_file(tf, "ICON_256.PNG", p256)
        for name in ("main", "install_init", "install_callback", "upgrade_init",
                     "upgrade_callback", "uninstall_init", "uninstall_callback",
                     "config_init", "config_callback"):
            with open(os.path.join(ROOT, "cmd", name), "rb") as f:
                add_file(tf, "cmd/" + name, f.read(), mode=0o755)
        for name in ("privilege", "resource"):
            with open(os.path.join(ROOT, "config", name), "rb") as f:
                add_file(tf, "config/" + name, f.read())
        for name in ("install", "config", "uninstall", "upgrade"):
            with open(os.path.join(ROOT, "wizard", name), "rb") as f:
                add_file(tf, "wizard/" + name, f.read())
        with open(app_tgz, "rb") as f:
            add_file(tf, "app.tgz", f.read())

    print("checksum(app.tgz md5) =", checksum)
    print("fpk =", out_fpk, os.path.getsize(out_fpk), "bytes")


if __name__ == "__main__":
    main()
