AlphaBrain 宿主机 H5 局域网控制台 🖥️
# AlphaBrain 宿主机 H5 局域网控制台 🖥️
## 一、基础信息 📋
**项目简介：** 本项目是部署在机器人真实宿主机上的 H5/Web 控制台 🚀，用于通过浏览器在局域网内控制 AlphaBrain/智魔方业务容器的启动、停止、重启、关机、模块维护和日志导出。
> 注意：本服务必须运行在真实宿主机上，不能部署在普通业务容器中代替宿主机控制 ⚠️。项目会直接调用 `docker`、`xhost`、`systemctl`、`pactl`/`pulseaudio` 等宿主机命令。
| 项目 | 说明 |
| ---- | ---- |
| 项目名称 | AlphaBrain 宿主机 H5 局域网控制台 |
| 仓库地址 | `https://gitlab.ai2rob.com/lingpeng/power_control_web.git` 📦 |
| 默认访问地址 | `http://<宿主机IP>:18083/` 🌐 |
| 本机访问地址 | `http://127.0.0.1:18083/` 🔗 |
| 开发者/维护人 | 凌鹏 🧑💻 |
| 联系方式 | peng.ling@ai2robotics.com📫 |
| 当前版本 | v2.0.5 |
| 更新日期 | 2026-06-12 |
## 二、技术栈 🛠️
| 类型 | 技术 |
| ---- | ---- |
| 后端 | Python 3.10+、FastAPI、Uvicorn 🐍 |
| 前端 | 原生 HTML、CSS、JavaScript 💻 |
| 宿主机集成 | Docker CLI、systemd、xhost、PulseAudio/pactl 🐳 |
| 业务容器 | ROS 2 Humble、AlphaBrainSystem 🤖 |
| 数据存储 | JSON 配置文件、本地日志文件 📄 |
| 数据库 | 无 ❌ |
## 三、环境依赖 📥
### 运行系统 💻
推荐运行环境：
- Ubuntu 22.04 或同类 Linux 宿主机 🐧
- Python 3.10+ 🐍
- Docker 🐳
- systemd 🛡️
- 可访问业务容器的宿主机用户 👤
Windows/macOS 只能用于查看或编辑代码，不适合作为本项目的真实运行环境 ❌。
### 宿主机软件依赖 📦
宿主机需要具备以下命令：
- `python3` 🐍
- `docker` 🐳
- `systemctl` 🛡️
- `xhost` 🖥️
- `pactl` 或 `pulseaudio` 🔊
- `curl` 🌐
- `rsync`（一键部署脚本需要）🔄
Ubuntu 依赖安装示例：
```bash
sudo apt update
sudo apt install -y python3 python3-pip docker.io curl rsync x11-xserver-utils pulseaudio-utils
python3 -m pip install --user fastapi uvicorn
```
如果使用虚拟环境：
```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install fastapi uvicorn
```
使用虚拟环境部署 systemd 时，需要指定 Python 路径：
```bash
sudo ALPHABRAIN_POWER_WEB_PYTHON_BIN=/opt/alphabrain/power_control_web/.venv/bin/python ./install_systemd_service.sh
```
### 业务容器依赖 🤖
被控制的业务容器内需要满足：
- 存在项目目录，默认：`/root/AlphaBrainSystem` 📂
- 存在 ROS 2 Humble 环境：`/opt/ros/humble/setup.bash` 🤖
- 存在工作区环境：`install/setup.bash` 🛠️
- 存在小脑启动脚本：`scripts/COFFEE/ros_nodes.sh` 🧠
- 存在大脑启动脚本：`scripts/COFFEE/behavior.sh` 🧠
- 存在关机前收尾脚本：`tools/arm_tools/pre_shutdown_release.py` 🛑
- 可选存在容器音频初始化脚本：`/root/sdk_3328/aiui_node/audio.sh` 🔊
## 四、快速启动 ⚡
### 1. 拉取代码 📥
```bash
git clone https://gitlab.ai2rob.com/lingpeng/power_control_web.git
cd power_control_web
```
### 2. 修改默认容器配置 ⚙️
编辑 `power_control_web.env`：
```bash
export ALPHABRAIN_CONTAINER_NAME="cream-1.7.0"
export ALPHABRAIN_CONTAINER_REPO_ROOT="/root/AlphaBrainSystem"
export ALPHABRAIN_CONTAINER_PYTHON="python"
```
常用配置说明：
- `ALPHABRAIN_CONTAINER_NAME`：默认控制的 Docker 容器名称 🐳。
- `ALPHABRAIN_CONTAINER_REPO_ROOT`：业务容器内 AlphaBrainSystem 项目路径 📂。
- `ALPHABRAIN_CONTAINER_PYTHON`：业务容器内执行 Python 脚本使用的命令 🐍。
### 3. 本地启动 🚀
```bash
./launch_host_lan_web.sh
```
默认监听：
```text
0.0.0.0:18083
```
浏览器访问：
```text
http://<宿主机IP>:18083/
```
指定端口启动：
```bash
ALPHABRAIN_POWER_WEB_PORT=18080 ./launch_host_lan_web.sh
```
开启访问 token：
```bash
ALPHABRAIN_POWER_WEB_TOKEN="your-token" ./launch_host_lan_web.sh
```
访问时携带 token：
```text
http://<宿主机IP>:18083/?token=your-token
```
前端会把 token 保存到浏览器`localStorage`，后续 API 请求会自动携带 🔒。
## 五、项目目录结构 📂
```text
power_control_web/
├── README.md                   # 项目说明文档 📄
├── 部署教程.md                 # 宿主机 systemd 一键部署教程 📖
├── host_web_api.py             # FastAPI 入口，提供页面和 API 🚪
├── controller.py               # 宿主机控制逻辑，封装 Docker、音频、电源和日志操作 🎮
├── launch_host_lan_web.sh      # 本地启动脚本 🚀
├── install_systemd_service.sh  # 安装 systemd 服务的一键部署脚本 🛠️
├── power_control_web.env       # 默认容器和运行参数配置 ⚙️
└── web/
    ├── index.html              # H5 控制台页面 🖥️
    ├── app.js                  # 前端交互逻辑 💡
    ├── api.js                  # 前端 API 封装和 token 处理 🔗
    └── style.css               # 页面样式 🎨
```
运行后会生成：
```text
logs/                         # 运行日志目录，默认被 git 忽略 📊
logs/control_events.jsonl     # 宿主机控制事件日志 📝
logs/exports/                 # 导出的日志文件和 zip 包 📤
runtime/settings.json         # systemd 部署默认持久化配置，运行时生成 ⚙️
```
## 六、配置说明 ⚙️
### 配置文件 📄
| 路径 | 说明 |
| ---- | ---- |
| `power_control_web.env` | 启动脚本和 systemd 服务加载的环境变量配置 🔧 |
| `runtime/settings.json` | systemd 部署默认持久化配置，运行时生成 📝 |
| `~/.config/alphabrain/power_control_web/settings.json` | 默认持久化配置路径 📂 |
| `settings.json` | 旧版兼容配置；如果存在且新配置不存在，程序会尝试读取 📜 |
可以通过 `ALPHABRAIN_POWER_WEB_SETTINGS_PATH` 覆盖配置保存位置 ✏️。
### 环境变量 🔑
| 变量 | 默认值 | 说明 |
| ---- | ---- | ---- |
| `ALPHABRAIN_POWER_WEB_HOST` | `0.0.0.0` | Web 服务监听地址 🌐 |
| `ALPHABRAIN_POWER_WEB_PORT` | `18083` | Web 服务监听端口 🔌 |
| `ALPHABRAIN_POWER_WEB_TOKEN` | 空 | 可选访问 token，非空时 API 需要鉴权 🔒 |
| `ALPHABRAIN_POWER_WEB_CORS` | `*` | CORS 允许来源 🚪 |
| `ALPHABRAIN_POWER_WEB_LOG_DIR` | `./logs` | 日志目录 📊 |
| `ALPHABRAIN_POWER_WEB_SETTINGS_PATH` | `~/.config/alphabrain/power_control_web/settings.json` | 配置持久化路径 📂 |
| `ALPHABRAIN_POWER_WEB_ENV_FILE` | `./power_control_web.env` | 启动脚本加载的 env 文件 📄 |
| `ALPHABRAIN_CONTAINER_NAME` | `coffee` | 默认业务容器名称 🐳 |
| `ALPHABRAIN_CONTAINER_REPO_ROOT` | `/root/AlphaBrainSystem` | 容器内业务项目路径 📂 |
| `ALPHABRAIN_CONTAINER_PYTHON` | `python` | 容器内 Python 命令 🐍 |
| `ALPHABRAIN_CONTAINER_AUDIO_SCRIPT` | `/root/sdk_3328/aiui_node/audio.sh` | 容器音频初始化脚本 🔊 |
| `ALPHABRAIN_POWER_WEB_EXTRA_LOG_DIRS` | 空 | 导出完整日志包时额外收集的日志目录，多个目录用`:` 分隔 📤 |
| `ALPHABRAIN_DOCKER_BIN` | 自动查找 | 自定义 `docker` 命令路径 🐳 |
| `ALPHABRAIN_XHOST_BIN` | 自动查找 | 自定义 `xhost` 命令路径 🖥️ |
| `ALPHABRAIN_SYSTEMCTL_BIN` | 自动查找 | 自定义 `systemctl` 命令路径 🛡️ |
| `ALPHABRAIN_PACTL_BIN` | 自动查找 | 自定义 `pactl` 命令路径 🔊 |
| `ALPHABRAIN_PULSEAUDIO_BIN` | 自动查找 | 自定义 `pulseaudio` 命令路径 🔊 |
### 本地开发和生产部署区别 🔄
| 场景 | 启动方式 | 配置路径 | 说明 |
| ---- | ---- | ---- | ---- |
| 本地调试 🧪 | `./launch_host_lan_web.sh` | 默认用户目录配置 | 适合临时启动和验证 ✅ |
| 生产部署 🚀 | `sudo ./install_systemd_service.sh` | `/opt/alphabrain/power_control_web/runtime/settings.json` | 适合开机自启和长期运行 🛡️ |
## 七、开发规范 📏
### 分支规范 🌿
建议使用以下分支模型：
- `main`：稳定可部署版本 ✅
- `dev`：日常集成分支 🔄
- `feature/<功能名>`：新功能开发 ✨
- `fix/<问题名>`：缺陷修复 🛠️
- `release/<版本号>`：发布准备分支 📦
### 提交规范 ✍️
建议 commit 格式：
```text
<type>(<scope>): <subject>
```
常用类型：
- `feat`：新增功能 ✨
- `fix`：修复问题 🛠️
- `docs`：文档更新 📄
- `style`：样式或格式调整 🎨
- `refactor`：重构 🔄
- `test`：测试相关 🧪
- `chore`：构建、脚本、依赖等杂项 📦
示例：
```text
feat(web): add container quick switch panel
fix(controller): handle docker command missing on host
docs(readme): update deployment guide
```
### 代码规范 💻
- Python 代码保持类型标注和清晰的错误返回结构 🐍。
- 前端代码保持原生 HTML/CSS/JS，不引入构建链时不要增加 npm 依赖 🖥️。
- API 返回统一使用 `ok`、`message`、`reason` 等字段，便于前端展示和排查 🔍。
- 涉及关机、重启、停止流程的改动必须确认失败分支和日志记录 🛑。
### 合并流程 🔄
建议流程：
1. 从 `dev` 或最新目标分支创建功能分支 🌿。
2. 完成本地验证，确认控制台页面、API、日志流程可用 ✅。
3. 提交 MR/PR，说明影响范围、测试步骤和回滚方式 📄。
4. 至少一名维护人 Review 后合并 👥。
5. 合并到 `main` 后再进行宿主机部署 🚀。
## 八、常见问题 FAQ ❓
### 1. 网页能打开，但提示找不到 `docker`
通常说明服务没有运行在真实宿主机上，或者服务进程的 `PATH` 不包含 Docker 命令路径 🐳。请确认部署位置是宿主机，并检查：
```bash
which docker
systemctl status alphabrain-power-web.service
```
必要时通过 `ALPHABRAIN_DOCKER_BIN=/usr/bin/docker` 指定路径 ✏️。
### 2. `systemctl poweroff/reboot` 提示 `Interactive authentication required`
这是宿主机权限限制，不是 Web 服务启动失败 ⚠️。需要为运行服务的用户配置合适的 sudo/polkit/systemd 权限，或由具备权限的服务用户运行 👤。
### 3. 端口 `18083` 被占用
换端口启动：
```bash
ALPHABRAIN_POWER_WEB_PORT=18080 ./launch_host_lan_web.sh
```
systemd 部署时：
```bash
sudo ALPHABRAIN_POWER_WEB_PORT=18080 ./install_systemd_service.sh
```
### 4. Python 提示找不到 `fastapi` 或 `uvicorn`
安装依赖：
```bash
python3 -m pip install --user fastapi uvicorn
```
如果使用 systemd，确认服务使用的 Python 和安装依赖的 Python 是同一个 🐍。可通过 `ALPHABRAIN_POWER_WEB_PYTHON_BIN` 指定。
### 5. 容器能启动，但大脑/小脑启动失败
检查容器内路径和脚本 🧠：
```bash
docker exec -it <容器名> bash
cd /root/AlphaBrainSystem
ls scripts/COFFEE/ros_nodes.sh
ls scripts/COFFEE/behavior.sh
ls install/setup.bash
```
如果项目路径不是 `=/root/AlphaBrainSystem`，请修改 `ALPHABRAIN_CONTAINER_REPO_ROOT` 或在网页的高级配置中更新 ✏️。
### 6. 网页操作一直显示忙碌
服务同一时间只允许一个控制流程执行 ⏳。等待当前流程完成后刷新状态；如确认流程卡死，查看服务日志：
```bash
journalctl -u alphabrain-power-web.service -f
```
### 7. 日志导出后下载失败
确认导出目录存在且服务用户有写权限 📤：
```bash
ls -la /opt/alphabrain/power_control_web/logs/exports
```
## 九、接口文档 / 功能说明 📋
### 核心功能 ✨
- 一键开机：执行 `xhost` 授权、释放宿主机音频、启动业务容器、容器音频初始化、启动小脑、启动大脑、启动后稳定性检查 🚀。
- 停止程序：中断大脑、等待退出、执行左臂收尾动作、停止小脑、清理残留进程、恢复宿主机音频 🛑。
- 一键关机：完整停止业务流程后调用宿主机 `systemctl poweroff` ⚡。
- 重启设备：完整停止业务流程后调用宿主机 `systemctl reboot` 🔄。
- 高级控制：单独启动/停止小脑，单独启动/停止大脑 🧠。
- 容器设置：查看宿主机容器列表，切换目标容器，保存容器路径和 Python 命令 🐳。
- 维护操作：清理业务容器 `=/dev/shm/*` 🧹。
- 日志功能：查看宿主机日志、模块日志，清空日志，导出当前视图，导出完整日志包 📊。
### API 列表 🔗
| 方法 | 路径 | 说明 |
| ---- | ---- | ---- |
| `GET` | `/api/status` | 查询宿主机、容器和大小脑运行状态 📊 |
| `GET` | `/api/settings` | 查询当前配置 ⚙️ |
| `GET` | `/api/containers` | 查询宿主机 Docker 容器列表 🐳 |
| `POST` | `/api/settings` | 更新容器名称、容器内项目路径、容器内 Python ✏️ |
| `POST` | `/api/settings/reset` | 恢复默认配置 🔄 |
| `POST` | `/api/start` | 一键开机 🚀 |
| `POST` | `/api/stop` | 停止全部业务流程 🛑 |
| `POST` | `/api/close-window` | 停止程序 🛑 |
| `POST` | `/api/reboot` | 停止业务后重启宿主机 🔄 |
| `POST` | `/api/poweroff` | 停止业务后关闭宿主机 ⚡ |
| `POST` | `/api/cleanup-shm` | 清理容器共享内存 🧹 |
| `POST` | `/api/modules/cerebellum/start` | 启动小脑 🧠 |
| `POST` | `/api/modules/cerebellum/stop` | 停止小脑 🧠 |
| `POST` | `/api/modules/brain/start` | 启动大脑 🧠 |
| `POST` | `/api/modules/brain/stop` | 停止大脑 🧠 |
| `GET` | `/api/logs?target=all\|cerebellum\|brain\|host` | 查询日志 📊 |
| `POST` | `/api/logs/clear` | 清空日志 🧹 |
| `POST` | `/api/logs/export` | 导出当前日志视图 📤 |
| `POST` | `/api/logs/export-full` | 导出完整日志包 📤 |
| `GET` | `/api/download/<file>` | 下载导出的日志文件 📥 |
### 鉴权方式 🔒
未设置 `ALPHABRAIN_POWER_WEB_TOKEN` 时不启用鉴权。设置后，API 支持以下任意方式：
- 请求头：`Authorization: Bearer <token>`
- 请求头：`X-AlphaBrain-Token: <token>`
- URL 参数：`?token=<token>`
## 十、部署上线 🚀
### systemd 一键部署 🛠️
进入项目目录：
```bash
cd power_control_web
sudo ./install_systemd_service.sh
```
脚本会自动完成：
- 同步代码到 `/opt/alphabrain/power_control_web` 📂
- 创建日志目录和运行目录 📊
- 生成 `/etc/systemd/system/alphabrain-power-web.service` 📄
- 设置开机自启动 🔄
- 启动服务 🚀
查看状态：
```bash
systemctl status alphabrain-power-web.service
```
查看实时日志：
```bash
journalctl -u alphabrain-power-web.service -f
```
常用维护命令：
```bash
sudo systemctl start alphabrain-power-web.service
sudo systemctl stop alphabrain-power-web.service
sudo systemctl restart alphabrain-power-web.service
```
### 更新部署 🔄
拿到新代码后重新执行：
```bash
cd power_control_web
sudo ./install_systemd_service.sh
```
脚本会覆盖代码，并尽量保留目标目录已有的 `power_control_web.env` ✅。
### 修改默认容器 🐳
生产部署后编辑：
```bash
sudo vi /opt/alphabrain/power_control_web/power_control_web.env
```
重启服务：
```bash
sudo systemctl restart alphabrain-power-web.service
```
## 十一、版本更新日志 📝

### v2.0.5（2026-06-12）
- 默认业务容器同步为 `coffee-2.0.5`。
- 动作调参页面兼容手机端和电脑浏览器，优化调参布局与操作体验。
- 调整动作调参类别命名，统一为“取杯准备、咖啡制作、冰淇淋制作、新冰淇淋制作、啤酒出杯、出餐交付”等现场可读名称。
- 咖啡机右手按键动作按饮品类型分组展示，每 4 组为一个饮品分组。
- 动作参数、业务配置和容器设置写入前统一备份到宿主机 `logs/backups/`，避免在容器内散落 `.power_web_backup_*` 文件。
- 补充并更新 `.deb` 打包部署说明，包内包含 Python 依赖离线 wheel。

### v2.0.3（2026-06-08）
- 增加统一版本文件 `VERSION`，同步 API、页面显示和 Debian 打包版本。
- 完成三阶段调参、配置维护、停机安全和 `.deb` 离线依赖打包能力。

### v2.0.1（2026-06-08）
- 
### v1.0.1（2026-05-10）
- 补充开发者/维护人及联系方式，完善基础信息；
- 新增版本号管理及更新日期，便于版本追溯。
- 修复一键启动过程中，由于之前关闭程序时，存在残余进程，大脑伪判断已启动，造成大脑没有启动成功

### v1.0.0（2026-05-01）
- 提供宿主机 H5 控制台和 FastAPI API 🖥️。
- 支持一键开机、停止程序、一键关机、重启设备 🚀。
- 支持小脑/大脑模块单独启动和停止 🧠。
- 支持容器列表读取、快速切换容器和配置持久化 🐳。
- 支持宿主机日志、模块日志查看、清空和导出 📊。
- 支持 systemd 一键部署和开机自启动 🔄。
---
### 补充说明（结合报错信息）
1. 仓库地址报错：`https://gitlab.ai2rob.com/lingpeng/power_control_web.git` 提示“网页解析失败”，可能是该仓库地址无法直接通过浏览器访问（仅支持Git克隆），建议通过 `git clone` 命令拉取代码，不要直接浏览器打开。
2. 本机访问地址报错：`http://127.0.0.1:18083/` 提示“URL拼写可能存在错误”，请检查：① 服务已正常启动（通过 `systemctl status alphabrain-power-web.service` 确认）；② 端口未被占用（可通过 `netstat -tuln | grep 18083` 排查）；③ URL无多余字符（如空格、换行符）。
3. 错误URL提示：`https://gitlab.ai2rob.com/lingpeng/power_control_web.git` 后拼接 `cd` 会导致URL无效，正确拉取代码命令为 `git clone 仓库地址 && cd 项目目录`，请勿将 `cd` 拼接在URL后。
