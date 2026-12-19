# Link Display

Link Display is the display-sharing part of Link to Linux. It uses the same
local TLS pairing session (TCP `44888`) as the rest of the app and adds no
cloud account, subscription or extra listening port.

## Modes

| Mode | What it does | How it works |
|---|---|---|
| **Extend display** | Adds a real second Linux monitor and sends only that monitor to the phone. | The desktop asks the compositor for a separate output. GNOME Wayland uses Mutter `RecordVirtual`, which creates a `Meta-*` monitor once PipeWire fixes its size. Hyprland uses `hyprctl`, sway uses `swaymsg`, X11 uses `xrandr` when a virtual head exists, and other wlroots sessions use an existing headless output. The phone's Desktop viewer shows that output. Closing the session removes it and restores the previous layout. |
| **Mirror Linux** | Sends this desktop's screen to the phone. | On GNOME Wayland the built-in monitor is captured with Mutter `RecordMonitor` and PipeWire. Other Wayland desktops use the screen-cast portal. X11 uses `mss`. Frames are JPEG on the paired TLS side channel. |
| **Mirror Android** | Shows the phone screen or one chosen app in its own desktop window. | Phone `MediaProjection` → hardware `MediaCodec` H.264 encoder → GStreamer `avdec_h264` on the desktop → GTK window. Android single-app capture keeps the phone usable for other apps. |
| **Remote desktop** | Runs this Linux desktop from the phone. | The phone's **Remote** page sends touchpad, direct-touch, scroll and keyboard events to the desktop input backend (`xdotool` on X11, `ydotool` on Wayland). |

## Desktop Link Display page

The sidebar entry **Link Display** contains:

- **Device selector**: connected phone, model, Android version, battery,
  connection method and codec support. Saved but disconnected phones are shown
  as offline.
- **Mode tiles**: the four modes above. A mode cannot change while a session is
  active; disconnect first.
- **Display preview**: a live drawing of the primary desktop and phone
  rectangle, updated for mode, side, orientation and resolution.
- **Quick settings**: quality profile, resolution, frame rate, connection
  method, audio, touch input and hardware acceleration.
- **Advanced settings**: codec (H.264 or automatic), bitrate, display scaling,
  latency preference, touch mode (direct or trackpad), pointer sensitivity,
  network recovery, orientation, monitor position and primary-display choice.
- **Display arrangement**: move the phone left, right, above or below the
  desktop; change orientation; swap primary. **Apply arrangement** changes the
  virtual output and automatically reverts after 10 seconds unless replaced by
  another change. **Revert** restores at once.
- **Session controls**: Connect/Reconnect, Pause/Resume, Disconnect. The session
  state is shown as Idle, Connecting, Connected, Paused or Error with a measured
  duration.
- **Performance overlay**: measured FPS, resolution, active codec, bitrate,
  dropped frames, frames received, session duration, round-trip time from
  control replies and an estimated end-to-end latency. Unsupported or
  unmeasured fields show `—` or "Not reported by transport" instead of a made-up
  value. The overlay can be hidden completely.

Every setting is saved in the desktop settings file and sent to the phone as
`display_config` in the status reply. The Android encoder applies the chosen
profile, frame rate and bitrate.

## Quality profiles

| Profile | Resolution | Frame rate | Bitrate |
|---|---|---|---|
| Battery Saver | 854 × 480 | 24 fps | up to 2 Mbps |
| Balanced | 1280 × 720 | 30 fps | up to 4 Mbps |
| High Quality | 1920 × 1080 | 60 fps | up to 12 Mbps |
| Ultra | 2560 × 1440 | 60 fps | up to 20 Mbps |
| Custom | User resolution | 15–60 fps | 1–25 Mbps |

Profiles are targets, not guarantees. The phone's H.264 encoder caps its long
edge at 1600 px for the phone-to-desktop path.

## Phone experience

- **More → Display** shows the desktop profile, starts or stops screen sharing,
  controls app-audio capture and desktop control, and explains Android's capture
  prompt.
- **More → Desktop** shows the Linux desktop with:
  - fullscreen toggle (system bars hidden, swipe to show them again);
  - fit-to-screen and fill-screen modes;
  - pinch zoom and drag pan;
  - measured FPS and bitrate, plus the desktop's own stream statistics;
  - keep-screen-on during viewing;
  - session brightness slider and reset to system brightness;
  - automatic rotation: the video box follows the stream's real portrait or
    landscape aspect ratio, and the stream stays connected when the phone is
    rotated. The label above the video says Portrait or Landscape view.
- Android always asks for capture permission when sharing starts. The app does
  not bypass this prompt. Android 14+ shows the Single app / Entire screen
  choice.

## Compatibility

| Environment | Extend display | Mirror Linux | Mirror Android | Remote desktop |
|---|---|---|---|---|
| Hyprland | Supported via headless output when `hyprctl` is present. Not re-tested on this machine. | Uses the desktop portal monitor share on Wayland. `mss` is not used there, because it returns a black frame. | Supported | Phone → Linux touchpad. Desktop control of the phone is off in this release. |
| sway / wlroots | Supported via headless output when `swaymsg` or an existing headless output is present. Not re-tested on this machine. | Uses the desktop portal monitor share on Wayland. `mss` is not used there, because it returns a black frame. | Supported | Same |
| X11, including XFCE, Cinnamon, MATE, Budgie, LXQt, and Xorg sessions of GNOME or KDE | Same xrandr path. Needs a virtual output such as `VirtualHeads` or evdi. `xrandr` being installed is not enough. | Supported when `mss` can read the X screen | Supported | Supported with `xdotool` |
| GNOME on Wayland | Verified on GNOME Shell 50.1 / Ubuntu Wayland: Mutter adds `Meta-0` as its own monitor. Left, right, above and below work. Scale is limited to the values Mutter lists. Making the virtual monitor primary is refused because that request restarted the shell. | Verified on the same session with PipeWire `RecordMonitor`. `mss` returned a black frame, so it is not used here. | Supported through the existing MediaProjection path. The desktop window was not re-tested with a phone attached. | Needs `ydotool` and its user service. Not re-tested in this pass. |
| KDE Plasma on Wayland | Uses the desktop portal virtual screen-cast source when Plasma offers one. The portal may ask once for permission. Not re-tested on a KDE machine in this pass. | Uses the desktop portal monitor share. `mss` is not used, because it returns a black frame on Wayland. | Supported through the existing MediaProjection path. | Needs `ydotool`. Desktop control of the phone is off in this release. |

Wired connections use Android USB tethering (or Ethernet) over the same TLS
session. The phone does not need USB debugging or ADB.

For display sharing over a cable:

1. Connect the USB cable.
2. Turn on **USB tethering** in Android settings.
3. Select **USB** under **Link Display → More settings → Connection** (or on the
   pairing screen).

The desktop advertises its USB tether address in every status reply. The phone
uses that address for the video connection and falls back to the normal address
if the cable link is not reachable. In **Automatic** mode the cable is used for
video when it is present. In **Wi-Fi** mode the USB address is not offered.

USB mode uses a faster stream: up to 60 fps and 12 Mbps on Balanced, 20 Mbps on
High Quality, and 25 Mbps on Ultra, with lower latency settings. Battery Saver
stays at 30 fps and 4 Mbps. The resolution stays at the chosen profile.

## Security

- All streams and controls use the paired TLS connection and existing
  certificate pinning.
- Phone capture starts only after the user accepts Android's prompt.
- Desktop control of the phone is off in this release. The 1.3.1 APK does not
  declare the accessibility service, because Play Protect blocks sideloaded
  apps that request it.
- The virtual monitor is removed when the viewer closes, when the desktop app
  closes, or when the session is disconnected.
- No screen contents, telemetry or device identifiers are uploaded anywhere.

## Known limitations

- Desktop-to-phone video is JPEG. GNOME Wayland encodes it from the PipeWire
  stream. Other Wayland desktops use the screen-cast portal. X11 uses `mss`
  and Pillow. There is no hardware H.264 or HEVC encode on this path, and
  desktop audio is not sent to the phone.
- Only H.264 is implemented for phone-to-desktop video. HEVC, VP8, VP9 and AV1
  are disabled in the codec list and labelled as unavailable.
- KDE Plasma on Wayland can add a virtual monitor only when the desktop portal
  offers a virtual screen-cast source. If that source is missing, Extend stays
  disabled instead of falling back to a black mirror.
- GNOME cannot make the Link Display monitor the primary display. The built-in
  screen stays primary.
- GNOME only applies scaling values Mutter reports for the new monitor.
  150%, 175% and 200% are used only when that list contains them.
- Multi-device simultaneous streaming is not enabled; the page selects one
  connected phone.
- Audio is one direction per viewer: phone playback audio goes to the desktop
  while mirroring Android. Desktop audio forwarding to the phone is not
  implemented.
- The Android viewer for Linux-to-phone still decodes JPEG bitmaps rather than a
  hardware video decoder.
- Physical-device and compositor tests for this pass were not possible without
  an attached phone. Automated tests cover settings, protocol, state, stats,
  virtual-display parsing and Android config parsing.
