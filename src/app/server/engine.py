# -*- coding: utf-8 -*-
"""
字幕匹配引擎（移植自 字幕搜索工具 2.1.exe 内嵌脚本）
仅依赖 Python3 标准库，运行于飞牛 fnOS。
"""
import hashlib
import html as html_mod
import json
import os
import re
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

VERSION = "1.0.0"

XUNLEI_HOST = "api-shoulei-ssl.xunlei.com"
SUBCAT_HOST = "www.subtitlecat.com"

VIDEO_EXTS = {
    ".mkv", ".mp4", ".avi", ".mov", ".wmv", ".flv", ".ts", ".m4v", ".rmvb",
    ".rm", ".mpeg", ".mpg", ".webm", ".iso", ".vob", ".m2ts", ".mts", ".3gp",
}
SUB_EXTS = [".srt", ".ass", ".ssa", ".sub", ".sup", ".vtt", ".idx", ".smi", ".sami", ".lrc"]
SKIP_DIRS = {"@eadir", "#recycle", "#snapshot", ".@#local", "@appstore", "@appdata",
             "@apphome", "@appshare", "@apptemp", "@appconf", "@appcenter", "$recycle.bin",
             "system volume information", "lost+found"}

SUB_LANG_LABEL = {
    "zh-cn": "简中", "zh-tw": "繁中", "zh": "中文", "zho": "中文", "chi": "中文",
    "chs": "简中", "cht": "繁中", "gb": "简中", "big5": "繁中",
    "en": "英语", "eng": "英语", "ja": "日语", "jpn": "日语", "ko": "韩语", "kor": "韩语",
    "fr": "法语", "fre": "法语", "de": "德语", "ger": "德语", "es": "西语", "spa": "西语",
    "it": "意语", "ita": "意语", "pt": "葡语", "por": "葡语", "ru": "俄语", "rus": "俄语",
    "th": "泰语", "tha": "泰语", "vi": "越语", "vie": "越语",
}

_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"


# --------------------------------------------------------------------------- #
# 基础 HTTP
# --------------------------------------------------------------------------- #
def _doh_resolve(host):
    """本地解析异常时用阿里/腾讯 DoH 兜底拿 A 记录。"""
    for url in ("https://dns.alidns.com/resolve?name=%s&type=A" % host,
                "https://doh.pub/dns-query?name=%s&type=A" % host):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": _UA})
            with urllib.request.urlopen(req, timeout=8,
                                        context=ssl._create_unverified_context()) as r:
                data = json.loads(r.read().decode("utf-8", "replace"))
            for ans in (data.get("Answer") or []):
                ip = ans.get("data", "")
                if ans.get("type") == 1 and ip and ip != "0.0.0.0":
                    return ip
        except Exception:
            continue
    return None


def _open(req, timeout, context=None):
    if context is not None:
        return urllib.request.urlopen(req, timeout=timeout, context=context)
    return urllib.request.urlopen(req, timeout=timeout)


def http_get(url, timeout=15, retries=2):
    last = None
    for i in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": _UA,
                                                       "Accept": "*/*",
                                                       "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"})
            with _open(req, timeout) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            last = e
            if i < retries:
                time.sleep(1.2)
    raise last


def http_get_text(url, timeout=15, retries=1):
    return http_get(url, timeout, retries).decode("utf-8", "replace")


# --------------------------------------------------------------------------- #
# GCID（迅雷内容哈希）
# --------------------------------------------------------------------------- #
def calc_gcid(path, progress_cb=None, cancel_flag=None):
    size = os.path.getsize(path)
    if size <= 0:
        raise ValueError("文件大小为 0")
    if size <= 134217728:
        block = 131072
    elif size <= 536870912:
        block = 262144
    elif size <= 1073741824:
        block = 524288
    else:
        block = 1048576

    outer = hashlib.sha1()
    read = 0
    with open(path, "rb") as f:
        while True:
            if cancel_flag is not None and cancel_flag.is_set():
                raise RuntimeError("cancelled")
            chunk = f.read(block)
            if not chunk:
                break
            read += len(chunk)
            outer.update(hashlib.sha1(chunk).digest())
            if progress_cb:
                progress_cb(min(100, int(read * 100 / size)))
    return outer.hexdigest().upper()


# --------------------------------------------------------------------------- #
# 语言判定
# --------------------------------------------------------------------------- #
_ZH_TOKENS = ("zh", "chi", "zho", "chs", "cht", "gb", "big5", "sc", "tc",
              "简", "繁", "中", "chinese")
_EN_TOKENS = ("eng", "english", "英语", "英文")


def _flatten_langs(langs):
    if langs is None:
        return ""
    if isinstance(langs, str):
        return langs
    if isinstance(langs, (list, tuple)):
        return " ".join([str(x) for x in langs])
    return str(langs)


def is_chinese(langs):
    t = _flatten_langs(langs).lower()
    if not t:
        return False
    if "中英" in t or "双语" in t or "bilingual" in t:
        return True
    if any(k in t for k in _ZH_TOKENS):
        # 纯英语标识不算
        if not any(k in t for k in _ZH_TOKENS if k not in ("sc", "tc")):
            return False
        return True
    return False


def zh_priority(langs):
    """数字越小越优先：简中(1) < 繁中(2) < 中文(3)。非中文返回 None。"""
    t = _flatten_langs(langs).lower()
    if not is_chinese(t):
        return None
    if any(k in t for k in ("zh-cn", "chs", "简", "gb", "sc")):
        return 1
    if any(k in t for k in ("zh-tw", "cht", "繁", "big5", "tc")):
        return 2
    return 3


# 片名/字幕名文本里的中文线索（迅雷部分条目 languages 缺失或为英文时需要兜底）
_ZH_TEXT_LOCKS = ("简体", "简中", "繁体", "繁中", "中文", "中字", "中英", "英中",
                  "双语", "简繁", "国语", "chs", "cht", "zh-cn", "zh-tw", "big5")
_EN_TEXT_LOCKS = ("english", "eng", "sdh", "英语", "英文")
_CJK_RE = re.compile("[\u4e00-\u9fff]")


def _zh_priority_from_text(text):
    """从字幕名称文本推断中文优先级；判定不出返回 None。"""
    t = (text or "").lower()
    if not t:
        return None
    if any(k in t for k in ("简体", "简中", "chs", "zh-cn", "中字", "国语")):
        return 1
    if any(k in t for k in ("繁体", "繁中", "cht", "zh-tw", "big5")):
        return 2
    if any(k in t for k in _ZH_TEXT_LOCKS):
        return 3
    if any(k in t for k in _EN_TEXT_LOCKS):
        return None
    # 名称含汉字且没有英文语言标记，按中文处理
    if _CJK_RE.search(t):
        return 3
    return None


def _name_tokens(text):
    s = (text or "").lower()
    parts = re.split(r"[^0-9a-z\u4e00-\u9fff]+", s)
    return [p for p in parts if len(p) >= 2]


def name_similarity(video_name, sub_name):
    """字幕名与视频名的词元重合度（0~1），用于同名不同片时择优。"""
    a = set(_name_tokens(clean_search_name(video_name)))
    b = set(_name_tokens(sub_name))
    if not a or not b:
        return 0.0
    inter = a & b
    return float(len(inter)) / float(len(a))


def lang_label(langs):
    t = _flatten_langs(langs)
    labels = []
    for code in re.split(r"[^A-Za-z\-]+", t):
        c = code.strip().lower()
        if not c:
            continue
        lab = SUB_LANG_LABEL.get(c)
        if lab and lab not in labels:
            labels.append(lab)
    if labels:
        return "/".join(labels)
    return t.strip() or "未知"


# --------------------------------------------------------------------------- #
# 数据源一：迅雷字幕 API
# --------------------------------------------------------------------------- #
def xunlei_search(gcid, filename, timeout=15):
    query = "/oracle/subtitle?gcid=%s&cid=&name=%s" % (
        gcid, urllib.parse.quote(filename))
    urls = ["http://%s%s" % (XUNLEI_HOST, query)]
    ip = _doh_resolve(XUNLEI_HOST)
    if ip:
        urls.insert(0, "http://%s%s" % (ip, query))
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": _UA, "Host": XUNLEI_HOST})
            with _open(req, timeout) as r:
                data = json.loads(r.read().decode("utf-8", "replace"))
            if int(data.get("code", -1)) == 0:
                return [x for x in (data.get("data") or []) if x.get("url")]
        except Exception:
            continue
    return []


# --------------------------------------------------------------------------- #
# 数据源二：subtitlecat
# --------------------------------------------------------------------------- #
_SEARCH_RE = re.compile(
    r'<a\s+href="(subs/(\d+)/([^"]+)\.html)"[^>]*>([^<]+)</a>\s*(\([^)]+\))?',
    re.IGNORECASE)
_DETAIL_RE = re.compile(r'href="(/subs/\d+/[^"]+\.(srt|ass|ssa|sub|vtt))"', re.IGNORECASE)
_TAG_RE = re.compile(r"<[^>]+>")


def subcat_search(name, timeout=10, max_items=12):
    if not name:
        return []
    url = "https://%s/index.php?search=%s" % (SUBCAT_HOST, urllib.parse.quote(name))
    try:
        page = http_get_text(url, timeout)
    except Exception:
        return []
    out, seen = [], set()
    for m in _SEARCH_RE.finditer(page):
        path = m.group(1)
        if path in seen:
            continue
        seen.add(path)
        title = html_mod.unescape(_TAG_RE.sub("", m.group(4) or "")).strip()
        suffix = (m.group(5) or "").strip()
        if suffix:
            title = "%s %s" % (title, suffix)
        out.append({"path": path, "name": title})
        if len(out) >= max_items:
            break
    return out


def subcat_detail(path, timeout=12):
    """返回 (下载直链, 扩展名, 语言标签)；无中文字幕时返回 None。"""
    url = "https://%s/%s" % (SUBCAT_HOST, path.lstrip("/"))
    try:
        page = http_get_text(url, timeout)
    except Exception:
        return None
    best = None
    for m in _DETAIL_RE.finditer(page):
        dl_path, ext = m.group(1), m.group(2).lower()
        flag = os.path.splitext(os.path.basename(dl_path))[0]
        mm = re.search(r"-([A-Za-z]{2,}(?:-[A-Za-z]{2})?)$", flag)
        code = mm.group(1) if mm else ""
        pri = zh_priority(code)
        if pri is None:
            continue
        if best is None or pri < best[0]:
            best = (pri, "https://%s%s" % (SUBCAT_HOST, dl_path), ext, lang_label(code))
    if not best:
        return None
    return best[1], best[2], best[3]


# --------------------------------------------------------------------------- #
# 字幕候选挑选
# --------------------------------------------------------------------------- #
def rank_xunlei_items(items, video_name=""):
    ranked = []
    for it in items:
        langs = it.get("languages")
        name = it.get("name") or ""
        simple = it.get("simple_name") or ""
        raw_langs = _flatten_langs(langs).strip()
        pri = zh_priority(raw_langs) if raw_langs else None
        if not raw_langs:
            # 仅当接口未给出语言元数据时，用字幕名称文本兜底判定
            pri = _zh_priority_from_text("%s %s" % (simple, name))
        if pri is None:
            continue
        try:
            score = float(it.get("fingerprintf_score") or 0)
        except Exception:
            score = 0.0
        try:
            star = float(it.get("star") or 0)
        except Exception:
            star = 0.0
        ext = str(it.get("ext") or "srt").lstrip(".").lower()
        if ext not in ("srt", "ass", "ssa", "sub", "vtt"):
            ext = "srt"
        sim = name_similarity(video_name, "%s %s" % (simple, name)) if video_name else 0.0
        label = lang_label(langs)
        if label in ("未知", ""):
            label = {1: "简体", 2: "繁体"}.get(pri, "中文")
        ranked.append({
            "pri": pri, "score": score, "star": star, "ext": ext,
            "sim": sim, "url": it.get("url"), "name": name,
            "lang": label, "source": "迅雷",
        })
    ranked.sort(key=lambda x: (x["pri"], -round(x["sim"], 3), -x["score"], -x["star"]))
    return ranked


# --------------------------------------------------------------------------- #
# 工具
# --------------------------------------------------------------------------- #
def has_subtitle(video_path):
    base, _ = os.path.splitext(video_path)
    d = os.path.dirname(video_path)
    name = os.path.basename(base).lower()
    try:
        for fn in os.listdir(d):
            stem, ext = os.path.splitext(fn)
            if stem.lower() == name and ext.lower() in SUB_EXTS:
                return fn
    except OSError:
        pass
    return None


def iter_videos(roots, min_size_mb=0):
    seen = set()
    for root in roots:
        root = os.path.abspath(os.path.expanduser(root or ""))
        if not os.path.isdir(root):
            continue
        for cur, dirs, files in os.walk(root, followlinks=False):
            dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS and not d.startswith(".")]
            for fn in files:
                ext = os.path.splitext(fn)[1].lower()
                if ext not in VIDEO_EXTS:
                    continue
                fp = os.path.join(cur, fn)
                if ext == ".iso":
                    continue
                rp = os.path.realpath(fp)
                if rp in seen:
                    continue
                seen.add(rp)
                try:
                    if min_size_mb and os.path.getsize(fp) < min_size_mb * 1024 * 1024:
                        continue
                except OSError:
                    continue
                yield fp


def clean_search_name(name):
    """把发布组/分辨率/编码等噪音去掉，提高 subtitlecat 命中率。"""
    s = os.path.splitext(os.path.basename(name))[0]
    s = re.sub(r"[\._]", " ", s)
    s = re.sub(r"(?i)\b(2160p|1080p|720p|480p|4k|uhd|bluray|blu-ray|web-?dl|webrip|hdtv|"
               r"x264|x265|h\.?264|h\.?265|hevc|aac|dts|ac3|5\.1|7\.1|hdr|dv|remux|"
               r"proper|repack|extended|internal)\b", " ", s)
    s = re.sub(r"(?i)\b(s\d{1,2}e\d{1,2}|season\s*\d+|ep\d{1,3})\b", " ", s)
    s = re.sub(r"\[[^\]]*\]", " ", s)
    s = re.sub(r"\s{2,}", " ", s).strip(" -_")
    return s or os.path.splitext(os.path.basename(name))[0]


def save_subtitle(url, dst_path, timeout=40):
    data = http_get(url, timeout, retries=1)
    head = data[:600].lstrip().lower()
    if head.startswith(b"<!doctype") or head.startswith(b"<html") or b"<html" in head[:200]:
        raise ValueError("返回内容为网页而非字幕文件")
    if len(data) < 32:
        raise ValueError("字幕内容过短（%d 字节）" % len(data))
    tmp = dst_path + ".part"
    try:
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, dst_path)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except Exception:
                pass
    return len(data)


# --------------------------------------------------------------------------- #
# 扫描任务
# --------------------------------------------------------------------------- #
class Matcher(object):
    def __init__(self, cfg_path, log_path=None):
        self.cfg_path = cfg_path
        self.log_path = log_path
        self.lock = threading.Lock()
        self.cancel_flag = threading.Event()
        self.worker = threading.Thread(target=self._loop, name="matcher", daemon=True)
        self.started = False
        self.state = {
            "running": False,
            "phase": "空闲",
            "current": "",
            "progress": 0,
            "total": 0,
            "done": 0,
            "stats": {"scanned": 0, "skipped": 0, "downloaded": 0, "failed": 0},
            "next_run": 0,
            "last_run": 0,
            "last_result": "",
        }
        self.logs = []
        self.max_logs = 600
        self._wake = threading.Event()
        self._scan_requested = False
        self.cfg = self.load_cfg()

    # ---------------- 配置 ----------------
    def default_cfg(self):
        return {
            "dirs": [],
            "interval_hours": 6,
            "enable_xunlei": True,
            "enable_subtitlecat": False,
            "force_overwrite": False,
            "min_size_mb": 20,
            "request_delay": 1.0,
            "port": int(os.environ.get("TRIM_SERVICE_PORT") or 18086),
            "subcat_max_items": 8,
        }

    def load_cfg(self):
        cfg = self.default_cfg()
        try:
            with open(self.cfg_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                cfg.update({k: v for k, v in data.items() if k in cfg})
        except Exception:
            pass
        if not cfg.get("port"):
            cfg["port"] = int(os.environ.get("TRIM_SERVICE_PORT") or 18086)
        return cfg

    def save_cfg(self, patch):
        with self.lock:
            for k in ("dirs", "interval_hours", "enable_xunlei", "enable_subtitlecat",
                      "force_overwrite", "min_size_mb", "request_delay", "port",
                      "subcat_max_items"):
                if k in patch:
                    self.cfg[k] = patch[k]
            cfg = dict(self.cfg)
        os.makedirs(os.path.dirname(self.cfg_path), exist_ok=True)
        tmp = self.cfg_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.cfg_path)
        self._wake.set()
        return cfg

    # ---------------- 日志 ----------------
    def log(self, msg, level="info"):
        line = {"ts": time.time(), "level": level, "msg": msg}
        with self.lock:
            self.logs.append(line)
            if len(self.logs) > self.max_logs:
                self.logs = self.logs[-self.max_logs:]
        if self.log_path:
            try:
                with open(self.log_path, "a", encoding="utf-8") as f:
                    f.write("%s [%s] %s\n" % (
                        time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(line["ts"])),
                        level, msg))
            except Exception:
                pass

    def get_logs(self, since=0):
        with self.lock:
            return [x for x in self.logs if x["ts"] > since]

    # ---------------- 生命周期 ----------------
    def start(self):
        if not self.started:
            self.started = True
            self.worker.start()
            if [d for d in (self.cfg.get("dirs") or []) if str(d).strip()]:
                self.trigger("启动自动扫描")

    def trigger(self, reason="手动扫描"):
        self.log("收到扫描请求（%s）" % reason)
        self._scan_requested = True
        self._wake.set()

    def stop_current(self):
        if self.state["running"]:
            self.cancel_flag.set()
            self.log("已请求停止当前扫描", "warn")
            return True
        return False

    def _loop(self):
        while True:
            interval = float(self.cfg.get("interval_hours") or 0)
            # 未被显式要求扫描时，等待定时到期或配置变更重排
            if not self._scan_requested:
                if interval <= 0:
                    self._wake.wait()
                    self._wake.clear()
                    if not self._scan_requested:
                        continue
                else:
                    self._wake.wait(timeout=interval * 3600)
                    self._wake.clear()
                    if not self._scan_requested:
                        continue  # 配置变更导致的重排，重新计算等待
            self._scan_requested = False
            self.cancel_flag.clear()
            try:
                self.run_once()
            except Exception as e:  # noqa: BLE001
                self.log("扫描异常：%s" % e, "error")
            finally:
                with self.lock:
                    self.state["running"] = False
                    self.state["phase"] = "空闲"
                    self.state["progress"] = 0
                    self.state["last_run"] = time.time()
                    self.state["next_run"] = (time.time() + interval * 3600) if interval > 0 else 0

    # ---------------- 单轮扫描 ----------------
    def run_once(self):
        cfg = dict(self.cfg)
        roots = [d for d in (cfg.get("dirs") or []) if str(d).strip()]
        if not roots:
            self.log("未配置影音目录，跳过", "warn")
            with self.lock:
                self.state["last_result"] = "未配置影音目录"
            return
        self.log("开始扫描：%s" % " , ".join(roots))
        videos = list(iter_videos(roots, cfg.get("min_size_mb") or 0))
        total = len(videos)
        with self.lock:
            self.state.update({"running": True, "phase": "扫描文件", "total": total,
                               "done": 0, "progress": 0,
                               "stats": {"scanned": 0, "skipped": 0, "downloaded": 0, "failed": 0}})
        self.log("共发现 %d 个影音文件" % total)

        for idx, vp in enumerate(videos, 1):
            if self.cancel_flag.is_set():
                self.log("扫描已停止", "warn")
                break
            name = os.path.basename(vp)
            with self.lock:
                self.state["current"] = name
                self.state["done"] = idx - 1
                self.state["progress"] = int((idx - 1) * 100 / max(1, total))
                self.state["phase"] = "匹配字幕"
            try:
                self._handle_one(vp, cfg)
            except Exception as e:  # noqa: BLE001
                with self.lock:
                    self.state["stats"]["failed"] += 1
                self.log("处理失败 %s：%s" % (name, e), "error")
            with self.lock:
                self.state["done"] = idx
                self.state["progress"] = int(idx * 100 / max(1, total))
            delay = float(cfg.get("request_delay") or 0)
            if delay > 0 and idx < total:
                time.sleep(delay)

        with self.lock:
            st = dict(self.state["stats"])
        msg = "本轮完成：扫描 %d，已有字幕 %d，新增 %d，失败 %d" % (
            st["scanned"], st["skipped"], st["downloaded"], st["failed"])
        self.log(msg)
        with self.lock:
            self.state["last_result"] = msg
            self.state["current"] = ""

    def _handle_one(self, vp, cfg):
        with self.lock:
            self.state["stats"]["scanned"] += 1
        existing = has_subtitle(vp)
        if existing and not cfg.get("force_overwrite"):
            with self.lock:
                self.state["stats"]["skipped"] += 1
            return
        base = os.path.splitext(vp)[0]
        target_base = os.path.splitext(os.path.basename(vp))[0]
        out_dir = os.path.dirname(vp)
        filename = os.path.basename(vp)

        candidates = []
        if cfg.get("enable_xunlei", True):
            try:
                gcid = calc_gcid(vp, cancel_flag=self.cancel_flag)
                items = xunlei_search(gcid, filename)
                candidates.extend(rank_xunlei_items(items, filename))
                if candidates:
                    self.log("迅雷命中 %d 条中文字幕：%s" % (
                        len(candidates), os.path.basename(vp)))
            except RuntimeError:
                raise
            except Exception as e:  # noqa: BLE001
                self.log("迅雷查询失败 %s：%s" % (filename, e), "warn")

        if not candidates and cfg.get("enable_subtitlecat", True):
            try:
                hits = subcat_search(clean_search_name(filename),
                                     max_items=int(cfg.get("subcat_max_items") or 8))
                for h in hits[:int(cfg.get("subcat_max_items") or 8)]:
                    if self.cancel_flag.is_set():
                        raise RuntimeError("cancelled")
                    det = subcat_detail(h["path"])
                    if det:
                        url, ext, lang = det
                        candidates.append({"pri": zh_priority(lang) or 3, "score": 0,
                                           "star": 0, "ext": ext, "url": url,
                                           "name": h["name"], "lang": lang,
                                           "source": "SubCat"})
                        break
                if candidates:
                    self.log("subtitlecat 命中中文字幕：%s" % filename)
            except RuntimeError:
                raise
            except Exception as e:  # noqa: BLE001
                self.log("subtitlecat 查询失败 %s：%s" % (filename, e), "warn")

        if not candidates:
            with self.lock:
                self.state["stats"]["failed"] += 1
            self.log("未找到中文字幕：%s" % filename, "warn")
            return

        candidates.sort(key=lambda x: (x["pri"], -round(x.get("sim", 0.0), 3),
                                       -x["score"], -x["star"]))
        last_err = None
        for cand in candidates[:4]:
            if self.cancel_flag.is_set():
                raise RuntimeError("cancelled")
            dst = os.path.join(out_dir, "%s.%s" % (target_base, cand["ext"]))
            if os.path.exists(dst) and not cfg.get("force_overwrite"):
                with self.lock:
                    self.state["stats"]["skipped"] += 1
                return
            try:
                size = save_subtitle(cand["url"], dst)
                with self.lock:
                    self.state["stats"]["downloaded"] += 1
                self.log("已保存 %s（%s / %s / %d 字节）" % (
                    os.path.basename(dst), cand["source"], cand["lang"], size), "ok")
                return
            except Exception as e:  # noqa: BLE001
                last_err = e
                continue
        with self.lock:
            self.state["stats"]["failed"] += 1
        self.log("下载失败 %s：%s" % (filename, last_err), "error")


# --------------------------------------------------------------------------- #
# 目录浏览（供 Web UI 选择目录）
# --------------------------------------------------------------------------- #
def list_dirs(path, limit=400):
    path = os.path.abspath(os.path.expanduser(path or "/"))
    if not os.path.isdir(path):
        return {"ok": False, "error": "目录不存在", "path": path, "items": []}
    items = []
    try:
        for entry in sorted(os.scandir(path), key=lambda e: e.name.lower()):
            try:
                if not entry.is_dir(follow_symlinks=False):
                    if entry.is_symlink():
                        continue
                if entry.name.lower() in SKIP_DIRS or entry.name.startswith("."):
                    continue
                items.append({"name": entry.name, "path": entry.path})
            except OSError:
                continue
            if len(items) >= limit:
                break
    except PermissionError:
        return {"ok": False, "error": "无权限读取该目录", "path": path, "items": []}
    parent = os.path.dirname(path) if path != "/" else ""
    return {"ok": True, "path": path, "parent": parent, "items": items}
