# Security and permissions

## Pairing and transport

- Pairing uses TLS on the local network, with Android checking the desktop's SHA-256 certificate fingerprint before sending the one-time code.
- Pairing codes contain six digits, expire after three minutes, and are limited to eight failed attempts per session.
- A trusted-device token is created at pairing and used for later reconnection. Removing a trusted device revokes that saved token on the desktop.
- The desktop listens on TCP port `44888` on all local interfaces; users may need to allow that port on their local firewall. The same certificate-pinned TLS transport is used over Wi-Fi, Ethernet, and USB tethering.

## Local data

- The desktop TLS certificate and private key are stored under `~/.config/linktolinux/tls/`. Trusted-device records and feature settings are kept under the XDG configuration directory.
- Android stores its pairing preferences in app-private storage. Release signing files are local build credentials and must not be committed.
- The current connection is direct over the local network; the app does not use a cloud relay.

## Feature permissions

- Photo browsing uses Android media permissions.
- Notification forwarding and media-session access require Android Notification access. Forwarding notification content is separately opt-in in the app.
- Clipboard sharing is opt-in on both devices.
- Remote input is disabled by default and must be enabled on the desktop. The server validates each action and restricts keys and text length before calling the local input tool. On Wayland, ydotool requires a daemon with access to `/dev/uinput`; granting that access can permit system-wide input injection, so use the distribution's documented setup and never run Link to Linux as root.
- Screen sharing is off until the desktop switch is turned on. Android then shows the system capture consent. The phone sends bounded JPEG video and, if allowed, 48 kHz stereo PCM app audio on a second TLS connection to the same desktop, checked against the paired certificate fingerprint. Nothing is recorded or saved. On Android 14 and newer the user can grant a single app instead of the whole display.
- Desktop control is off by default. It needs the Link to Linux accessibility service enabled in Android settings and the Allow desktop control switch in the phone's Display page. Incoming actions are validated, coordinates are clamped to the real display, text and key input are allowlisted, and events are rate limited. The service performs requested gestures and reads only the focused text field when text is edited; it does not send screen content.
- App audio uses Android's playback capture. Apps that opt out of capture are not heard on the desktop, and the phone keeps a foreground notification while sharing.
- The phone's installed-app list is only sent when the desktop Apps page requests it. Each page carries small, size-capped entries, and the desktop validates package names, labels, and icons before showing them. Remote app launch accepts only package names the phone itself reported; when Android blocks a background start, the phone posts a tap-to-open notification rather than bypassing its restrictions.
- Normal file transfers are limited by available storage and platform file accounting, reserve desktop free space while receiving, and verify the received content with SHA-256 before completing. Transient image previews retain a 32 MB cap. A successful transfer shows the verified digest.

Review Android permissions before enabling the related feature. Only pair devices on networks you trust.
