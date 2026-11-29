(function () {
  "use strict";

  var API = "api/";
  var dirs = [];
  var lastLogTs = 0;
  var browseCur = "/";
  var browseParent = "";

  function $(id) { return document.getElementById(id); }

  function toast(msg) {
    var el = $("toast");
    el.textContent = msg;
    el.classList.add("show");
    clearTimeout(el._t);
    el._t = setTimeout(function () { el.classList.remove("show"); }, 1900);
  }

  function req(path, opt) {
    opt = opt || {};
    return fetch(API + path, {
      method: opt.method || "GET",
      headers: { "Content-Type": "application/json" },
      body: opt.body ? JSON.stringify(opt.body) : undefined,
      cache: "no-store"
    }).then(function (r) { return r.json(); });
  }

  // ---------------- 目录管理 ----------------
  function renderDirs() {
    var ul = $("dirList");
    ul.innerHTML = "";
    if (!dirs.length) {
      ul.innerHTML = '<li><span class="empty">尚未添加目录</span></li>';
      return;
    }
    dirs.forEach(function (d, i) {
      var li = document.createElement("li");
      var sp = document.createElement("span");
      sp.className = "path";
      sp.textContent = d;
      var btn = document.createElement("button");
      btn.className = "ghost danger";
      btn.textContent = "移除";
      btn.onclick = function () {
        dirs.splice(i, 1);
        renderDirs();
        saveConfig(true);
      };
      li.appendChild(sp);
      li.appendChild(btn);
      ul.appendChild(li);
    });
  }

  function addDir(p) {
    p = (p || "").trim().replace(/\/+$/, "");
    if (!p) { toast("请输入目录路径"); return; }
    if (p.charAt(0) !== "/") { toast("请填写绝对路径，例如 /vol1/1000/Media"); return; }
    if (dirs.indexOf(p) >= 0) { toast("该目录已在列表中"); return; }
    dirs.push(p);
    renderDirs();
    saveConfig(true);
  }

  // ---------------- 设置读写 ----------------
  function fillConfig(cfg) {
    dirs = (cfg.dirs || []).slice();
    renderDirs();
    $("swXunlei").checked = !!cfg.enable_xunlei;
    $("swSubcat").checked = !!cfg.enable_subtitlecat;
    $("swOverwrite").checked = !!cfg.force_overwrite;
    $("inpInterval").value = cfg.interval_hours;
    $("inpMinSize").value = cfg.min_size_mb;
  }

  function collectConfig() {
    return {
      dirs: dirs,
      enable_xunlei: $("swXunlei").checked,
      enable_subtitlecat: $("swSubcat").checked,
      force_overwrite: $("swOverwrite").checked,
      interval_hours: parseFloat($("inpInterval").value || 0),
      min_size_mb: parseFloat($("inpMinSize").value || 0)
    };
  }

  function saveConfig(silent) {
    return req("config", { method: "POST", body: collectConfig() }).then(function (r) {
      if (!r.ok) { toast(r.error || "保存失败"); return; }
      if (!silent) toast("设置已保存");
      fillConfig(r.config);
    }).catch(function () { toast("保存失败，请检查服务状态"); });
  }

  // ---------------- 状态轮询 ----------------
  function renderStatus(st) {
    var badge = $("badge");
    var running = !!st.running;
    badge.classList.toggle("run", running);
    $("badgeText").textContent = running ? "扫描中" : "空闲";

    $("bar").style.width = (st.progress || 0) + "%";
    var s = st.stats || {};
    $("stScanned").textContent = s.scanned || 0;
    $("stSkipped").textContent = s.skipped || 0;
    $("stDownloaded").textContent = s.downloaded || 0;
    $("stFailed").textContent = s.failed || 0;

    if (running) {
      var txt = st.current ? ("正在处理：" + st.current) : "准备中…";
      txt += "（" + (st.done || 0) + "/" + (st.total || 0) + "）";
      $("current").textContent = txt;
      $("btnScan").disabled = true;
      $("btnStop").disabled = false;
    } else {
      $("current").textContent = st.next_run
        ? ("下次自动扫描：" + new Date(st.next_run * 1000).toLocaleString())
        : "等待任务…";
      $("btnScan").disabled = false;
      $("btnStop").disabled = true;
    }
    $("lastResult").textContent = st.last_result ? ("上次结果：" + st.last_result) : "";
  }

  function pollStatus() {
    req("status").then(function (r) {
      if (r.ok) renderStatus(r.status);
    }).catch(function () {
      $("badgeText").textContent = "服务未连接";
      $("badge").classList.remove("run");
    });
  }

  // ---------------- 日志 ----------------
  function pullLogs() {
    req("logs?since=" + lastLogTs).then(function (r) {
      if (!r.ok || !r.logs) return;
      var box = $("logs");
      r.logs.forEach(function (l) {
        var d = document.createElement("div");
        d.className = l.level || "info";
        var t = document.createElement("span");
        t.className = "t";
        t.textContent = new Date(l.ts * 1000).toLocaleTimeString();
        d.appendChild(t);
        d.appendChild(document.createTextNode(l.msg));
        box.appendChild(d);
        if (l.ts > lastLogTs) lastLogTs = l.ts;
      });
      while (box.childNodes.length > 800) box.removeChild(box.firstChild);
      box.scrollTop = box.scrollHeight;
      $("logTag").textContent = box.childNodes.length + " 条";
    }).catch(function () {});
  }

  // ---------------- 目录浏览 ----------------
  function loadBrowse(path) {
    req("browse?path=" + encodeURIComponent(path)).then(function (r) {
      if (!r.ok) { toast(r.error || "无法读取目录"); return; }
      browseCur = r.path;
      browseParent = r.parent || "";
      $("browsePath").textContent = r.path;
      var box = $("browseList");
      box.innerHTML = "";
      if (!r.items.length) {
        box.innerHTML = '<div style="color:#8fa3bf">（没有子目录）</div>';
      }
      r.items.forEach(function (it) {
        var d = document.createElement("div");
        d.textContent = "▸ " + it.name;
        d.onclick = function () { loadBrowse(it.path); };
        box.appendChild(d);
      });
    });
  }

  function openBrowse() {
    $("modal").classList.add("show");
    var start = dirs.length ? dirs[0] : null;
    if (start) { loadBrowse(start); return; }
    req("volumes").then(function (r) {
      var base = (r && r.items && r.items.length) ? r.items[0] : "/";
      loadBrowse(base);
    }).catch(function () { loadBrowse("/"); });
  }

  // ---------------- 事件绑定 ----------------
  function bind() {
    $("btnAddDir").onclick = function () { addDir($("dirInput").value); $("dirInput").value = ""; };
    $("dirInput").addEventListener("keydown", function (e) {
      if (e.key === "Enter") { addDir($("dirInput").value); $("dirInput").value = ""; }
    });
    $("btnBrowse").onclick = openBrowse;
    $("btnPick").onclick = function () {
      addDir(browseCur);
      $("modal").classList.remove("show");
    };
    $("btnCancel").onclick = function () { $("modal").classList.remove("show"); };
    $("btnUp").onclick = function () { if (browseParent) loadBrowse(browseParent); };
    $("modal").addEventListener("click", function (e) {
      if (e.target === $("modal")) $("modal").classList.remove("show");
    });

    $("btnSave").onclick = function () { saveConfig(false); };
    $("btnScan").onclick = function () {
      req("scan", { method: "POST" }).then(function () {
        toast("已开始扫描");
        pollStatus();
      }).catch(function () { toast("启动失败"); });
    };
    $("btnStop").onclick = function () {
      req("stop", { method: "POST" }).then(function (r) {
        toast(r.stopped ? "已请求停止" : "当前没有运行中的扫描");
      }).catch(function () { toast("操作失败"); });
    };
    ["swXunlei", "swSubcat", "swOverwrite"].forEach(function (id) {
      $(id).addEventListener("change", function () { saveConfig(true); });
    });
    ["inpInterval", "inpMinSize"].forEach(function (id) {
      $(id).addEventListener("change", function () { saveConfig(true); });
    });
  }

  function boot() {
    bind();
    req("config").then(function (r) {
      if (r.ok) fillConfig(r.config);
    }).catch(function () {});
    pollStatus();
    pullLogs();
    setInterval(pollStatus, 2000);
    setInterval(pullLogs, 2000);
  }

  document.addEventListener("DOMContentLoaded", boot);
})();
