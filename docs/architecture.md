# Architecture

Link to Linux is a desktop application and an Android companion connected by a TLS-protected TCP session on the local network. The local link can be Wi-Fi, Ethernet, or Android USB tethering; the desktop enumerates usable interface addresses so the pairing QR can advertise the route the phone can reach.

## Desktop

- `desktop/src/linktolinux/ui/` builds the GTK4/libadwaita interface using the standard navigation split view. Pages cover Home, Devices, Apps, Display, Files, Photos, Notifications, Clipboard, Remote input, Screen, Settings, and About. The phone window is a separate movable, resizable `Gtk.Window` with touch, keyboard, audio, and control controls.
- `application.py` owns desktop settings and feature services.
- `transports/pairing_server.py` handles pairing, trusted-device reconnection, status updates, file transfer, bounded photo search/collection requests, notification delivery, clipboard messages, media controls, the installed-app catalog, remote app launch, and the mirror video/audio and input side channel.
- `services/mirror_video.py` parses typed mirror frames and sends control events; `services/mirror_audio.py` plays captured app audio through `paplay` or `aplay`.
- Desktop settings and trusted-device records are stored under the user's XDG configuration directory.

## Android

- `MainActivity.kt` builds the Jetpack Compose interface (Home, Devices, Remote, Files, and More navigation, with Apps, Display, and Screen alongside the other destinations) and performs QR or manual pairing. `LiveLinkSession.kt` serves encrypted MediaStore photo searches and collection filters requested by the desktop.
- `LinkSessionService.kt` keeps the paired session alive in a foreground service and exchanges status, feature requests, app-catalog pages, remote app-launch commands, and desktop screen requests.
- `InstalledApps.kt` reads launchable apps and builds 96 px PNG icon previews; `ScreenShareService.kt` streams typed JPEG video, optional app-audio frames, and short status frames over a certificate-pinned TLS side channel and reads input events while Android shows a foreground-service notification. On Android 14+ the capture intent uses `MediaProjectionConfig.createConfigForUserChoice()` so the user can share one app.
- `PhoneControlService.kt` is the opt-in accessibility service that applies clamped, rate-limited gestures and text input from the paired desktop. It is inert unless the Android service and the in-app control switch are both on. The desktop can request control, which posts a notification instead of changing the setting by itself.
- `DesktopMirrorScreen` renders the Linux desktop as JPEG frames on the phone. GNOME Wayland captures through Mutter's screen-cast PipeWire stream, which is also how an extended `Meta-*` monitor is created. Other desktops capture with `mss` and Pillow.
- `PhoneNotificationListener.kt` forwards opted-in notifications and reads active media sessions when Android notification access is granted.
- Android preferences store the selected desktop and app settings.

## Session flow

The Android app opens a TLS connection to the desktop on TCP port `44888`. The phone checks the desktop certificate fingerprint before sending the one-time pairing code. After pairing, the connection remains open for status updates and feature requests. Reconnection uses the trusted-device token saved on each side.

Messages are newline-delimited JSON objects. File data is transferred in bounded chunks with SHA-256 verification. Photo requests and notification, clipboard, status, and media updates use the same paired session.

The separate `protocol/` package contains message-envelope validation experiments; it is not the envelope format used by the current live session.
