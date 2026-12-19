#!/usr/bin/env bash
set -e

PKG_NAME="note-lite"
VERSION="1.0.0"
BUILD_DIR="pkg"

rm -rf "${BUILD_DIR}"
mkdir -p "${BUILD_DIR}/DEBIAN"
mkdir -p "${BUILD_DIR}/opt/${PKG_NAME}"
mkdir -p "${BUILD_DIR}/usr/local/bin"
mkdir -p "${BUILD_DIR}/etc/systemd/system"

cp note_lite.py index.html "${BUILD_DIR}/opt/${PKG_NAME}/"

cat <<CONTROL > "${BUILD_DIR}/DEBIAN/control"
Package: ${PKG_NAME}
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: all
Depends: python3 (>= 3.8)
Maintainer: Local Admin <admin@localhost>
Description: Lightweight local note-taking app on Python and SQLite
 Web-based Markdown note app running on port 8181.
CONTROL

cat <<BIN > "${BUILD_DIR}/usr/local/bin/${PKG_NAME}"
#!/usr/bin/env bash
exec python3 /opt/${PKG_NAME}/note_lite.py "\$@"
BIN
chmod 755 "${BUILD_DIR}/usr/local/bin/${PKG_NAME}"

cat <<SERVICE > "${BUILD_DIR}/etc/systemd/system/${PKG_NAME}.service"
[Unit]
Description=Note Lite Local Notes Server
After=network.target

[Service]
Type=simple
User=${PKG_NAME}
Group=${PKG_NAME}
Environment=NOTE_LITE_DB_PATH=/var/lib/${PKG_NAME}/note_local.db
Environment=NOTE_LITE_HOST=127.0.0.1
Environment=NOTE_LITE_PORT=8181
ExecStart=/usr/bin/python3 /opt/${PKG_NAME}/note_lite.py
Restart=on-failure

[Install]
WantedBy=multi-user.target
SERVICE

cat <<POSTINST > "${BUILD_DIR}/DEBIAN/postinst"
#!/usr/bin/env bash
set -e

if ! id -u ${PKG_NAME} >/dev/null 2>&1; then
    useradd --system --no-create-home --shell /usr/sbin/nologin ${PKG_NAME}
fi

mkdir -p /var/lib/${PKG_NAME}
chown -R ${PKG_NAME}:${PKG_NAME} /var/lib/${PKG_NAME}

systemctl daemon-reload
systemctl enable --now ${PKG_NAME}.service
POSTINST
chmod 755 "${BUILD_DIR}/DEBIAN/postinst"

cat <<PRERM > "${BUILD_DIR}/DEBIAN/prerm"
#!/usr/bin/env bash
set -e
systemctl stop ${PKG_NAME}.service || true
systemctl disable ${PKG_NAME}.service || true
PRERM
chmod 755 "${BUILD_DIR}/DEBIAN/prerm"

dpkg-deb --build --root-owner-group "${BUILD_DIR}" "${PKG_NAME}_${VERSION}_all.deb"
rm -rf "${BUILD_DIR}"
echo "Готово: ${PKG_NAME}_${VERSION}_all.deb"
