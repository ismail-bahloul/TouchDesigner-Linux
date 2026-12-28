# Roadmap

What is left to do. What is already done is in the [changelog](CHANGELOG.md).

## Before v2.0

- Reports from machines I don't have: Intel GPUs, desktop AMD cards, Ubuntu, Fedora, and GNOME, Sway or
  niri sessions. You can help in [#59](https://github.com/ismail-bahloul/TouchDesigner-Linux/issues/59).

## After v2.0

- **Moving from Soda to Proton with one command**, keeping projects and settings.
- **Several screens in the Screen Grab TOP on Wayland.** It shows one for now.
- **Sending our patches upstream** (Wine, DXVK, dxvk-nvapi, GE-Proton), so there is less to carry at each new
  Proton version. See [#31](https://github.com/ismail-bahloul/TouchDesigner-Linux/issues/31).
- **License dongles (CodeMeter).** The service starts on Proton, but nobody has tried a real license yet. It
  needs someone with a dongle: [#29](https://github.com/ismail-bahloul/TouchDesigner-Linux/issues/29).
- **Choosing which version opens `.toe` files** when several are installed.

## v3.0

- **Removing Soda**, once Proton has proved itself. The font fix that changes projects goes away with it.

## Not planned

- **Flatpak.** Container mode already keeps your system untouched.
- **A systemd service, a kiosk mode or a config file.** Nobody asked for them so far.
- **Editing `.toe` files from scripts.** That is its own project: [TDAsCode](https://github.com/ismail-bahloul/TDAsCode).

Need something that is not here? [Open an issue](https://github.com/ismail-bahloul/TouchDesigner-Linux/issues/new).
