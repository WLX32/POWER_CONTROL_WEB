#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
PROJECT_ROOT=$(cd "${SCRIPT_DIR}/.." && pwd)

PKG_NAME="${ALPHABRAIN_POWER_WEB_PACKAGE_NAME:-alphabrain-power-web}"
DEFAULT_VERSION="$(tr -d '[:space:]' < "${PROJECT_ROOT}/VERSION" 2>/dev/null || true)"
VERSION="${ALPHABRAIN_POWER_WEB_PACKAGE_VERSION:-${DEFAULT_VERSION:-0.0.0}}"
ARCH="${ALPHABRAIN_POWER_WEB_PACKAGE_ARCH:-$(dpkg --print-architecture)}"
SERVICE_NAME="${ALPHABRAIN_POWER_WEB_SERVICE_NAME:-alphabrain-power-web}"
INSTALL_DIR="${ALPHABRAIN_POWER_WEB_INSTALL_DIR:-/opt/alphabrain/power_control_web}"
RUN_USER="${ALPHABRAIN_POWER_WEB_RUN_USER:-robot}"
HOST="${ALPHABRAIN_POWER_WEB_HOST:-0.0.0.0}"
PORT="${ALPHABRAIN_POWER_WEB_PORT:-18083}"
BUILD_ROOT="${ALPHABRAIN_POWER_WEB_BUILD_ROOT:-/tmp/${PKG_NAME}_${VERSION}_${ARCH}}"
OUTPUT_DIR="${ALPHABRAIN_POWER_WEB_OUTPUT_DIR:-${PROJECT_ROOT}/dist}"
WHEELHOUSE_SOURCE="${ALPHABRAIN_POWER_WEB_WHEELHOUSE:-${PROJECT_ROOT}/vendor/wheels}"

require_command() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "缺少命令：$1" >&2
    exit 1
  fi
}

require_command dpkg-deb
require_command dpkg
require_command python3
require_command rsync

if [ ! -f "${PROJECT_ROOT}/requirements.txt" ]; then
  echo "缺少 requirements.txt：${PROJECT_ROOT}/requirements.txt" >&2
  exit 1
fi

RUN_GROUP="${ALPHABRAIN_POWER_WEB_RUN_GROUP:-${RUN_USER}}"
RUN_HOME="${ALPHABRAIN_POWER_WEB_RUN_HOME:-/home/data/${RUN_USER}}"
PKG_ROOT="${BUILD_ROOT}/pkgroot"
PKG_INSTALL_DIR="${PKG_ROOT}${INSTALL_DIR}"
SERVICE_PATH="${PKG_ROOT}/lib/systemd/system/${SERVICE_NAME}.service"
DEBIAN_DIR="${PKG_ROOT}/DEBIAN"
WHEELHOUSE_TARGET="${PKG_INSTALL_DIR}/vendor/wheels"
DEB_PATH="${OUTPUT_DIR}/${PKG_NAME}_${VERSION}_${ARCH}.deb"

rm -rf "${BUILD_ROOT}"
mkdir -p "${PKG_INSTALL_DIR}" "${WHEELHOUSE_TARGET}" "$(dirname "${SERVICE_PATH}")" "${DEBIAN_DIR}" "${OUTPUT_DIR}"

rsync -a "${PROJECT_ROOT}/" "${PKG_INSTALL_DIR}/" \
  --exclude ".git/" \
  --exclude ".agents/" \
  --exclude ".codex/" \
  --exclude ".venv/" \
  --exclude "__pycache__/" \
  --exclude "*.pyc" \
  --exclude "logs/" \
  --exclude "runtime/" \
  --exclude "dist/" \
  --exclude "vendor/wheels/" \
  --exclude "controller copy.py" \
  --exclude "*.deb"

if [ -d "${WHEELHOUSE_SOURCE}" ] && find "${WHEELHOUSE_SOURCE}" -type f -name '*.whl' | grep -q .; then
  rsync -a "${WHEELHOUSE_SOURCE}/" "${WHEELHOUSE_TARGET}/"
else
  echo "未发现本地 wheelhouse，开始下载 Python 依赖到包内 vendor/wheels ..."
  python3 -m pip download -r "${PROJECT_ROOT}/requirements.txt" -d "${WHEELHOUSE_TARGET}"
fi

sed \
  -e "s|@RUN_USER@|${RUN_USER}|g" \
  -e "s|@RUN_GROUP@|${RUN_GROUP}|g" \
  -e "s|@RUN_HOME@|${RUN_HOME}|g" \
  -e "s|@INSTALL_DIR@|${INSTALL_DIR}|g" \
  -e "s|@HOST@|${HOST}|g" \
  -e "s|@PORT@|${PORT}|g" \
  "${SCRIPT_DIR}/templates/alphabrain-power-web.service.in" > "${SERVICE_PATH}"

cat > "${DEBIAN_DIR}/control" <<EOF
Package: ${PKG_NAME}
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: ${ARCH}
Maintainer: AlphaBrain <robot@local>
Depends: python3, python3-venv, python3-pip, bash, systemd, rsync, curl, x11-xserver-utils, pulseaudio-utils
Description: AlphaBrain host H5 power control web console
 Web console for controlling AlphaBrain robot host services and business container.
EOF

cat > "${DEBIAN_DIR}/conffiles" <<EOF
${INSTALL_DIR}/power_control_web.env
EOF

cat > "${DEBIAN_DIR}/postinst" <<EOF
#!/usr/bin/env bash
set -e

INSTALL_DIR="${INSTALL_DIR}"
RUN_USER="${RUN_USER}"
RUN_GROUP="${RUN_GROUP}"
SERVICE_NAME="${SERVICE_NAME}"

mkdir -p "\${INSTALL_DIR}/logs" "\${INSTALL_DIR}/runtime"

python3 -m venv "\${INSTALL_DIR}/.venv"
"\${INSTALL_DIR}/.venv/bin/python" -m pip install --no-index \\
  --find-links "\${INSTALL_DIR}/vendor/wheels" \\
  -r "\${INSTALL_DIR}/requirements.txt"

if id "\${RUN_USER}" >/dev/null 2>&1; then
  chown -R "\${RUN_USER}:\${RUN_GROUP}" "\${INSTALL_DIR}"
fi

systemctl daemon-reload
systemctl enable "\${SERVICE_NAME}.service"
systemctl restart "\${SERVICE_NAME}.service" || true
EOF

cat > "${DEBIAN_DIR}/prerm" <<EOF
#!/usr/bin/env bash
set -e

SERVICE_NAME="${SERVICE_NAME}"

if [ "\${1:-}" = "remove" ]; then
  systemctl stop "\${SERVICE_NAME}.service" || true
  systemctl disable "\${SERVICE_NAME}.service" || true
fi
EOF

cat > "${DEBIAN_DIR}/postrm" <<'EOF'
#!/usr/bin/env bash
set -e

systemctl daemon-reload || true
EOF

find "${PKG_ROOT}" -type d -exec chmod 755 {} +
find "${PKG_ROOT}" -type f -exec chmod 644 {} +
for script in install_systemd_service.sh launch_host_lan_web.sh packaging/build_deb.sh; do
  if [ -f "${PKG_INSTALL_DIR}/${script}" ]; then
    chmod 755 "${PKG_INSTALL_DIR}/${script}"
  fi
done
chmod 755 "${DEBIAN_DIR}/postinst" "${DEBIAN_DIR}/prerm" "${DEBIAN_DIR}/postrm"
chmod 644 "${DEBIAN_DIR}/control" "${DEBIAN_DIR}/conffiles" "${SERVICE_PATH}"

dpkg-deb --root-owner-group --build "${PKG_ROOT}" "${DEB_PATH}"

echo "生成完成：${DEB_PATH}"
