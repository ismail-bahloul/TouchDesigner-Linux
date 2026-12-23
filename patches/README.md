# Patches

These patches are now built into [touchdesigner-proton](https://github.com/ismail-bahloul/touchdesigner-proton/tree/main/patches),
which has the current versions. Nothing here is used by the installer anymore. The notes stay for
what each one fixes and how it was found, on DAW-GE-Proton11-6c.

- [`nvcuda-wine11-d3dkmt.patch`](#nvcuda-wine11-d3dkmtpatch): the NVIDIA CUDA TOPs on Proton 11.
- [`qcap-release-on-stop.patch`](#qcap-release-on-stoppatch): Video Device In keeps working after the TOP is deactivated.
- [`nvenc-getinputformats.patch`](#nvenc-getinputformatspatch): the Video Stream Out TOP can encode.
- [`dxvk-shared-buffers.patch`, `dxvk-nvapi-flex-query.patch`, `wine-keyed-mutex.patch`](#nvidia-flex-flow-and-web-render-shared-textures-one-set):
  the NVIDIA Flex and Flow TOPs.
- [`wine-device-memory-requirements.patch`](#wine-device-memory-requirementspatch): the Engine COMP on AMD.

## `nvcuda-wine11-d3dkmt.patch`

Patch for [SveSop/nvcuda](https://github.com/SveSop/nvcuda) (the CUDA bridge for
Wine), against commit `b00c75a`. It is what makes the NVIDIA CUDA TOPs
(Background, Denoise, Upscaler, RTX Video, Video Stream In/Out) work on the
`--runner proton11` runner. Background and findings: issue #31.

What it changes:

- **Shared handles go through D3DKMT.** TouchDesigner exports its Vulkan textures
  and semaphores as Win32 handles. nvcuda turned them into host fds with the
  `sharedgpures.sys` ioctl of older Proton, which no longer exists in Proton 11
  (Wine 11 keeps them as D3DKMT objects in the wineserver), so
  `cuImportExternalMemory` failed with 999 ("Unable to map the CUDA memory of
  the input texture"). nvcuda now sends a `d3dkmt_object_open` request and calls
  `wine_server_handle_to_fd()` on the result, and keeps the old ioctl as a fallback.
- **The 4-semaphore ring is opt-in.** nvcuda kept only the last 4 imported
  semaphores and destroyed older ones (a leak workaround for one game). With more
  than 4 in use, TouchDesigner hung forever on a destroyed semaphore. Set
  `NVCUDA_SEMAPHORE_RING=1` to get the old behavior back.

### The wineserver request number is build specific

`d3dkmt_object_open` is a request number in the wineserver protocol, and
wine-staging adds requests, so the number differs between Wine builds. It is a
compile-time define, `NVCUDA_D3DKMT_OPEN_REQ` (overridable at runtime with an
environment variable of the same name). For `DAW-GE-Proton11-6c` it is `309`.
For another build, read it from the `wineserver` binary:

```bash
python3 patches/req_numbers.py <runner>/files/bin/wineserver d3dkmt_object_open
```

**The binary `td-install` downloads is therefore only valid for the exact
Proton build it is pinned to** (`DAW-GE-Proton11-6c`).

### Build

Needs `wine` (the `winegcc` tool chain), `meson`, `ninja` and `mingw-w64-gcc`.

```bash
git clone https://github.com/SveSop/nvcuda && cd nvcuda
git checkout b00c75a
git apply /path/to/nvcuda-wine11-d3dkmt.patch

# cross file: the one shipped upstream, with the request number added
sed "s/'-D__WINESRC__'\]/'-D__WINESRC__', '-DNVCUDA_D3DKMT_OPEN_REQ=309']/" \
    build-wine64.txt > cross-6c.txt
meson setup build64 --cross-file cross-6c.txt --buildtype release
ninja -C build64
strip build64/dlls/nvcuda/nvcuda.dll.so
```

The result replaces
`<runner>/files/lib/wine/nvidia-libs/nvcuda/x86_64-windows/nvcuda.dll.so`.

### License

nvcuda is derived from Wine Staging code and is licensed under the
[LGPL 2.1 or later](https://github.com/SveSop/nvcuda/blob/master/LICENSE.md).
The patch above, the upstream commit and the recipe are the corresponding source
of the binary distributed as a release asset.

## `qcap-release-on-stop.patch`

Patch for Wine's `qcap` (the DirectShow video capture filter that TouchDesigner's Video
Device In TOP goes through). Against Valve's Wine at commit
`00e639898e01f8dd6fbee3851bd4c1e412c5b875` (the `wine` submodule of DAW-GE-Proton11-6c)
**with the two `qcap-dshow-fixes` patches that build applies on top**
([`patches/wine-hotfixes/qcap-dshow-fixes/`](https://github.com/KitsuneDev/daw-proton-ge/tree/DAW-GE-Proton11-6c/patches/wine-hotfixes/qcap-dshow-fixes)
in KitsuneDev's fork). Background: issue #35.

What was wrong: Wine opens `/dev/video0` when the capture filter is created and only closes it
when the filter is destroyed. Stopping the graph leaves the descriptor open, and on a UVC
camera the descriptor that called `VIDIOC_S_FMT` keeps the stream "privilege" until it is
closed. TouchDesigner builds a new graph on each deactivation / format change, and the new
graph's `VIDIOC_S_FMT` then fails with `EBUSY` ("Failed to set pixel format: Device or
resource busy"): no image, and no other program can use the camera either.

What it does: the capture filter closes the camera when the graph goes to *Stopped*, after
the streaming thread has ended, and the camera is reopened on demand (the saved format is
applied again at the next start). Every access to the descriptor goes through a lock, since
the property calls (brightness...) can come from another thread than the one stopping the
graph.

Measured on the clean `--runner proton11` install (CachyOS, USB HP webcam):

| | stock qcap | patched qcap |
|---|---|---|
| Deactivate / reactivate the TOP, 6 times | image 1 time out of 6 | image 6 out of 6 (0.8 s each) |
| Camera free for another program after deactivation | never (4 probes out of 4 busy) | always (0 probes out of 4 busy) |
| Change the signal format 8 times | 45 `EBUSY` errors, test never finishes | image 8 out of 8, right resolution, 0 errors |

### Build

Needs `flex`, `bison`, `autoconf`, `make`, `gcc` and `mingw-w64-gcc`; about 15 minutes.

```bash
mkdir wine && cd wine
curl -L https://github.com/ValveSoftware/wine/archive/00e639898e01f8dd6fbee3851bd4c1e412c5b875.tar.gz \
    | tar xz --strip-components=1
base=https://raw.githubusercontent.com/KitsuneDev/daw-proton-ge/DAW-GE-Proton11-6c/patches/wine-hotfixes/qcap-dshow-fixes
for f in 0001-qcap-fix-Smart-Tee-preview-allocator-and-RGB32-negot.patch \
         0002-qcap-fix-wow64-media-type-marshaling-in-v4l-backend.patch; do
    curl -fL $base/$f | patch -p1
done
patch -p1 < /path/to/qcap-release-on-stop.patch
sh autogen.sh        # the tarball lacks configure and some generated headers
mkdir ../obj && cd ../obj
../wine/configure --enable-archs=x86_64 --disable-tests --without-x --without-wayland \
    --without-vulkan --without-opengl
make -j"$(nproc)" dlls/qcap/x86_64-windows/qcap.dll dlls/qcap/qcap.so
x86_64-w64-mingw32-strip dlls/qcap/x86_64-windows/qcap.dll && strip dlls/qcap/qcap.so
```

The two files replace `<runner>/files/lib/wine/x86_64-windows/qcap.dll` and
`<runner>/files/lib/wine/x86_64-unix/qcap.so`; they must be replaced together. The PE
imports/exports and the unix library's dependencies are identical to the stock ones.

`td-install` downloads them as the `qcap-DAW-GE-Proton11-6c.tar.gz` release asset (checksums
pinned in `td_lib/runner.py`), keeps the stock files as `*.orig`, and only does so for the
runner build it is pinned to. The change is small and generic, so it is a candidate for
upstream Wine.

Wine is licensed under the LGPL 2.1 or later; the patch above, the Wine commit and the recipe
are the corresponding source of the binaries.

## `nvenc-getinputformats.patch`

Patch for [SveSop/nvenc](https://github.com/SveSop/nvenc) (the NVENC / NVDEC bridge GE-Proton bundles
as `nvidia-libs/nvenc`), against commit `09ec9e1c8b25a351e415a6d0361bfacad0fd710c`, the one
DAW-GE-Proton11-6c ships. It is one line, and the bug is still in the latest upstream version.

What was wrong: `NvEncGetInputFormats` in `dlls/nvencodeapi/nvencodeapi.c` called
`nvEncGetInputFormatCount` instead of `nvEncGetInputFormats`. The count came back right but the
array of formats was never filled, so an application asking "which pixel formats can I give
you?" got an empty list. TouchDesigner's Video Stream Out TOP then stopped before initializing
the encoder, with `Encoding this pixel format is not supported on this GPU`. Any application that
checks the input formats first (ffmpeg's `nvenc` does) is affected the same way.

Measured on the clean `--runner proton11` install: with the stock bridge TouchDesigner opens an
NVENC session, asks for the formats, and closes it again. With the fix the encoder initializes,
registers its resources and encodes pictures. A Video Stream Out TOP feeding a Video Stream In TOP
over a local RTSP server returns a 640x360 image with real content after 2 s, and the NVDEC calls
(`cuvidCreateVideoParser`, `cuvidParseVideoData`) show the decoder in use.

### Build

Needs `wine` (the `winegcc` tool chain), `meson` and `ninja`.

```bash
git clone https://github.com/SveSop/nvenc && cd nvenc
git checkout 09ec9e1c8b25a351e415a6d0361bfacad0fd710c
git apply /path/to/nvenc-getinputformats.patch
meson setup build64 --cross-file build-wine64.txt --buildtype release
ninja -C build64
strip build64/dlls/nvencodeapi/nvencodeapi64.dll.so
```

The result replaces
`<runner>/files/lib/wine/nvidia-libs/nvenc/x86_64-windows/nvencodeapi64.dll.so`. Unlike nvcuda it
does not depend on the wineserver request numbers, but `td-install` still only installs it on the
runner build it is pinned to. It downloads it as the `nvencodeapi64-DAW-GE-Proton11-6c.dll.so`
release asset (checksum pinned in `td_lib/runner.py`) and keeps the stock file as `*.orig`.

nvenc is derived from Wine Staging code and is licensed under the LGPL 2.1 or later; the patch,
the upstream commit and the recipe above are the corresponding source of the binary.

## NVIDIA Flex, Flow and Web Render shared textures: one set

`dxvk-shared-buffers.patch`, `dxvk-nvapi-flex-query.patch` and `wine-keyed-mutex.patch` make the
NVIDIA Flex TOP / Flex Solver COMP and the NVIDIA Flow TOP work on the `--runner proton11` runner.
`dxvk-nt-handle-open.patch` (on top of the first one) makes the Web Render TOP's **Use Shared
Texture** option work.
Both share D3D11 resources with TouchDesigner's Vulkan renderer (Flex its particle buffers, Flow
its textures) and synchronize them with keyed mutexes. Three layers were broken.

What they change:

- **DXVK** (`dxvk-shared-buffers.patch`, against DXVK `8759acd` with the 7 DXVK patches
  DAW-GE-Proton11-6c applies). D3D11 *buffers* created with `SHARED`, `SHARED_KEYEDMUTEX` or
  `SHARED_NTHANDLE` now get exportable memory, a shared handle and a keyed mutex, like textures
  already did. Before, `GetSharedHandle` on a buffer failed and TouchDesigner could not import
  Flex's buffers. It also makes GE's `d3d11-keyed-mutex-flush-deferred-writes.patch` work with
  buffers (it assumed a texture).
- **dxvk-nvapi** (`dxvk-nvapi-flex-query.patch`, against `6eccf856`, the commit the build ships).
  Flex calls a private NVAPI function, `0x09F22ADF`, right after creating its D3D11 device. The
  Windows driver answers 1 and Flex then sets up a second device through more private calls.
  dxvk-nvapi did not have it, Flex took that path anyway and crashed on a null device. The patch
  answers "not supported", so Flex uses its single device path. Forcing the same answer on Windows
  with the real driver: Flex still runs.
- **Wine** (`wine-keyed-mutex.patch`, against the Wine tree of DAW-GE-Proton11-6c, see Build).
  Three bugs on the Vulkan side of keyed mutexes:
  1. `make_vulkan` gave win32u *host* memory handles in `VkWin32KeyedMutexAcquireReleaseInfoKHR`,
     where it expects client handles: every Vulkan submit with a keyed mutex failed.
  2. `win32u_vkQueueSubmit` wrote the keyed mutex timeline values past the end of the array, so
     the release signaled a garbage value and the D3D11 side waited forever.
  3. The keyed mutex opened with an imported resource was allocated 4 bytes too small, so the
     first acquire corrupted the heap (`free(): invalid size` a bit later).

  1 and 2 are still in upstream Wine master; 3 is only in Valve's tree. A small test program
  (D3D11 keyed mutex texture, Vulkan acquire / release, D3D11 acquire) passes on Windows, fails
  on stock Proton 11 and passes with this patch.
- **DXVK** (`dxvk-nt-handle-open.patch`, applied after `dxvk-shared-buffers.patch`). With Use
  Shared Texture on, the Web Render helper (Chromium) creates a keyed mutex texture with a
  *named* NT handle, TouchDesigner opens it by name and shares it again with its Vulkan
  renderer. Two things failed:
  1. `ID3D11Device1::OpenSharedResourceByName` was not implemented. It now looks the name up
     with `D3DKMTOpenNtHandleFromName` (same `\Sessions\N\BaseNamedObjects\` prefix that
     `CreateSharedHandle` uses) and opens the handle like `OpenSharedResource1`.
  2. After importing memory from an NT handle, DXVK asked the imported Vulkan memory for a
     handle again to set up its D3DKMT resource. Wine has none to give for imported memory
     (NULL), so the texture had no D3DKMT resource and sharing it again failed
     (`Unsupported object count / types / handles`): black image. DXVK now uses the handle it
     imported from.

  Web Render with Use Shared Texture: black before, a local page, an https page and a WebGL
  demo render after, same as with the option off.

### `wine-device-memory-requirements.patch`

Applied after `wine-keyed-mutex.patch`, in the same `win32u.so`. On AMD, `TouchEngine.exe` crashed
at startup, so the Engine COMP stayed on "Loading...".

TouchDesigner creates its Vulkan device below version 1.3 and calls
`vkGetDeviceBufferMemoryRequirementsKHR`. RADV then only has the function under that `KHR` name.
Wine routes both names through one wrapper that always calls the name without `KHR`, which is NULL
here: crash. NVIDIA's driver has both names, so it never showed there. Wine now falls back to the
`KHR` one, for buffers and images. Upstream Wine master has the same code (2026-12-20).

Engine COMP on the AMD iGPU (RADV): stuck on "Loading..." before, loads, runs live and reloads after.

### Measurements

Measured on the `--runner proton11` runner (RTX 3070 Laptop, driver 620.85.02, TD 2025.33230):

| | stock | with the set | Windows, same GPU |
|---|---|---|---|
| Flex snippet, example1: mean particle position, frame 180 / 360 | crash | x -1.55 / -4.13, y -5.64 / -5.75 | x -1.55 / -4.23, y -5.65 / -5.75 |
| Flow snippet, 5 examples | TouchDesigner dies | all render, no error | |

The particles fall and settle at the same height as on Windows; x drifts about 2 % less by
frame 360 (two Linux runs gave the same numbers). The runner's other checks (Python, NVIDIA
Background / Denoise / Upscaler, NDI, Video Device In, MIDI, Spout Out) give the same results as before.

### Build

From the DAW-GE-Proton11-6c source, so the files match the rest of the build. Needs the tools
of the qcap build above, plus `meson`, `ninja` and `glslang`.

```bash
git clone --branch DAW-GE-Proton11-6c https://github.com/KitsuneDev/daw-proton-ge && cd daw-proton-ge
git submodule update --init --recursive dxvk dxvk-nvapi
git submodule update --init wine wine-staging

# DXVK: GE's patches, then ours
cd dxvk
patch -Np1 < ../patches/dxvk/layered-overlay-dxvk.patch
for p in dxgi-defer-initial-fullscreen-for-probe-swapchains dxgi-follow-d3d12-fullscreen-client-resizes \
         dxgi-keep-fullscreen-on-focus-loss black-desert-keep-fullscreen-on-focus-loss \
         d3d9-update-device-window-on-reset d3d11-keyed-mutex-flush-deferred-writes; do
    patch -Np1 < ../patches/dxvk/$p.patch
done
patch -Np1 < /path/to/dxvk-shared-buffers.patch
patch -Np1 < /path/to/dxvk-nt-handle-open.patch
meson setup build64 --cross-file build-win64.txt --buildtype release \
    -Denable_d3d8=false -Denable_d3d9=false -Denable_d3d10=false
ninja -C build64 src/d3d11/d3d11.dll src/dxgi/dxgi.dll
cd ..

# dxvk-nvapi
cd dxvk-nvapi
git apply /path/to/dxvk-nvapi-flex-query.patch
meson setup build64 --cross-file build-win64.txt --buildtype release
ninja -C build64
cd ..

# Wine: only the Wine part of GE's prep script (wine-staging and GE's patches), then ours
(sed -n 1,15p patches/protonprep-valve-staging.sh
 sed -n '/^### (2) WINE PATCHING ###/,$p' patches/protonprep-valve-staging.sh) > wineprep.sh
bash wineprep.sh
cd wine
patch -p1 < /path/to/wine-keyed-mutex.patch
patch -p1 < /path/to/wine-device-memory-requirements.patch
dlls/winevulkan/make_vulkan -x vk.xml -X video.xml   # regenerates the thunks (bug 1)
tools/make_specfiles
mkdir ../obj && cd ../obj
../wine/configure --enable-win64 --with-wayland --disable-tests
make -j"$(nproc)" dlls/win32u/win32u.so dlls/winevulkan/winevulkan.so
```

Strip the DLLs with `x86_64-w64-mingw32-strip` and the `.so` files with `strip`. They replace,
in the runner's `files/lib/wine/`: `dxvk/x86_64-windows/d3d11.dll` and `dxgi.dll`,
`nvapi/x86_64-windows/nvapi64.dll`, `x86_64-unix/win32u.so` and `winevulkan.so`.

`td-install` downloads them as the `keyedmutex-DAW-GE-Proton11-6c-3.tar.gz` release asset
(checksums pinned in `td_lib/runner.py`), on every GPU, replaces the five together and
keeps the stock files as `*.orig`. Only valid for that runner build: `win32u.so` must match the
build's other Wine libraries and wineserver.

### License

DXVK is licensed under the zlib license, dxvk-nvapi under the MIT license, Wine under the
LGPL 2.1 or later. The patches above, the upstream commits and the recipe are the corresponding
source of the binaries.
