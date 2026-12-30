# Splat Workbench

Splat Workbench uses COLMAP, OpenSplat and HARFANG 3D to [view and optimize](specifications/GUIDE.md) 3D Gaussian splats in HGS2, PLY, SPLAT or SPZ format. Compare the original and optimized versions from the same viewpoint, then export to HGS2 or PLY. [JSON render jobs](specifications/RENDER_JOBS.md) automate PNG snapshots, image sequences and H.264 video.

**[Record a walkthrough](specifications/GUIDE.md#record-a-walkthrough).** Select **Real time** or **Deferred** and click **Record**. Pause to reframe, then resume and click **Stop**. FFmpeg saves a silent 30 fps MP4 at the initial viewport size in `Documents/Splat Workbench/Recordings`. Click the folder icon in the status bar to find the movie.

**HARFANG 4.0** imports binary `.splat` files with the same right/down/forward (RDF) axes as Gaussian PLY. For a capture already in HARFANG coordinates, choose **Inspector → Source axes → Y up (RUB)** or pass `--splat-axes rub`. See [capture coordinates](documentation/Splat-Workbench.md#binary-splat-coordinates) for JSON jobs and migration.

![Splat Workbench showing the optimized Houseplant model and the reduction settings](specifications/screenshots/houseplant-reduced.png)

*[Houseplant by Marcel Padilla](assets/NOTICE.txt), reduced from 113,648 to 50,000 splats.*

Choose **File → Open Recent** to reopen one of your last ten captures. Hover over a filename to see its full path.

Press **V** to [fly through a capture](specifications/GUIDE.md#fly-through-a-capture). Drag to look around and move with **ZQSD** on AZERTY, **WASD** on QWERTY or the arrow keys. Press **V** again to orbit from the same viewpoint.

**File → Create Gaussian Splat…** [trains a Gaussian PLY](specifications/GUIDE.md#train-a-capture) from calibrated images and sparse points. Full builds include OpenSplat with [Metal on Apple Silicon](specifications/GUIDE.md#full-build-on-apple-silicon) or [CUDA on Windows](specifications/WINDOWS.md#full-windows-build-with-cuda). The viewer stays responsive during training.

The [training CLI for AI agents](documentation/Splat-Workbench.md#training-jobs) accepts an image sequence or a prepared project. Run `--train-example` and `--train-schema` to discover the JSON contract. Jobs can reconstruct cameras, train with OpenSplat, reduce the model, add an optional spherical background and score HARFANG renders against reference images.

## Application version

Edit [version.txt](version.txt) at the repository root. Write one numeric `MAJOR.MINOR.PATCH` value without a `v` prefix. The next build automatically picks it up for the window title, About dialog, macOS app and Windows installer. The [guide generator](res/README.md) reads the same file.

## Rebuild on macOS

Run [`./rebuild.sh`](rebuild.sh) on Apple Silicon to build and test the standalone app in `dist/dev/`. It includes FFmpeg with x264, OpenSplat with Metal and CPU support, and a [native COLMAP worker](tools/colmap/main.cpp) for reconstruction from raw images. The app runs on macOS 14 or newer without Homebrew or any separate installations.

Use `./rebuild.sh --light` for a smaller development build. The local [notarization script](specifications/GUIDE.md#notarize-a-macos-release) only accepts standalone builds. See the [build guide](specifications/GUIDE.md#build-on-macos) for build tools and caching.

## Rebuild on Windows

Run [`rebuild.bat`](rebuild.bat) for a clean x64 Release build with native COLMAP, OpenSplat with CUDA and FFmpeg with libx264. The script runs the tests and installs the complete app in `../install/splat-workbench/` beside the HARFANG packages. See the [Windows build guide](specifications/WINDOWS.md#full-windows-build-with-cuda) for prerequisites and path overrides.

Run [`make-installer.bat`](make-installer.bat) to create a [Windows installer](specifications/WINDOWS.md#windows-installer) in `build/package/` with the illustrated PDF guide and Markdown CLI reference.

## Dependencies

- A C++14 compiler and CMake 3.26+, plus Ninja for the [macOS build script](rebuild.sh)
- [HARFANG 4.0 C++ SDK](specifications/INTEGRATION_SDK.md) with Dear ImGui, matching core shaders and the `assetc` toolchain, including `gsplatc` and `gauss_simplify`
- FFmpeg with libx264 for viewport recording and offline video export (included in full Windows and macOS builds)
- [COLMAP 4.2.1](https://github.com/colmap/colmap/tree/4.2.1) for automatic camera reconstruction from raw images. Full macOS and Windows builds include it. No Python installation is needed to run Workbench.
- [OpenSplat](specifications/OPENSPLAT.md) for training, included with `macos-arm64-full` and `windows-x64-full` or supplied separately with the lightweight build
