#!/bin/sh
# Fabrique dist/bernemu_<version>_all.deb
set -e
cd "$(dirname "$0")/.."
V=$(sed -n 's/__version__ = "\(.*\)"/\1/p' bernemu/__init__.py)
R=$(mktemp -d); trap 'rm -rf "$R"' EXIT
chmod 755 "$R"
mkdir -p "$R/DEBIAN" "$R/usr/bin" "$R/usr/share/bernemu" "$R/usr/share/applications" \
  "$R/usr/share/icons/hicolor/scalable/apps" "$R/usr/share/doc/bernemu" dist
cp -r bernemu "$R/usr/share/bernemu/"
find "$R" -name __pycache__ -prune -exec rm -rf {} +
cp bernemu/data/bernemu.svg "$R/usr/share/icons/hicolor/scalable/apps/"
cp README.md "$R/usr/share/doc/bernemu/"
cat > "$R/usr/share/doc/bernemu/copyright" <<'S'
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: BernEMU

Files: *
Copyright: 2026 les auteurs de BernEMU
License: GPL-3+
 Le texte complet se trouve dans /usr/share/common-licenses/GPL-3.

Files: usr/share/bernemu/bernemu/data/gamecontrollerdb.txt
Copyright: les auteurs de SDL_GameControllerDB
License: Zlib
 Le texte complet se trouve dans gamecontrollerdb.LICENSE, à côté du fichier.
S
cat > "$R/usr/bin/bernemu" <<'S'
#!/bin/sh
export PYTHONPATH=/usr/share/bernemu PYTHONDONTWRITEBYTECODE=1
exec /usr/bin/python3 -m bernemu "$@"
S
cat > "$R/usr/share/applications/bernemu.desktop" <<'S'
[Desktop Entry]
Type=Application
Name=BernEMU
Comment=Installe les émulateurs, range tes jeux et joue
Exec=bernemu
Icon=bernemu
Categories=Game;Emulator;
Terminal=false
S
cat > "$R/DEBIAN/control" <<S
Package: bernemu
Version: $V
Architecture: all
Maintainer: BernEMU <noreply@bernemu.invalid>
Section: games
Priority: optional
Depends: python3 (>= 3.11), python3-pyside6.qtcore, python3-pyside6.qtgui, python3-pyside6.qtqml, python3-pyside6.qtquick, qml6-module-qtquick, qml6-module-qtquick-controls, qml6-module-qtquick-dialogs, qml6-module-qtquick-layouts, qml6-module-qtquick-templates, qml6-module-qtquick-window, qml6-module-qt-labs-folderlistmodel
Recommends: retroarch, libretro-nestopia, pkexec
Description: gestionnaire d'émulateurs simple et en français
 BernEMU installe les émulateurs depuis les dépôts Debian, reconnaît les ROMs
 d'un dossier et lance les jeux.
S
find "$R" -type d -exec chmod 755 {} +; find "$R" -type f -exec chmod 644 {} +
chmod 755 "$R/usr/bin/bernemu"
dpkg-deb --root-owner-group --build "$R" "dist/bernemu_${V}_all.deb"
