# Compatibility Status

| Area | Status | Notes |
| --- | --- | --- |
| Launch and runtime | ✅ | App launches normally and runs reliably |
| UI rendering | ✅ | Correct on Proton. On Soda it needs `wine_ui_fixes.tox`, added to your project on launch |
| Real-time visuals | ✅ | Live updates and interaction are smooth |
| Inputs / outputs | ✅ | External outputs and inputs are functional in tested scenarios |
| NDI | ✅ | Confirmed working |
| TDAbleton | ✅ | Confirmed working |
| TDBitwig | ✅ | Confirmed working |
| Video Device In | ⚠️ | On Soda, USB webcams work on first init, but Wine "locks" the device: replug or restart TD to reset. On Proton a patched `qcap` releases the camera when the TOP is deactivated or its format changes |
| Virtual webcam (SpoutCam) | ❌ | Windows virtual cameras like SpoutCam are not exposed to the embedded Chromium that browser-based plugins (e.g. MediaPipe) use to grab video, so they never show up in the camera list. Wine has no equivalent for a DirectShow virtual-camera filter. Workaround: a Linux virtual camera (NDI out of TD into a native receiver writing to `v4l2loopback`) |
| NVIDIA TOPs (Background, Denoise, Upscaler, RTX Video) | ⚠️ | ❌ on Soda: CUDA/TensorRT fail to initialise. ✅ on Proton (patched nvcuda + NVIDIA Video Effects SDK), see [docs/runners.md](runners.md#touchdesigner-proton-the-default-runner) |
| NVIDIA Flow / Flex TOPs | ⚠️ | ❌ on Soda. ✅ on Proton on an NVIDIA GPU: it installs patched DXVK, dxvk-nvapi and Wine builds for the D3D11 / Vulkan sharing both use, see [docs/runners.md](runners.md#touchdesigner-proton-the-default-runner) |
| Engine COMP | ⚠️ | ❌ on Soda: the background process may start (PID assigned), but the IPC bridge fails to initialize. Workaround: move your logic into a Base or Container COMP to run within the main process. ✅ on Proton (TOP and CHOP data come back live), on NVIDIA and AMD, see [docs/runners.md](runners.md#touchdesigner-proton-the-default-runner) |
| Video Stream Out TOP | ⚠️ | ❌ on Soda: needs NVENC (`nvEncodeAPI64.dll`), which is not available there. Use Spout2PW + OBS, NDI, or FFmpeg instead. ✅ on Proton (NVENC through the nvidia-libs bridge, with a one-line fix the runner installs) |
| Video Stream In TOP | ⚠️ | ❌ on Soda: needs NVIDIA's hardware decoder. ✅ on Proton |
| WebRender TOP | ⚠️ | ❌ on Soda: web pages do not render (no errors thrown). ✅ on Proton (pages, https, WebGL), with **Use Shared Texture** on or off |
| Movie File Out TOP | ✅ | H.264, H.265 and AV1 need a paid license, with Non-Commercial the file stays empty. Not a Linux problem, use another codec |
| AI agents (TDMCP) | ⚠️ | ✅ on Proton, not tested on Soda. Two settings to change, see [docs/ai-agents.md](ai-agents.md) |
| External installs / integrations | ❓ | Third-party installs, Kinect, extra plugins, and advanced external production pipelines still need broader testing |
| Python packages (pip) | ⚠️ | Works for pure-Python packages (numpy, opencv, requests). Native extensions (.pyd) may fail under Wine - see troubleshooting |
| PyTorch (torch, CPU-only) | ⚠️ | Works with `KMP_AFFINITY=disabled` (auto-set in launcher). Tested 2.13.0+cpu on Wine TkG - see [issue #20](https://github.com/ismail-bahloul/TouchDesigner-Linux/issues/20) |
| Syphon / Spout Out TOP | ⚠️ | Works with a real DXVK install (DXVK 2.7.1, default since 1.8). On wined3d the node errors "Unable to share DirectX Texture" - run `touchdesigner update` if you see that. DXVK 3.x crashes on this node under Wine 9.0 |
| License dongles (CodeMeter) | ⚠️ | ❌ on Soda: the CodeMeter service (`CodeMeter.exe`) won't start (protected `cpsrt.dll` fails to load). On Proton the service starts, but no real license was tried yet. Server side works (native Linux/Docker). Tooling in `--codemeter`; see [docs/codemeter.md](codemeter.md) |

## Notes

- NVIDIA GPUs are highly recommended. An AMD iGPU was tested on Proton, see [docs/runners.md](runners.md#what-was-verified).
- Wayland is strongly recommended (X11 may cause launch issues or black screen)
- The launcher disables native Wayland for Wine (avoids GLXMakeCurrent timing bugs on KDE Plasma 6). TouchDesigner runs through XWayland, which is transparent on modern Wayland desktops. This is a temporary workaround until Wine has reliable native Wayland support.
- Performance may vary depending on hardware and driver setup.
