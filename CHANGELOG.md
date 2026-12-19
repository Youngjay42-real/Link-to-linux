# Link to Linux 1.3.1

## Added

- The phone can select several files or photos at once and send them one after another.
- If a file was already sent, or is already waiting to be sent, the app says so and asks before sending it again.
- A transfer in progress can be cancelled from the phone or the desktop if the wrong file was chosen.
- Linux releases now include an AppImage for x86_64.
- Link Display can use the desktop portal on KDE Plasma Wayland and other Wayland desktops that offer a screen-cast source. The portal may ask once to allow sharing.

## Fixed

- The desktop window failed to open on Debian 12 and Debian 13, including a Debian KDE machine. Debian 12 ships libadwaita 1.2 and Debian 13 ships libadwaita 1.7. The 1.3.0 window asked for sidebar and switch widgets that arrived in libadwaita 1.9. Startup then stopped before the window was filled in. The launcher does not open a terminal, so the error was hidden and the desktop looked blank or black. This release uses the older widgets when the newer ones are missing, so the window can open on those Debian releases.
- A failed desktop launch now shows the error instead of leaving an empty window.
- Google Play Protect blocked the sideloaded 1.3.0 APK. Android treats a sideloaded app that declares notification access or accessibility control as sensitive, and the block looks like a malware warning. This APK no longer declares those services, so pairing, files, and photos can be installed. Notification forwarding, media controls, and desktop control of the phone are off in this install.
- On Wayland, including KDE Plasma, screen sharing no longer falls back to a capture method that returns a black frame. If the desktop portal cannot share the screen, the app says so.

GNOME Wayland still uses its own virtual monitor. X11 desktops still use a virtual output when one is available. Screen sharing stays off until it is enabled. Neither app installs a downloaded update by itself.
