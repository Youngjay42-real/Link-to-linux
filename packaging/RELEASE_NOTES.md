# Link to Linux 1.1.3

## Fixes

- The desktop can send files while the phone stays connected. Choose files stays available after pairing, and files selected through the desktop portal are used when they have a local path.
- The phone's live keyboard accepts autocorrect and autocomplete. Pressing Enter sends Enter to the desktop and clears the text.
- File transfers support up to 2 GB, with progress and a SHA-256 check on both devices.

## Beta

- Screen sharing is in beta. Turn it on from the desktop Screen page, then start it from More → Screen on the phone and accept Android's capture prompt. The desktop shows a JPEG preview over the existing secure connection. It is not final video quality, it is not recorded, and it can be stopped from either device.

## Install

- Debian and Ubuntu: install the `.deb` package.
- Fedora: install the `.rpm` package with `dnf`.
- Arch, Manjaro, EndeavourOS, and other distributions: extract the portable archive and run `./install.sh`. It installs the distro's GTK packages and adds Link to Linux to the applications menu.

Update checks from 1.1.2 are unchanged. The app does not install or run downloaded files automatically. Draft and prerelease releases are not offered.

Link to Linux is an independent project inspired by Microsoft Link to Windows. It is not affiliated with Microsoft.
