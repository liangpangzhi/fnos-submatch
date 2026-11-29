#!/usr/bin/env python3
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
