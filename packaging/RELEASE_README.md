<p align="center">
  <img src="./assets/linktolinux.svg" alt="Link to Linux desktop app icon" width="112">
</p>

<h1 align="center">Link to Linux</h1>

<p align="center"><strong>Your Android phone, connected to your Linux desktop.</strong></p>

Link to Linux is an independent phone companion for Linux, inspired by the convenience of Microsoft Link to Windows. Pair over your local network to share files, browse phone photos, view device status, and opt in to text clipboard sharing.

## Screenshots

### Desktop

![Link to Linux desktop home screen](./screenshots/desktop-home.png)

![Link to Linux devices page](./screenshots/desktop-devices.png)

![Link to Linux screen sharing, currently in beta](./screenshots/desktop-screen.png)

## Releases

### 1.3.1 · Current release

Adds multi-file send, a cancel button for a transfer in progress, and an AppImage. The desktop window opens on Debian 12 and Debian 13. The phone APK no longer declares the services that made Play Protect block the sideloaded install. See the [1.3.1 changelog](./CHANGELOG.md).

Visit [GitHub Releases](https://github.com/Youngjay42-real/Link-to-linux/releases) for downloads and release history. To get notified when an update is published, choose **Watch → Custom → Releases** on the repository page.

| Download | Package |
| --- | --- |
| [Android APK](https://github.com/Youngjay42-real/Link-to-linux/releases/latest/download/LinkToLinux-Android.apk) | Android |
| [Debian/Ubuntu](https://github.com/Youngjay42-real/Link-to-linux/releases/latest/download/linktolinux_1.3.1_all.deb) | `.deb` |
| [Fedora](https://github.com/Youngjay42-real/Link-to-linux/releases/latest/download/linktolinux-1.3.1-1.noarch.rpm) | `.rpm` |
| [Arch and other Linux distributions](https://github.com/Youngjay42-real/Link-to-linux/releases/latest/download/LinkToLinux-1.3.1-Linux.tar.gz) | `.tar.gz` |
| [AppImage](https://github.com/Youngjay42-real/Link-to-linux/releases/latest/download/LinkToLinux-1.3.1-x86_64.AppImage) | `.AppImage` |
| [Source archive](https://github.com/Youngjay42-real/Link-to-linux/releases/latest/download/LinkToLinux-1.3.1-source.tar.gz) | `.tar.gz` |

This release does not request Android notification access or accessibility control, because Play Protect blocks sideloaded apps that declare those services. Notification forwarding, media controls, and desktop control of the phone are off. Screen sharing stays off until it is enabled.

## Install

Debian or Ubuntu:

```bash
sudo apt install ./linktolinux_1.3.1_all.deb
```

Fedora:

```bash
sudo dnf install ./linktolinux-1.3.1-1.noarch.rpm
```

Arch, Manjaro, EndeavourOS, and other distributions:

```bash
tar -xzf LinkToLinux-1.3.1-Linux.tar.gz
cd LinkToLinux-1.3.1-Linux
./install.sh
```

`install.sh` installs the distribution's GTK, libadwaita, and Python packages, then adds Link to Linux to the applications menu for the current user.

Install `LinkToLinux-Android.apk` on Android. Because the APK is distributed outside Google Play, Play Protect may still ask you to confirm the install. Only install it if you trust that it came from this project's release page; if Android requires turning off app scanning, turn Play Protect back on immediately afterward. This APK does not declare notification access or accessibility control. See [Google Play Protect help](https://support.google.com/googleplay/answer/2812853).

## Pairing

Connect both devices to the same local network. Start pairing from **Devices & pairing** on the desktop, then scan the desktop QR code with Link to Linux on Android.

## About

Built by **Young Jay** at **YoungTechsperts**. [GitHub profile](https://github.com/Youngjay42-real) · [More projects](https://youngai.site) · [Join the Discord community](https://discord.gg/sMC9cV9nfU)

Link to Linux is an independent project and is not affiliated with Microsoft. Licensed under the MIT License.
