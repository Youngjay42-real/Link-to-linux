# Current session protocol

The live Android-to-desktop connection uses newline-delimited JSON over TLS on TCP port `44888`. Each request is a JSON object with a `kind`; the desktop replies with one JSON object. Pairing and session messages use protocol version `1.0.0`.

The phone verifies the desktop certificate's SHA-256 fingerprint before sending its pairing request. A first pairing request contains `kind`, `protocol_version`, `device_id`, `device_name`, and the six-digit `pairing_code`. An accepted response includes the desktop name and a reconnect token. Later sessions may authenticate with that saved token instead of a new code.

The open session carries status updates and requests for file transfer, photo browsing, notification forwarding, clipboard sync, media controls, and remote input. Remote input is accepted only when explicitly enabled in the desktop app and only for bounded pointer movement, mouse buttons, horizontal/vertical wheel scroll deltas, a small key allowlist, and short text. The Android touchpad sends one-finger pointer movement, single-finger left clicks, two-finger horizontal/vertical scrolling, and two-finger right-clicks. File contents are split into indexed base64 chunks. Normal transfers are limited to 2 GB and use SHA-256 verification; both peers return the verified digest.

Screen sharing stays off until the desktop switch is on and Android shows its capture consent. The phone sends `mirror.start` on the control session. The desktop replies with `mirror.accept`, a port, and a one-time token, or `mirror.reject`. The phone opens a second TLS connection to the same host and TCP port `44888`. It checks the same certificate fingerprint, sends `mirror.hello`, and writes JPEG frames. `mirror.stop` ends the share. Frames are not written on the control connection.

`protocol/` contains a separate experimental signed-message envelope validator. The live session does not currently use that envelope or its signatures; do not treat those definitions as a description of the active transport.
