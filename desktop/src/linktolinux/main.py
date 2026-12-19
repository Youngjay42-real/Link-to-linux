from __future__ import annotations

import argparse

from linktolinux.application import LinkToLinuxApplication
from linktolinux.ui.window import LinkToLinuxWindow


def main() -> None:
    parser = argparse.ArgumentParser(description="Link to Linux desktop client")
    parser.add_argument("--device-name", default="Ubuntu Desktop")
    parser.add_argument("--pair-device", default="")
    parser.add_argument("--pair-code", default="")
    args = parser.parse_args()

    app = LinkToLinuxApplication(device_name=args.device_name)
    if args.pair_device:
        code = args.pair_code or "123456"
        session = app.begin_pairing(args.pair_device, code)
        paired = app.pair_device(args.pair_device, code)
        print({"pairing_session": session, "paired": paired})
        return
    try:
        LinkToLinuxWindow(app).start()
    except Exception as error:
        _show_startup_error(error)
        raise SystemExit(str(error)) from error


def _show_startup_error(error: Exception) -> None:
    """Keep a failed launch from looking like a blank window."""
    import traceback
    from pathlib import Path

    log_dir = Path.home() / ".cache" / "linktolinux"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "launch.log"
    log_path.write_text(traceback.format_exc(), encoding="utf-8")
    message = f"Link to Linux could not open.\n\n{error}\n\nDetails: {log_path}"
    try:
        import gi

        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk

        dialog = Gtk.AlertDialog()
        dialog.set_message("Link to Linux could not open")
        dialog.set_detail(message)
        dialog.show()
    except Exception:
        print(message, file=__import__("sys").stderr)


if __name__ == "__main__":
    main()
