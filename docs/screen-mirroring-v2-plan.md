# Screen sharing

Phone-to-desktop screen sharing is opt-in on both sides. The desktop switch starts off. Android shows the system capture dialog before any pixels leave the phone. Nothing is recorded to disk.

## Transport

The paired control session stays newline-delimited JSON on TCP `44888`. It carries only:

- `mirror.start` with `direction`, `codec`, `width`, and `height`
- `mirror.accept` with `port`, `token`, `codec`, `width`, and `height`
- `mirror.reject` with `message`
- `mirror.stop`

The phone opens a second TLS connection to the paired host on TCP `44888`. It checks the same certificate fingerprint, sends one `mirror.hello` line containing the token, then writes length-prefixed JPEG frames (`L2LF`, version 1, type 1, 4-byte big-endian length, payload of at most 1.5 MB). A wrong token closes the connection. Frames are never inserted into the JSON control stream.

The first picture format is JPEG at about five frames per second, with the long edge capped at 960 pixels. A later stage can replace the payload with H.264 on the same side connection without changing pairing or the control messages.

## Still to do

- Hardware-encoded video and a lower-latency desktop sink
- Desktop-to-phone mirroring
- Letting the desktop pointer control the phone screen
