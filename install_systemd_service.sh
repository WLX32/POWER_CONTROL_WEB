#!/usr/bin/env bash
set -euo pipefail

SERVICE_NAME="${ALPHABRAIN_POWER_WEB_SERVICE_NAME:-alphabrain-power-web}"
PACKAGE_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
INSTALL_DIR="${ALPHABRAIN_POWER_WEB_INSTALL_DIR:-/opt/alphabrain/power_control_web}"
RUN_USER="${ALPHABRAIN_POWER_WEB_RUN_USER:-${SUDO_USER:-robot}}"
HOST="${ALPHABRAIN_POWER_WEB_HOST:-0.0.0.0}"
PORT="${ALPHABRAIN_POWER_WEB_PORT:-18083}"
PYTHON_BIN="${ALPHABRAIN_POWER_WEB_PYTHON_BIN:-/usr/bin/python3}"
LOG_DIR="${ALPHABRAIN_POWER_WEB_LOG_DIR:-${INSTALL_DIR}/logs}"
SETTINGS_PATH="${ALPHABRAIN_POWER_WEB_SETTINGS_PATH:-${INSTALL_DIR}/runtime/settings.json}"
SERVICE_PATH="/etc/systemd/system/${SERVICE_NAME}.service"

require_root() {
  if [ "${EUID}" -ne 0 ]; then
    echo "请使用 sudo 运行此脚本。"
    exit 1
  fi
}

require_command() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "缺少命令：$1"
    exit 1
  fi
}

require_root
require_command rsync
require_command systemctl
require_command getent

if [ ! -x "${PYTHON_BIN}" ]; then
  echo "Python 不存在或不可执行：${PYTHON_BIN}"
  exit 1
fi

if ! id "${RUN_USER}" >/dev/null 2>&1; then
  echo "运行用户不存在：${RUN_USER}"
  exit 1
fi

RUN_GROUP=$(id -gn "${RUN_USER}")
RUN_HOME=$(getent passwd "${RUN_USER}" | cut -d: -f6)
RUNTIME_DIR=$(dirname "${SETTINGS_PATH}")
SOURCE_DIR=$(readlink -f "${PACKAGE_DIR}")
TARGET_DIR=$(readlink -m "${INSTALL_DIR}")
ENV_FILE="${INSTALL_DIR}/power_control_web.env"
SETTINGS_TEMPLATE="${INSTALL_DIR}/settings.json"

echo "== AlphaBrain 宿主机 H5 一键部署 =="
echo "源目录: ${SOURCE_DIR}"
echo "安装目录: ${TARGET_DIR}"
echo "运行用户: ${RUN_USER}"
echo "服务名: ${SERVICE_NAME}"
echo "监听地址: ${HOST}:${PORT}"
echo "配置文件: ${SETTINGS_PATH}"

mkdir -p "${INSTALL_DIR}" "${LOG_DIR}" "${RUNTIME_DIR}"

ENV_BACKUP=""
if [ -f "${ENV_FILE}" ] && [ "${SOURCE_DIR}" != "${TARGET_DIR}" ]; then
  ENV_BACKUP=$(mktemp)
  cp "${ENV_FILE}" "${ENV_BACKUP}"
fi

if [ "${SOURCE_DIR}" != "${TARGET_DIR}" ]; then
  rsync -a --delete \
    --exclude ".git/" \
    --exclude "__pycache__/" \
    --exclude "*.pyc" \
    --exclude "logs/" \
    --exclude "runtime/" \
    --exclude "*.zip" \
    "${SOURCE_DIR}/" "${TARGET_DIR}/"
else
  echo "安装目录与源目录一致，跳过文件同步。"
fi

if [ -n "${ENV_BACKUP}" ]; then
  cp "${ENV_BACKUP}" "${ENV_FILE}"
  rm -f "${ENV_BACKUP}"
fi

mkdir -p "${LOG_DIR}" "${RUNTIME_DIR}"
touch "${LOG_DIR}/host_lan_web.log" "${LOG_DIR}/control_events.jsonl"

if [ ! -f "${SETTINGS_PATH}" ] && [ -f "${SETTINGS_TEMPLATE}" ]; then
  cp "${SETTINGS_TEMPLATE}" "${SETTINGS_PATH}"
fi

chown -R "${RUN_USER}:${RUN_GROUP}" "${INSTALL_DIR}"

cat > "${SERVICE_PATH}" <<EOF
[Unit]
Description=AlphaBrain Host Power Web
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=${RUN_USER}
Group=${RUN_GROUP}
WorkingDirectory=${INSTALL_DIR}
Environment=HOME=${RUN_HOME}
Environment=PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
Environment=ALPHABRAIN_POWER_WEB_HOST=${HOST}
Environment=ALPHABRAIN_POWER_WEB_PORT=${PORT}
Environment=ALPHABRAIN_POWER_WEB_LOG_DIR=${LOG_DIR}
Environment=ALPHABRAIN_POWER_WEB_SETTINGS_PATH=${SETTINGS_PATH}
ExecStart=/bin/bash -lc 'cd ${INSTALL_DIR}; set -a; if [ -f ./power_control_web.env ]; then source ./power_control_web.env; fi; set +a; exec ${PYTHON_BIN} ./host_web_api.py'
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable "${SERVICE_NAME}.service"
systemctl restart "${SERVICE_NAME}.service"

echo
echo "部署完成。"
echo "服务状态: systemctl status ${SERVICE_NAME}.service"
echo "实时日志: journalctl -u ${SERVICE_NAME}.service -f"
echo "本机访问: http://127.0.0.1:${PORT}/"
echo "局域网访问: http://<宿主机IP>:${PORT}/"
