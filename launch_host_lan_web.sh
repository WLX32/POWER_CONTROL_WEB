#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ENV_FILE="${ALPHABRAIN_POWER_WEB_ENV_FILE:-${SCRIPT_DIR}/power_control_web.env}"

if [ -f "${ENV_FILE}" ]; then
  # shellcheck disable=SC1090
  source "${ENV_FILE}"
fi

HOST="${ALPHABRAIN_POWER_WEB_HOST:-0.0.0.0}"
PORT="${ALPHABRAIN_POWER_WEB_PORT:-18083}"
TOKEN="${ALPHABRAIN_POWER_WEB_TOKEN:-}"
LOG_DIR="${ALPHABRAIN_POWER_WEB_LOG_DIR:-${SCRIPT_DIR}/logs}"
LOG_FILE="${LOG_DIR}/host_lan_web.log"

export PATH="${PATH:-/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin}"

mkdir -p "${LOG_DIR}"
cd "${SCRIPT_DIR}"

curl_status() {
  if [ -n "${TOKEN}" ]; then
    curl -fsS -H "Authorization: Bearer ${TOKEN}" "http://127.0.0.1:${PORT}/api/status" >/dev/null 2>&1
  else
    curl -fsS "http://127.0.0.1:${PORT}/api/status" >/dev/null 2>&1
  fi
}

if curl_status; then
  echo "AlphaBrain 宿主机 H5/API 已在运行：http://127.0.0.1:${PORT}/"
  exit 0
fi

if command -v setsid >/dev/null 2>&1; then
  nohup setsid python host_web_api.py >> "${LOG_FILE}" 2>&1 < /dev/null &
else
  nohup python host_web_api.py >> "${LOG_FILE}" 2>&1 < /dev/null &
fi

for _ in $(seq 1 40); do
  if curl_status; then
    break
  fi
  sleep 0.25
done

echo "AlphaBrain 宿主机 H5/API 已启动"
echo "本机访问：http://127.0.0.1:${PORT}/"
echo "局域网访问：http://<宿主机IP>:${PORT}/"
echo "监听地址：${HOST}:${PORT}"
echo "日志文件：${LOG_FILE}"
