# Link to Linux 1.3.0

This is the first published update since 1.1.3. It adds Link Display, a redesigned phone app, and fixes for locking, file alerts, and screen viewing.

## Link Display

Link Display shares screens between the phone and this Linux desktop over the same paired local connection. There is no cloud account and no extra port.

- **Extend display** adds a real extra monitor and shows only that monitor on the phone. This is verified on GNOME Wayland. Disconnecting removes the extra monitor and restores the previous layout. The extra monitor is not made the primary display.
- **Mirror Linux** sends this desktop's screen to the phone.
- **Mirror Android** shows the phone, or one app on Android 14 and newer, in a movable, resizable window on the desktop. App audio can play on the desktop when the phone and that app allow capture.
- **Remote desktop** uses the phone as a touchpad and keyboard for this Linux desktop after remote input is turned on.
- A USB-tethered phone can use the same paired connection. USB debugging is not required.
- KDE Plasma on Wayland cannot add a virtual monitor, and the app says so. Mirroring is not substituted for extend.
- X11 desktops, including XFCE, Cinnamon, MATE, Budgie, and LXQt, can extend only when a virtual output is already available. Having `xrandr` installed is not enough.
- Hyprland and sway can use a headless output when their tools are present. That path was not re-tested for this release.
- Desktop-to-phone video is JPEG. Phone-to-desktop video is H.264.
- Screen sharing stays off until it is enabled, and Android still shows its capture prompt.

## Phone app

- The phone app has a new layout. The bottom bar is Home, Devices, Desktop, Files, and More.
- Starting a desktop view opens it full screen and follows the phone's rotation. Leaving that page does not stop an active mirror.
- When a file arrives from the laptop, the phone tells you to save it.
- Lock desktop asks GNOME to show the lock screen.
- Installed phone apps can be launched from the desktop. On Android 10 and newer, a background launch may appear as a notification you tap to open.
- The webcam feature and its camera permission are gone.

## Desktop

- Photos can switch between a grid and a list. The choice is remembered.
- Phone photos can be searched by name, or opened from Recent, Camera, Screenshots, and Downloads.
- One desktop folder can be shared with the paired phone.
- Notifications can be replied to or dismissed from the desktop when the phone offers those actions.
- Debian, Fedora, and portable Linux packages are included. Arch-based systems use the portable archive.

## Fixes

- Lock desktop no longer counts as success when the screen stays unlocked.
- An active desktop mirror stays connected when you leave the Desktop page on the phone.
- Extend and the other Link Display actions start from the control next to the mode, without scrolling to the bottom of the page.
- A file sent from the laptop is announced on the phone instead of sitting quietly in the Files page.

Screen sharing, desktop control, notification forwarding, and clipboard sharing stay off until you turn them on. Neither app installs or runs a downloaded update by itself. Draft and prerelease releases are not offered.

---

# Link to Linux 1.1.2

## What's new

- Added automatic update notifications for new stable releases on Linux desktop and Android.
- Desktop users are directed to the matching Linux package when available; Android users are directed to the APK.
- Update checks run in the background and do not block startup when offline or when GitHub is unavailable.
- Update notifications show the release version and notes, with options to download the update or be reminded later.

## Update safety

Updates open the official GitHub release page or the matching release download. The app does not install or run downloaded files automatically. Draft and prerelease releases are not offered.

---

# Link to Linux 1.0.0

## Changes

- Added track details and playback controls for active Android media sessions on the desktop.
- Added media permission status and refreshed session detection.
- Updated the Android launcher and navigation icons to match the desktop branding.
- Reconnect to a saved desktop without pairing again when the desktop app is running.
- Refresh recent phone photos after reconnection and retain loaded thumbnails while offline.
- Save desktop notification and clipboard preferences and the download folder.

Media controls require Android notification access and an active media session. Photo browsing and notification forwarding require their corresponding Android permissions.

Link to Linux is an independent project inspired by Microsoft Link to Windows. It is not affiliated with Microsoft.
