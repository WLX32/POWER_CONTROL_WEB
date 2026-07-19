# AlphaBrain Power Web Debian Packaging

这个目录用于生成可离线安装的 `.deb` 包。包内会包含：

- `power_control_web` 项目代码。
- `requirements.txt`。
- `vendor/wheels` Python 离线依赖。
- `alphabrain-power-web.service` systemd 服务。
- 安装后创建的 `/opt/alphabrain/power_control_web/.venv`。

## 构建

建议在目标机器同架构环境构建，例如 Jetson/arm64 就在 arm64 机器上构建：

```bash
cd /opt/alphabrain/power_control_web
bash packaging/build_deb.sh
```

生成文件：

```text
dist/alphabrain-power-web_<版本>_<架构>.deb
```

默认版本读取项目根目录的 `VERSION` 文件。可覆盖：

```bash
ALPHABRAIN_POWER_WEB_PACKAGE_VERSION=1.0.2 bash packaging/build_deb.sh
```

## 离线依赖

构建脚本会优先使用已有 wheelhouse：

```text
vendor/wheels/
```

如果不存在，构建脚本会在临时包目录内执行：

```bash
python3 -m pip download -r requirements.txt -d <pkgroot>/opt/alphabrain/power_control_web/vendor/wheels
```

现场离线构建时，请先在同架构联网机器准备好 `vendor/wheels`，或通过环境变量指定：

```bash
ALPHABRAIN_POWER_WEB_WHEELHOUSE=/path/to/wheels bash packaging/build_deb.sh
```

## 安装

```bash
sudo apt install ./dist/alphabrain-power-web_<版本>_<架构>.deb
```

包内已自带 Python wheels，安装时不会联网下载 `fastapi/uvicorn`。但系统包依赖仍由 apt 处理：

```text
python3, python3-venv, python3-pip, bash, systemd, rsync, curl, x11-xserver-utils, pulseaudio-utils
```

完全离线安装时，目标机需要提前安装这些系统包，或配置本地 apt 源。

安装后检查：

```bash
systemctl status alphabrain-power-web.service
journalctl -u alphabrain-power-web.service -f
```

## 配置

容器配置文件路径：

```text
/opt/alphabrain/power_control_web/power_control_web.env
```

升级包时该文件作为 Debian conffile 处理，尽量保留现场配置。
