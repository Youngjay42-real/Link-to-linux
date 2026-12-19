#!/usr/bin/env bash
# Install Link to Linux for the current user and the distro's GTK packages.
# Works from a git checkout or from the extracted portable Linux archive.
set -euo pipefail

here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ -d "$here/usr/lib/linktolinux/linktolinux" ]]; then
    source_package="$here/usr/lib/linktolinux/linktolinux"
    source_icon="$here/usr/share/icons/hicolor/scalable/apps/io.github.linktolinux.LinkToLinux.svg"
elif [[ -d "$here/../desktop/src/linktolinux" ]]; then
    source_package="$here/../desktop/src/linktolinux"
    source_icon="$here/../desktop/data/linktolinux.svg"
else
    echo "Run install.sh from the extracted Link to Linux archive or from the packaging directory." >&2
    exit 1
fi

if [[ -r /etc/os-release ]]; then
    # shellcheck disable=SC1091
    . /etc/os-release
fi
identity="${ID:-} ${ID_LIKE:-}"

if [[ "$identity" == *debian* || "$identity" == *ubuntu* || "$identity" == *linuxmint* || "$identity" == *pop* ]]; then
    sudo apt-get update
    sudo apt-get install -y python3 python3-gi python3-pil python3-segno python3-packaging gir1.2-gtk-4.0 gir1.2-adw-1 adwaita-icon-theme openssl
elif [[ "$identity" == *fedora* || "$identity" == *rhel* || "$identity" == *centos* || "$identity" == *nobara* ]]; then
    sudo dnf install -y python3 python3-gobject python3-pillow python3-segno python3-packaging gtk4 libadwaita adwaita-icon-theme gstreamer1-plugin-pipewire gstreamer1-plugins-good openssl
elif [[ "$identity" == *arch* ]]; then
    sudo pacman -S --needed --noconfirm python python-gobject python-pillow python-segno python-packaging gtk4 libadwaita adwaita-icon-theme gst-plugin-pipewire gst-plugins-good openssl
else
    echo "Install Python 3.11 or newer, PyGObject, Pillow, Segno, python-packaging, GTK 4, libadwaita, and OpenSSL with your package manager, then run this script again." >&2
    exit 1
fi

if ! /usr/bin/python3 -c 'import gi, segno, packaging; gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")' >/dev/null 2>&1; then
    echo "The desktop libraries are still missing. Install the packages named above, then run install.sh again." >&2
    exit 1
fi

lib_dir="${HOME}/.local/lib/linktolinux"
bin_dir="${HOME}/.local/bin"
apps_dir="${HOME}/.local/share/applications"
icon_dir="${HOME}/.local/share/icons/hicolor/scalable/apps"
mkdir -p "$lib_dir" "$bin_dir" "$apps_dir" "$icon_dir"
rm -rf "$lib_dir/linktolinux"
cp -a "$source_package" "$lib_dir/linktolinux"
find "$lib_dir" -type d -name __pycache__ -prune -exec rm -rf {} +
install -m 0644 "$source_icon" "$icon_dir/io.github.linktolinux.LinkToLinux.svg"

cat > "$bin_dir/linktolinux" <<EOF
#!/bin/sh
export PYTHONPATH="$lib_dir\${PYTHONPATH:+:\$PYTHONPATH}"
exec /usr/bin/python3 -m linktolinux.main "\$@"
EOF
chmod 0755 "$bin_dir/linktolinux"

cat > "$apps_dir/io.github.linktolinux.LinkToLinux.desktop" <<EOF
[Desktop Entry]
Version=1.0
Name=Link to Linux
Comment=Connect your Android phone to your Linux desktop
Exec=$bin_dir/linktolinux
TryExec=$bin_dir/linktolinux
Icon=$icon_dir/io.github.linktolinux.LinkToLinux.svg
Type=Application
Terminal=false
StartupNotify=true
Categories=Network;Utility;
EOF

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$apps_dir" >/dev/null || true
fi

echo "Link to Linux is installed. Open it from the applications menu, or run: $bin_dir/linktolinux"
echo "If the command is not found, log out and back in, or add ~/.local/bin to PATH."
