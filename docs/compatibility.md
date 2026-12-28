# Compatibility Status

| Area | Status | Notes |
| --- | --- | --- |
| Launch and runtime | ✅ | App launches normally and runs reliably |
| UI rendering | ✅ | Correct on Proton. On Soda it needs `wine_ui_fixes.tox`, added to your project on launch |
| File dialogs | ✅ | On Proton, TouchDesigner opens the ones of your desktop (tested with the KDE and GTK dialogs). On Soda, Wine's |
| Real-time visuals | ✅ | Live updates and interaction are smooth |
| Inputs / outputs | ✅ | External outputs and inputs are functional in tested scenarios |
| Second screen (Window COMP) | ✅ | Tested on Proton on an HDMI output of the NVIDIA GPU, 1080p, KDE Wayland: borderless, exclusive and Perform Mode stay at 60 FPS. If the screen is disabled while the window is open, the window moves to the main screen. Close and reopen it once the screen is back |
| NDI | ✅ | Confirmed working |
| TDAbleton | ✅ | Confirmed working |
| TDBitwig | ✅ | Confirmed working |
| Video Device In | ⚠️ | On Soda, USB webcams work on first init, but Wine "locks" the device: replug or restart TD to reset. On Proton a patched `qcap` releases the camera when the TOP is deactivated or its format changes |
| Virtual webcam (SpoutCam) | ❌ | Windows virtual cameras like SpoutCam are not exposed to the embedded Chromium that browser-based plugins (e.g. MediaPipe) use to grab video, so they never show up in the camera list. Wine has no equivalent for a DirectShow virtual-camera filter. Workaround: a Linux virtual camera (NDI out of TD into a native receiver writing to `v4l2loopback`) |
| MediaPipe | ✅ | Tested on Proton with the [torinmb plugin](https://github.com/torinmb/mediapipe-touchdesigner) v0.6.1 and a USB webcam, on NVIDIA and an AMD iGPU. Face, hands and pose get about 25 detections/s each from a 30 FPS webcam. Segmentation gets about 23/s on an RTX 3070 Laptop but only 4 to 5/s on the iGPU. Not tested on Soda |
| Audio Device In / Out | ✅ | Tested on Proton through PipeWire, the sound comes back clean. ASIO is not tested |
| MIDI In / Out | ✅ | Tested on Proton with virtual ports, in and out |
| VST3 | ✅ | Tested on Proton: an effect and a synth both give sound, and the plugin window opens |
| Touch In / Out TOP | ✅ | Tested on Proton between two TOPs on the same machine |
| NVIDIA TOPs (Background, Denoise, Upscaler, RTX Video) | ⚠️ | ❌ on Soda: CUDA/TensorRT fail to initialise. ✅ on Proton (patched nvcuda + NVIDIA Video Effects SDK), see [docs/runners.md](runners.md#touchdesigner-proton-the-default-runner) |
| Face Track / Body Track CHOPs | ⚠️ | ✅ on Proton on an RTX card, with NVIDIA's AR SDK: `touchdesigner install --nvidia-ar`. Tested on a photo, not on a live camera yet. ❌ on Soda, like the other TensorRT nodes |
| NVIDIA Flow / Flex TOPs | ⚠️ | ❌ on Soda. ✅ on Proton on an NVIDIA GPU: it installs patched DXVK, dxvk-nvapi and Wine builds for the D3D11 / Vulkan sharing both use, see [docs/runners.md](runners.md#touchdesigner-proton-the-default-runner) |
| Engine COMP | ⚠️ | ❌ on Soda: the background process may start (PID assigned), but the IPC bridge fails to initialize. Workaround: move your logic into a Base or Container COMP to run within the main process. ✅ on Proton (TOP and CHOP data come back live), on NVIDIA and AMD, see [docs/runners.md](runners.md#touchdesigner-proton-the-default-runner) |
| Video Stream Out TOP | ⚠️ | ❌ on Soda: needs NVENC (`nvEncodeAPI64.dll`), which is not available there. Use Spout2PW + OBS, NDI, or FFmpeg instead. ✅ on Proton (NVENC through the nvidia-libs bridge, with a one-line fix the runner installs) |
| Video Stream In TOP | ⚠️ | ❌ on Soda: needs NVIDIA's hardware decoder. ✅ on Proton |
| Audio Stream Out CHOP | ⚠️ | Change the port: the default one (554) is reserved on Linux and gives "Unknown error starting server". On 8554 the server starts and the sound is received |
| Screen Grab TOP | ⚠️ | ✅ on Proton. On Wayland your desktop asks which screen to share. One screen at a time, the others stay black. On niri, install `xdg-desktop-portal-gnome` first. Tested on KDE and niri. ❌ on Soda on Wayland: the image is black, it only works in an X11 session |
| WebRender TOP | ⚠️ | ❌ on Soda: web pages do not render (no errors thrown). ✅ on Proton (pages, https, WebGL), with **Use Shared Texture** on or off |
| Movie File In TOP | ✅ | Tested on Proton, same picture as ffmpeg: H.264, H.265, AV1, VP8, VP9, ProRes, HAP, HAP Q, CineForm, MJPEG, MPEG-2, Animation (qtrle), Theora and GIF. DNxHD / DNxHR and animated WebP don't open because TouchDesigner has no decoder for them, not a Linux problem. For `.ogv` files, rename them to `.ogg` |
| Movie File Out TOP | ✅ | H.264, H.265 and AV1 need a paid license, with Non-Commercial the file stays empty. Not a Linux problem, use another codec |
| AI agents (TDMCP) | ⚠️ | ✅ on Proton, not tested on Soda. Two settings to change, see [docs/ai-agents.md](ai-agents.md) |
| External installs / integrations | ❓ | Third-party installs, extra plugins, and advanced external production pipelines still need broader testing |
| Kinect | ❓ | Not tested, and probably not working: Wine does not give programs direct access to USB devices (`winusb` is not implemented) |
| Python packages (pip) | ⚠️ | Works for pure-Python packages (numpy, opencv, requests). Native extensions (.pyd) may fail under Wine - see troubleshooting |
| PyTorch (torch, CPU-only) | ⚠️ | Works with `KMP_AFFINITY=disabled` (auto-set in launcher). Tested 2.13.0+cpu on Wine TkG - see [issue #20](https://github.com/ismail-bahloul/TouchDesigner-Linux/issues/20) |
| Syphon / Spout In and Out TOP | ⚠️ | ✅ on Proton, both ways. On Soda it works with a real DXVK install (DXVK 2.7.1, default since 1.8). On wined3d the node errors "Unable to share DirectX Texture" - run `touchdesigner update` if you see that. DXVK 3.x crashes on this node under Wine 9.0 |
| License dongles (CodeMeter) | ⚠️ | ❌ on Soda: the CodeMeter service (`CodeMeter.exe`) won't start (protected `cpsrt.dll` fails to load). On Proton the service starts, but no real license was tried yet. Server side works (native Linux/Docker). Tooling in `--codemeter`; see [docs/codemeter.md](codemeter.md) |

## Notes

- NVIDIA GPUs are highly recommended. An AMD iGPU was tested on Proton, see [docs/runners.md](runners.md#what-was-verified).
- Wayland is strongly recommended (X11 may cause launch issues or black screen)
- The launcher disables native Wayland for Wine (avoids GLXMakeCurrent timing bugs on KDE Plasma 6). TouchDesigner runs through XWayland, which is transparent on modern Wayland desktops. This is a temporary workaround until Wine has reliable native Wayland support.
- Performance may vary depending on hardware and driver setup.
