# TouchDesigner-Linux

[![Tests](https://img.shields.io/github/actions/workflow/status/ismail-bahloul/TouchDesigner-Linux/tests.yml?label=Tests)](https://github.com/ismail-bahloul/TouchDesigner-Linux/actions)
[![AUR](https://img.shields.io/aur/version/touchdesigner-linux?label=AUR)](https://aur.archlinux.org/packages/touchdesigner-linux)

Install and run TouchDesigner on Linux with one command.

![Screenshot](Screenshots/TD_Preview.png)

## Install

**Any distro**
```bash
curl -sSL https://raw.githubusercontent.com/ismail-bahloul/TouchDesigner-Linux/main/install.sh | bash
```

**Arch Linux (AUR)**
```bash
paru -S touchdesigner-linux && touchdesigner install
```

You need about 17 GB free during the install, 13 GB after. On NVIDIA, install the driver first.

More in [Install options](docs/install.md): container mode, fresh Arch installs, SteamOS, debug mode.

## Use it

```bash
touchdesigner                    # start TouchDesigner
touchdesigner project.toe        # open a project
touchdesigner install            # install another version
touchdesigner update             # update everything, your projects and license stay
touchdesigner uninstall          # remove a version, or everything
touchdesigner doctor             # check your system
touchdesigner selftest           # check that TouchDesigner renders
touchdesigner dpi 120            # UI scaling
touchdesigner pip install numpy  # Python packages
```

## What works

- NVIDIA TOPs, Flow and Flex, Face Track and Body Track (on an NVIDIA RTX card)
- Web Render, Engine COMP, Movie File In and Out
- Screen Grab, also on Wayland
- Webcams, MediaPipe, audio, MIDI, VST3, NDI, Spout
- TDAbleton, Python packages, the file dialogs of your desktop

License dongles are not tested with a real license, and Kinect probably doesn't work. See the
[full list](docs/compatibility.md).

It runs on [touchdesigner-proton](https://github.com/ismail-bahloul/touchdesigner-proton), a GE-Proton with the
fixes TouchDesigner needs.

## Something is wrong?

Look at [Troubleshooting](docs/troubleshooting.md) first. If it's not there,
[open an issue](https://github.com/ismail-bahloul/TouchDesigner-Linux/issues/new) with the output of
`touchdesigner doctor`.

## Docs

- [Install options](docs/install.md)
- [Container mode](docs/container.md)
- [CodeMeter dongles and network licenses](docs/codemeter.md)
- [Drive TouchDesigner with Claude](docs/ai-agents.md)
- [Python packages, toeexpand and toecollapse](docs/advanced-tools.md)
- [How it works](docs/how-it-works.md) and [the runners tested](docs/runners.md)
- [Roadmap](ROADMAP.md) and [changelog](CHANGELOG.md)

---

If it helps you, a star or a [sponsor](https://github.com/sponsors/ismail-bahloul) is always nice.

Made by Ismaïl Bahloul
