# 字幕匹配助手 · 飞牛 fnOS 版 (fnos-submatch)

> ### 非官方发布 / 第三方版权声明
> 本项目**不是原作者的官方发布**。它只做一件事：把 Windows 程序「**字幕搜索工具 2.1**」的逻辑，
> 用 **Python 标准库**独立重写为一个可以在飞牛 fnOS 上安装的 `fpk` 应用。
> **「字幕搜索工具 2.1」的程序本体、名称、界面文案及相关权益归其原作者所有**，与本人无关。
> 本仓库**不包含**原程序的任何二进制、安装包、内嵌脚本或反编译代码，仅包含本人独立编写的服务端逻辑与打包脚本。
> 若原作者认为本项目存在不妥，请提 Issue，本人会立即处理（修改或删除）。

---

一个自用的 fnOS 小工具：递归扫描 NAS 上的影音目录，为每个视频匹配中文字幕，下载到**视频所在目录**并**重命名为与视频同名**，播放器（Jellyfin / Emby / Infuse / 飞牛影视等）即可自动加载。

- 纯 Python 标准库实现，**无第三方依赖**，不需要 docker，不联网安装任何包
- 交付物：`submatch-1.0.0-fnos.fpk`（约 28 KB），在 Release 中下载
- 匹配规则与原版一致：**迅雷字幕 GCID 精确匹配**为主，片名检索兜底，中文字幕优先级 简体 > 繁体 > 泛中文

## 目录结构

```
fnos-submatch/
├── src/
│   └── app/
│       ├── server/
│       │   ├── engine.py      # 扫描/GCID 计算/字幕源检索/下载落盘
│       │   ├── submatch.py    # HTTP 服务与 API（含网页界面后端）
│       │   └── setup_cfg.py   # 安装向导参数落盘
│       └── www/               # 网页界面（原生 HTML/CSS/JS，无框架）
│           ├── index.html
│           ├── app.js
│           └── style.css
├── packaging/
│   └── build_fpk.py           # 生成 cmd/config/wizard/manifest/图标 并打出 .fpk
├── docs/
│   ├── USAGE.md               # 安装与使用说明（详细版）
│   └── FPK-PACKAGING.md       # fnOS fpk 结构与打包要点
├── LICENSE
└── .gitignore
```

`src/cmd/`、`src/config/`、`src/wizard/`、`src/manifest`、`src/ICON*.PNG`、`src/app/ui/`、`dist/`
都是**构建产物**，由 `packaging/build_fpk.py` 生成，不入库。

## 安装（全程图形界面）

1. fnOS 桌面 → **应用中心** → 右上角 **…** → **手动安装应用**
2. 选择 Release 里的 `submatch-1.0.0-fnos.fpk`
3. 安装向导中填写：
   - **影音目录**：NAS 绝对路径，多个用英文分号 `;` 分隔，例如
     `/vol1/1000/Media/电影;/vol1/1000/Media/剧集`（也可留空，装好后在网页界面里加）
   - **自动扫描间隔（小时）**：`6` = 每 6 小时一轮；`0` = 只在手动点击时扫描
   - **启用 subtitlecat 备用源**：默认开启，国内网络常连不上，失败自动跳过，不影响主流程
4. 装好后桌面出现「字幕匹配助手」图标，点开即网页界面

> 运行依赖 fnOS 自带的 `python3`。若日志提示「未找到 python3」，到应用中心装 **Python 3.12** 运行时即可
> （启动脚本会自动优先使用 `/var/apps/python312/target/bin/python3`）。

## 使用

| 区域 | 说明 |
| --- | --- |
| 影音目录 | 输入路径后点「浏览」逐级选目录，或直接粘贴绝对路径，点「添加」 |
| 扫描间隔 | 0 = 仅手动；> 0 = 定时自动扫描 |
| 立即扫描 | 触发一轮完整扫描，进度与日志实时刷新 |
| 停止 | 中断当前这轮扫描（已下载的字幕保留） |
| 强制覆盖 | 开启后，即使视频旁已有字幕也会重新下载覆盖 |
| 日志 | 每条视频的中文命中数、命中来源、保存文件名与字节数 |

详细说明见 [docs/USAGE.md](docs/USAGE.md)。

## 匹配与命名规则

- **主源：迅雷字幕（GCID 精确匹配）**：按原版算法对视频分块 SHA1 计算 GCID（≤128MB 用 128KB 块、≤512MB 用 256KB、≤1GB 用 512KB、>1GB 用 1MB，逐块 SHA1 后再整体 SHA1，转 40 位大写十六进制）；GCID 无命中时用清理后的片名检索兜底（`流浪地球2.The.Wandering.Earth.II.2023.1080p.WEB-DL` → `流浪地球2 The Wandering Earth II 2023`）。
- **中文字幕优先**：简体 > 繁体 > 泛中文；接口无语言元数据时按字幕名称文本判定（含 `中/简/繁/chs/cht/chi/gb/big5` 等）。
- **落盘位置**：与视频**同目录**，文件名为「视频名（去扩展名）+ 字幕扩展名」：
  `流浪地球2....1080p.WEB-DL.mkv` → `流浪地球2....1080p.WEB-DL.srt`
- **已有字幕不重复下载**：同目录已存在同名 `.srt/.ass/.ssa/.sub/.sup/.vtt/.idx/.smi/.lrc` 即跳过。
- 自动跳过系统目录：`@eadir`、`#recycle`、`#snapshot`、`@appstore`、`@appdata`、`.@#local`、`$RECYCLE.BIN`、`System Volume Information`、`lost+found`。
- 支持视频扩展名：mkv/mp4/avi/mov/wmv/flv/ts/m4v/rmvb/rm/mpeg/mpg/webm/iso/vob/m2ts/mts/3gp。

## 参数

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| dirs | 空 | 扫描根目录列表，递归 |
| interval_hours | 6 | 自动扫描间隔（小时），0 = 仅手动 |
| enable_xunlei | true | 迅雷字幕源（主源，建议保持开启） |
| enable_subtitlecat | true | subtitlecat 备用源（国内常被重置，可关） |
| force_overwrite | false | 已有字幕是否覆盖 |
| min_size_mb | 20 | 小于该体积的文件跳过（过滤样片/花絮） |
| request_delay | 1.0 | 每个视频之间的请求间隔（秒），避免触发限流 |
| port | 18086 | Web 服务端口（由 fpk 的 `service_port` 注入） |

配置文件：`/var/apps/submatch/var/config.json`；日志：`/var/apps/submatch/var/service.log`、`run.log`。

## 从源码构建 fpk

```bash
python packaging/build_fpk.py      # 需要 Python 3（Windows / Linux 均可）
# 产物: dist/submatch-1.0.0-fnos.fpk
```

脚本会依次生成 `cmd/`（9 个 755 脚本）、`config/`、`wizard/`、`manifest`、多尺寸图标，
把 `src/app/` 打成 `app.tgz`，以其 MD5 写入 manifest 的 `checksum`，最后打成 `.fpk`。
细节见 [docs/FPK-PACKAGING.md](docs/FPK-PACKAGING.md)。

## 验证记录

**本地（Windows，等价运行）**

| 项目 | 结果 |
| --- | --- |
| fpk 结构 | manifest / ICON.PNG / ICON_256.PNG / cmd（9 个脚本，755）/ config / wizard / app.tgz 齐全 |
| checksum | manifest 的 `checksum` 与 app.tgz 的 MD5 一致 |
| 语法 | app.tgz 内 3 个 .py 全部 `py_compile` 通过 |
| 接口 | `/api/status`、`/api/config`、`/api/volumes`、`/api/browse`、`/api/scan`、`/`、`/app.js`、`/style.css` 全部 200 |
| 端到端 | 3 个假视频（204KB mkv）：迅雷命中 43/55/3 条中文候选，全部下载成功并同名落盘；第二轮全部正确跳过 |
| 字幕有效性 | 抽查字幕为简体中文正文（6006 汉字 / 37922 字符），带 UTF-8 BOM，时间轴正常 |

**真机（fnOS 1.2.1102 / Debian 12 bookworm / 内核 6.18.18，x86_64）**

| 项目 | 结果 |
| --- | --- |
| 部署方式 | 手工解包 fpk 到 `/var/apps/submatch`，注入 `TRIM_*` 环境变量后执行 cmd 钩子并启动服务 |
| 接口 | `POST /api/config`、`POST /api/scan` 均返回成功 |
| 扫描 | 1 个测试视频命中 7 条中文候选，字幕成功保存为同名 `.srt` |
| 幂等 | 二次扫描正确跳过已有字幕 |

> 真机验证走的是手工解包 + 命令行启动，**应用中心 GUI 安装流程、桌面图标注册、开机自启与守护托管尚未在真机上完整验证**，首次安装后请看一眼日志确认。

## 已知限制

1. **subtitlecat 备用源**：国内直连返回连接重置（`ConnectionResetError 10054`），逻辑已实现，能否出结果取决于出网环境；主源迅雷正常。
2. **subhd.tv**：能搜到简/繁字幕，但详情页下载需微信扫码验证（`请先在微信公众号验证…`），无法无人值守，未集成。
3. **片名兜底有错配风险**：GCID 无命中时按片名检索，可能命中同名续作/翻拍（测试中出现过命中《国家宝藏2》而非目标片的情况）。可关闭兜底或在日志中核对后手动修正。
4. 迅雷接口走 `http://` + IP 直连 + Host 头，与原版行为一致；若网络对 80 出网有限制，会表现为「迅雷命中 0 条」。
5. 卸载后 `/var/apps/submatch/var/` 下的配置与日志需手动清理（卸载向导中有提示）。

## 许可

- 本项目自有代码：**MIT**，见 [LICENSE](LICENSE)。
- 原程序「字幕搜索工具 2.1」的一切权益归原作者；本项目与其作者无从属关系，未获其授权或背书。
- 字幕内容版权归各自字幕组/发布者，本项目仅做检索与下载搬运，请自行确保使用场景合法。
