<p align="center">
  <img src="assets/linktolinux.svg" width="112" alt="Link to Linux app icon">
</p>

<h1 align="center">Link to Linux</h1>

<p align="center"><strong>Connect your Android phone and Linux desktop.</strong></p>

<p align="center"><a href="https://youngjay42-real.github.io/Link-to-linux/">Project website</a></p>

<p align="center">
  <a href="https://github.com/Youngjay42-real/Link-to-linux/releases">
    <img alt="GitHub release downloads" height="44" src="https://img.shields.io/github/downloads/Youngjay42-real/Link-to-linux/total?label=downloads&color=2ea44f&style=for-the-badge">
  </a>
</p>

Link to Linux is an Android companion and GTK desktop app for sharing selected phone features with a Linux computer over a local network. The project is built by **Young Jay** at **YoungTechsperts** and is inspired by Microsoft Link to Windows. It is an independent project and is not affiliated with Microsoft.

## Features

- Pair devices over Wi-Fi, Ethernet, or a direct USB-tethered cable by scanning a QR code or entering the desktop details.
- Reconnect to trusted devices and manage saved devices.
- Phone overview with battery, Wi-Fi, cellular, Bluetooth, and storage telemetry.
- Launch your phone's installed apps from the desktop's Apps launchpad, with search and icons.
- Link Display shares screens over the paired connection. Extend this Linux desktop onto the phone as an extra monitor on GNOME Wayland, mirror either screen, or control this desktop from the phone. The phone can also open in a movable desktop window, with optional app audio and opt-in control. On Android 14 and newer you can share a single app. KDE Wayland cannot add a virtual monitor. X11 can extend only when a virtual output is already available.
- Send files of any practical size between Android and Linux, limited by available storage and platform file accounting, with progress and a SHA-256 check. The phone tells you when a laptop file needs to be saved. Browse authorized phone photos from the desktop in a grid or a list, search by filename, and jump to Camera, Screenshots, or Downloads.
- Control supported Android media sessions from the desktop, including track details and playback controls.
- Opt in to notification forwarding and text clipboard sharing. Mute individual noisy phone apps on the desktop without turning off all notification forwarding.

Some features require Android permissions and an active connection. This release does not request Android notification access or accessibility control, because Play Protect blocks sideloaded apps that declare those services. Notification forwarding, media controls, and desktop control of the phone are off.
Remote input lets an Android phone act as a touchpad and live text keyboard after you enable it on the desktop. Move with one finger, tap to click, scroll vertically or horizontally with two fingers, and tap with two fingers for a right-click. The keyboard uses the phone's autocorrect and autocomplete, and Enter sends the key and clears the field. Enter full-screen remote mode to expand the touchpad and hide app navigation; use **Exit full screen** or Android Back to return to other functions. Screen sharing opens a movable, resizable phone window on the desktop once you allow it there and accept Android's capture prompt. On Android 14 and newer, choose **Single app** in that prompt to send only one app and keep using the phone for something else; older versions can only mirror the whole screen. Launching an app from the desktop asks the phone to open it and starts a share so it appears in a window on the desktop; accept Android's prompt, and on Android 14+ choose **Single app** so the phone stays free. App audio can follow the screen when the phone's audio capture and the app allow it. The window is interactive only after you enable the Link to Linux accessibility service in Android settings and turn on **Allow desktop control** in the phone's Display page; tap, swipe, scroll, right-click for Back, and type from there. Android's single-app sharing may not route those gestures, so whole-screen sharing is the reliable choice for control. Android apps keep running on the phone and are shown in this window, not as native Linux windows. Apps launch from the desktop through the paired phone; on Android 10+ a background launch may appear as a tap-to-open notification. File transfers on Android show progress, speed, and remaining time, with human-readable file sizes. On Wayland, remote input requires `ydotool`, its user service, and distribution-specific `/dev/uinput` access.

## Screenshots

### Desktop

![Link to Linux desktop home](screenshots/desktop-home.png)

![Link to Linux devices page](screenshots/desktop-devices.png)

![Link to Linux screen sharing, currently in beta](screenshots/desktop-screen.png)

### Phone

![Link to Linux phone Home page](screenshots/android-home.png)

![Link to Linux phone Devices page](screenshots/android-devices.png)

![Link to Linux phone More page](screenshots/android-more.png)

## Downloads

Download the current APK and Linux packages from [GitHub Releases](https://github.com/Youngjay42-real/Link-to-linux/releases/latest).

| Platform | Download |
| --- | --- |
| Android | [APK](https://github.com/Youngjay42-real/Link-to-linux/releases/latest/download/LinkToLinux-Android.apk) |
| Debian or Ubuntu | [`.deb`](https://github.com/Youngjay42-real/Link-to-linux/releases/latest/download/linktolinux_1.3.1_all.deb) |
| Fedora | [`.rpm`](https://github.com/Youngjay42-real/Link-to-linux/releases/latest/download/linktolinux-1.3.1-1.noarch.rpm) |
| Arch and other Linux distributions | [Portable archive](https://github.com/Youngjay42-real/Link-to-linux/releases/latest/download/LinkToLinux-1.3.1-Linux.tar.gz) |
| AppImage | [AppImage](https://github.com/Youngjay42-real/Link-to-linux/releases/latest/download/LinkToLinux-1.3.1-x86_64.AppImage) |

To receive notifications for future releases, open the repository on GitHub and select **Watch → Custom → Releases**.

Link to Linux also checks for published stable updates at startup and periodically while running. See [the update-check documentation](docs/update-checking.md) for platform-specific download behavior, testing, and release steps.

## Install

Debian or Ubuntu:

```bash
sudo apt install ./linktolinux_1.3.1_all.deb
```

Fedora:

```bash
sudo dnf install ./linktolinux-1.3.1-1.noarch.rpm
```

Arch, Manjaro, EndeavourOS, and other distributions extract the portable archive and run its installer. The script installs that distro's GTK packages, then adds Link to Linux to the applications menu:

```bash
tar -xzf LinkToLinux-1.3.1-Linux.tar.gz
cd LinkToLinux-1.3.1-Linux
./install.sh
```

AppImage:

```bash
chmod +x LinkToLinux-1.3.1-x86_64.AppImage
./LinkToLinux-1.3.1-x86_64.AppImage
```

The AppImage uses the system Python 3, GTK 4, and libadwaita packages.

Install `LinkToLinux-Android.apk` on the phone. The APK is signed outside Google Play, so Android may ask you to allow the install. Turn Play Protect back on afterward if you had to pause it.

## Setup for development

### Linux desktop

On Ubuntu or Debian, install the GTK runtime and Python development tools:

```bash
sudo apt update
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 python3-venv python3-dev
```

Create an environment that can use the system GTK bindings, install the desktop app, and launch it:

```bash
python3 -m venv --system-site-packages desktop/.venv
source desktop/.venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ./desktop
linktolinux
```

To add a launcher to the desktop Applications menu, run `packaging/install_desktop.sh` after installing the system packages above.

### Android app

Install Android Studio and Android SDK Platform 35, then open the `android/` directory. A debug build can be created with:

```bash
cd android
./gradlew testReleaseUnitTest assembleRelease
```

The signed APK is written to `android/app/build/outputs/apk/release/app-release.apk`. Link to Linux does not produce or distribute debug APKs.

To create a signed release build, make a signing key and local configuration. Keep both files private; they are excluded from Git.

```bash
keytool -genkeypair -v -keystore android/linktolinux-release.jks \
  -alias linktolinux -keyalg RSA -keysize 2048 -validity 10000
cp android/signing.properties.example android/signing.properties
```

Set the passwords in `android/signing.properties`, then build from the `android/` directory:

```bash
./gradlew assembleRelease
```

The signed APK is written to `android/app/build/outputs/apk/release/app-release.apk`. Keep a secure backup of the signing key: future APKs must use the same key to update existing installations.

## Pairing and permissions

Start pairing on the desktop, select the connection address, then scan its QR code in the Android app. For a wired phone-to-PC link, connect the USB cable and enable **USB tethering** in Android before starting pairing, then choose **USB / wired** on the desktop. You can also use Wi-Fi or Ethernet as long as both devices can reach each other on the same trusted local network. Android permissions are requested by the feature that needs them. Media control and notification forwarding require Link to Linux to be enabled in Android's **Notification access** settings.

## Project layout

- `android/` — Android app built with Kotlin and Jetpack Compose.
- `desktop/` — Python GTK4/libadwaita desktop app.
- `protocol/` — protocol notes and message validation.
- `docs/` — architecture, installation, protocol, and security notes.
- `packaging/` — Linux package and portable archive build scripts.

## About

Built by **Young Jay** at **YoungTechsperts**. [GitHub profile](https://github.com/Youngjay42-real) · [More projects](https://youngai.site) · [Discord community](https://discord.gg/sMC9cV9nfU)

## License

MIT. See [LICENSE](LICENSE).
