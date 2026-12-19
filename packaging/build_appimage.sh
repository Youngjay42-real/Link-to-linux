#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION="${VERSION:-$(sed -n 's/^__version__ = "\([^"]*\)"$/\1/p' "$ROOT/desktop/src/linktolinux/__init__.py")}"
ARCH="${APPIMAGE_ARCH:-x86_64}"
OUT="$ROOT/dist"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
APPDIR="$WORK/LinkToLinux.AppDir"
TOOL="${APPIMAGETOOL:-}"

mkdir -p "$APPDIR/usr/lib/linktolinux" \
    "$APPDIR/usr/share/applications" \
    "$APPDIR/usr/share/icons/hicolor/256x256/apps" \
    "$APPDIR/usr/share/icons/hicolor/scalable/apps"

cp -a "$ROOT/desktop/src/linktolinux" "$APPDIR/usr/lib/linktolinux/"
find "$APPDIR/usr/lib/linktolinux" -type d -name __pycache__ -prune -exec rm -rf {} +
install -m 0644 "$ROOT/desktop/data/linktolinux.svg" \
    "$APPDIR/usr/share/icons/hicolor/scalable/apps/linktolinux.svg"
install -m 0644 "$ROOT/desktop/data/linktolinux.svg" "$APPDIR/linktolinux.svg"

if command -v magick >/dev/null; then
    magick -background none "$ROOT/desktop/data/linktolinux.svg" -resize 256x256 "$APPDIR/linktolinux.png"
elif command -v convert >/dev/null; then
    convert -background none "$ROOT/desktop/data/linktolinux.svg" -resize 256x256 "$APPDIR/linktolinux.png"
else
    echo "ImageMagick is required to build the AppImage icon." >&2
    exit 1
fi
install -m 0644 "$APPDIR/linktolinux.png" \
    "$APPDIR/usr/share/icons/hicolor/256x256/apps/linktolinux.png"
install -m 0644 "$APPDIR/linktolinux.png" "$APPDIR/.DirIcon"

cat > "$APPDIR/io.github.linktolinux.LinkToLinux.desktop" <<'EOF'
[Desktop Entry]
Version=1.0
Name=Link to Linux
Comment=Connect your Android phone to your Linux desktop
Exec=linktolinux
TryExec=linktolinux
Icon=linktolinux
Type=Application
Terminal=false
StartupNotify=true
Categories=Network;Utility;
EOF
install -m 0644 "$APPDIR/io.github.linktolinux.LinkToLinux.desktop" \
    "$APPDIR/usr/share/applications/io.github.linktolinux.LinkToLinux.desktop"

cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
export PYTHONPATH="$HERE/usr/lib/linktolinux${PYTHONPATH:+:$PYTHONPATH}"
if ! /usr/bin/python3 -c 'import gi, segno, packaging; gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")' >/dev/null 2>&1; then
    message="Link to Linux needs Python 3, GTK 4, libadwaita, PyGObject, Segno, and Python Packaging from this Linux system."
    if command -v zenity >/dev/null; then
        zenity --error --title="Link to Linux" --text="$message" || true
    elif command -v kdialog >/dev/null; then
        kdialog --error "$message" || true
    fi
    echo "$message" >&2
    exit 1
fi
exec /usr/bin/python3 -m linktolinux.main "$@"
EOF
chmod 0755 "$APPDIR/AppRun"

if [[ -z "$TOOL" ]]; then
    if command -v appimagetool >/dev/null; then
        TOOL="$(command -v appimagetool)"
    else
        TOOL="$WORK/appimagetool"
        curl -fsSL -o "$TOOL" \
            "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-${ARCH}.AppImage"
        chmod 0755 "$TOOL"
    fi
fi

mkdir -p "$OUT"
ARCH="$ARCH" "$TOOL" --appimage-extract-and-run "$APPDIR" \
    "$OUT/LinkToLinux-${VERSION}-${ARCH}.AppImage"
chmod 0755 "$OUT/LinkToLinux-${VERSION}-${ARCH}.AppImage"
echo "Built $OUT/LinkToLinux-${VERSION}-${ARCH}.AppImage"
