# 安装与使用说明

## 1. 安装

1. fnOS 桌面 → **应用中心** → 右上角 **…** → **手动安装应用**
2. 上传 `submatch-1.0.0-fnos.fpk`
3. 向导参数：
   - **影音目录**：绝对路径，多个用 `;` 分隔，例 `/vol1/1000/Media/电影;/vol1/1000/Media/剧集`
   - **自动扫描间隔（小时）**：`6`；`0` 表示只在手动点击时扫描
   - **启用 subtitlecat 备用源**：默认开
4. 完成后桌面出现「字幕匹配助手」图标

运行依赖：fnOS 自带 `python3`（必要时装应用中心的 Python 3.12 运行时，启动脚本会自动优先使用）。

## 2. 界面操作

| 区域 | 说明 |
| --- | --- |
| 影音目录 | 点「浏览」逐级选目录，或粘贴绝对路径后点「添加」；可删除已有条目 |
| 扫描间隔 | 0 = 仅手动；> 0 = 定时自动扫描（小时） |
| 立即扫描 | 触发一轮完整扫描，进度与日志实时刷新 |
| 停止 | 中断当前轮（已下载的字幕保留） |
| 强制覆盖 | 开启后即使已有字幕也重新下载覆盖 |
| 日志 | 每条视频的中文命中数、来源、保存文件名与字节数 |

首次安装且已配置目录时，会自动跑一轮扫描。

## 3. 服务与文件位置

| 项目 | 路径 |
| --- | --- |
| 应用目录 | `/var/apps/submatch` |
| 配置 | `/var/apps/submatch/var/config.json` |
| 日志 | `/var/apps/submatch/var/service.log`、`run.log` |
| 端口 | 18086（由 fpk `service_port` 决定，可在应用设置里改） |

## 4. API（便于脚本/自动化调用）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/status` | 当前状态、是否在扫描、进度 |
| GET/POST | `/api/config` | 读取 / 保存配置 |
| GET | `/api/volumes` | 列出存储卷 |
| GET | `/api/browse?path=` | 目录浏览 |
| POST | `/api/scan` | 触发扫描（可带 `{"force_overwrite":true}`） |

示例：

```bash
curl -s http://<NAS_IP>:18086/api/status
curl -s -X POST http://<NAS_IP>:18086/api/config -H 'Content-Type: application/json' \
     -d '{"dirs":["/vol1/1000/Media"],"interval_hours":6}'
curl -s -X POST http://<NAS_IP>:18086/api/scan -H 'Content-Type: application/json' -d '{}'
```

## 5. 卸载

应用中心 → 字幕匹配助手 → 卸载。应用本体删除，`/var/apps/submatch/var/` 下的配置与日志需手动清理。

## 6. 排障

| 现象 | 处理 |
| --- | --- |
| 提示「未找到 python3」 | 应用中心安装 Python 3.12 运行时，重启应用 |
| 迅雷命中 0 条 | 检查 NAS 是否能访问外网 80 端口；日志会记录请求错误 |
| 日志显示命中但目录里没有字幕 | 确认目录写权限；检查是否被 `min_size_mb` 过滤 |
| 匹配到错误影片 | 属片名兜底误命中的已知风险，核对日志后手动替换或改名重扫 |
