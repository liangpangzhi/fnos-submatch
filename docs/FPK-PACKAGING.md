# fnOS fpk 结构与打包要点

## 1. 外层 fpk

`.fpk` 其实是 tar.gz，根目录结构：

```
manifest                 # 应用元信息（必填字段见下）
ICON.PNG                 # 桌面/列表图标
ICON_256.PNG             # 大图标
cmd/                     # 生命周期脚本（755）
  main
  install_init
  install_callback
  upgrade_init
  upgrade_callback
  uninstall_init
  uninstall_callback
  config_init
  config_callback
config/                  # privilege / resource
wizard/                  # 安装与设置向导描述
app.tgz                  # 应用本体（tar.gz，解到 /var/apps/<appname>）
```

## 2. manifest 必填字段

`appname`、`version`、`display_name`、`desc`、`source=thirdparty`、`platform`、
`ctl_stop`、`checkport`、`service_port`、`desktop_uidir`、`desktop_applaunchname`。

- `checksum` 必须是 **app.tgz 的 MD5**，与包内实际文件不一致会导致安装失败。
- `service_port` 会以环境变量形式注入给 `cmd/main`，服务必须监听该端口。

## 3. 生命周期脚本约定

- 脚本首行 `#!/bin/bash`，权限 755。
- 运行时环境变量：`TRIM_APPDEST`（应用目录）、`TRIM_PKGVAR`（可写的 var 目录）、`TRIM_SERVICE_PORT`、`TRIM_APPDEST_*` 等。
- 启动脚本需自行守护（本应用用 `nohup python3 -u server/submatch.py &` + pid 文件），
  `ctl_stop` 负责按 pid 停止。
- 需兼容 fnOS 自带 `python3` 缺失的情况：脚本里按 `/var/apps/python312/target/bin/python3` → `python3` 顺序探测。

## 4. 打包注意

- `app.tgz` 内保持相对路径从应用根开始（`server/`、`www/`、`ui/`），不要带上前缀目录。
- 权限：`.py` 644、入口脚本 755，目录 755。
- tar 使用 GNU 格式便于 fnOS 解包；不要写入绝对路径或 `..`。
- 打包后用 `tar tzf` 复核文件清单，再算 MD5 写进 manifest。
