# [1.4.0] - 2026-12-30

### Native camera reconstruction

* Full builds for Apple Silicon and Windows x64 include a native C++ worker linked with COLMAP 4.2.1. You can [prepare a project from photos](documentation/Splat-Workbench.md#raw-images) and train a model offline without installing Python, NumPy or PyCOLMAP.
* Existing JSON jobs keep the same options, reconstruction statistics and validation split. Camera reconstruction uses the CPU. OpenSplat still supports Metal on Apple Silicon and CUDA on Windows.
* For lightweight development builds, `VIEWER_SFM` can point to the native Workbench worker. The old `VIEWER_PYTHON` setting is no longer used.
* The full Windows build includes FFmpeg with libx264 for recording and video export. CMake and Inno Setup now build the installer without Python.

# [1.3.1] - 2026-12-30

* **File → Open Recent** remembers the last ten distinct captures you opened, even after you quit. Hover over a file to see its full path. Choose **Clear Recent Files** to empty the list.
* The standalone Apple Silicon app includes FFmpeg for video, OpenSplat for Metal or CPU training, and PyCOLMAP for reconstructing cameras from raw images in training jobs. It runs on macOS 14 or later.

# [1.3.0] - 2026-12-29

### Saved recordings and exports

* Click the folder icon or the **Saved** message in the status bar after recording an MP4 or exporting an HGS2 or PLY file. Finder selects the saved file on macOS. File Explorer opens its folder on Windows.
* The status bar shows the full path when space permits. In a narrow window, hover over the folder icon to read the complete path.
* The window title now shows the Splat Workbench version alongside the capture name.

# [1.2.0] - 2026-12-29

Splat Workbench can now [record a walkthrough](specifications/GUIDE.md#record-a-walkthrough) as you orbit, pan or fly through a capture. The movie contains only the 3D view, with the interface, pointer and rotation guide hidden.

### Viewport recording

* Choose **Real time** to encode frames with FFmpeg as you navigate. If encoding slows down navigation, choose **Deferred** to store the camera path, background and opacity in memory. Workbench renders the movie when you click **Stop**.
* Use **Pause** to stop the recording clock and reframe between shots. **Resume** cuts straight to the new view.
* Recordings keep the initial viewport dimensions even if you resize the window or hide the inspector. Each take gets a unique filename under `Documents/Splat Workbench/Recordings`. Use **Video → Open Recordings Folder** to find it.

### Video output

* Workbench writes silent H.264 MP4 files at 30 fps. Install FFmpeg with `libx264` on `PATH` or set `VIEWER_FFMPEG` to the executable's full path.
* Added [recording tests](tests/recording.py) for both modes. They check frame dimensions, playback duration, colour metadata and preservation of existing movies.

# [1.1.0] - 2026-12-29

Splat Workbench now uses HARFANG 4.0. Binary `.splat` files and Gaussian PLY files share the same default coordinate convention.

**Upgrading existing captures** — Remove any compensating 180° X rotation when reimporting a Y-down `.splat` file. For a binary capture already in HARFANG coordinates, choose **Inspector → Source axes → Y up (RUB)**. Existing HGS2 and SPZ files keep their orientation.

### Capture coordinates

* Binary `.splat` import assumes right/down/forward (RDF) and converts positions and orientations to right/up/back (RUB). Changing **Source axes** reloads the file and resets the camera and optimized preview. Each new file starts with the default.
* Use `--splat-axes rub` on the command line or set `"splat_axes": "rub"` in a [render or evaluation job](documentation/Splat-Workbench.md#binary-splat-coordinates). The manifest records the input axes for replay.
* [Gaussian PLY import and export](documentation/Splat-Workbench.md#gaussian-ply-coordinates) now use RDF for trained models, optimized models and background layers. The conversion rotates directional colour with each Gaussian. Keep the original COLMAP cameras unchanged. Older PLY files exported in project coordinates need conversion or a fresh export.

### Windows installer

* Added [`make-installer.bat`](make-installer.bat) to package the x64 Release build with Inno Setup. The [installer](specifications/WINDOWS.md#windows-installer) includes the runtime libraries, Start menu shortcuts, illustrated PDF guide and Markdown command-line reference.

# [pre-one-click-splat] - 2026-12-21

This development checkpoint marks the change from HARFANG Splat Viewer to Splat Workbench. It adds OpenSplat training, automated quality checks and new ways to navigate a capture.

### Training and evaluation

* Choose **File → Create Gaussian Splat…** to [train a capture](specifications/GUIDE.md#train-a-capture) from calibrated images and sparse points. Workbench runs OpenSplat on a temporary copy of the project. You can keep navigating, follow progress or cancel training.
* Added support for text and binary COLMAP reconstructions. **View → First training camera** recalls the first calibrated view when the model retains its original coordinates.
* Full builds bundle OpenSplat with Metal on Apple Silicon and CUDA on Windows. Lightweight builds can use a separate OpenSplat executable.
* Added [JSON training jobs](documentation/Splat-Workbench.md#training-jobs) for [image sequences](examples/train-images.json) and [prepared projects](examples/train-project.json). Jobs can reconstruct cameras with PyCOLMAP, train and reduce a model, and add a spherical background.
* Quality checks compare calibrated HARFANG renders with reference images. Reports flag blank frames, give PSNR and SSIM for each view and identify the view with the lowest PSNR. Each comparison image shows the reference, the render and the amplified difference.

### Camera controls

* Press **V** to switch between orbit and [Fly](specifications/GUIDE.md#fly-through-a-capture) at the same viewpoint. Move with **WASD**, **ZQSD** or the arrow keys. Scroll to adjust speed and press **I** to toggle inertia.
* Added a fading guide for free trackball rotation and **Y up** and **Z up** turntable modes that keep the horizon level. Double-click the 3D view to restore the initial framing and orientation.
* Fixed vertical dragging in Trackball, Turntable and Pan. Camera drags now continue past the edge of the screen.

### Desktop builds and documentation

* Added [`rebuild.bat`](rebuild.bat) to build, test and install the full Windows application with CUDA. Added the illustrated PDF guide, command-line reference and [training job schema](examples/train.schema.json).

# [0.4.0] - 2026-12-19

HARFANG Splat Viewer opens, inspects and reduces 3D Gaussian splats on macOS and Windows. The bundled *Houseplant* sample by [Marcel Padilla](assets/NOTICE.txt) lets you compare the original 113,648 splats with a 50,000-splat reduction.

### Viewing and optimization

* Open HGS2, binary little-endian Gaussian PLY, headerless SPLAT and SPZ v2/v3 captures. The viewer uses HARFANG's Forward renderer and a Dear ImGui inspector with depth, projected size and spherical harmonics diagnostics.
* Drag to orbit or pan and scroll to zoom. Press **I** to toggle camera inertia or **F** to fit the capture while keeping the current orientation.
* Use [GaussSimplify](specifications/OPTIMIZATION.md) to merge splats or **Uniform** to keep a subset. Set a target count or percentage and adjust the spherical harmonics degree. Each run starts from the original capture.
* Press **C** to compare the original and optimized versions from the same viewpoint. Export either version as HGS2 or Gaussian PLY. The viewer verifies each export and protects existing files.

### Command-line rendering

* Added [JSON render jobs](specifications/RENDER_JOBS.md) for PNG snapshots, image sequences and H.264 video. Run `--render examples/inspect.json` for five diagnostic views or `--render examples/motion.json` for a four-second orbit and a three-frame depth sequence.
* Each frame's entry in `manifest.json` records the camera pose, time, visible bounds and foreground pixel count. The [refocusing example](examples/refocus.py) uses this information to frame a selected pixel in a follow-up render.

### Desktop builds and tests

* Added [`rebuild.sh`](rebuild.sh) for macOS and the [`windows-x64` CMake preset](CMakePresets.json) for Direct3D 11. Both build against the installed HARFANG C++ SDK.
* Added tests for camera controls, optimization and render jobs. The GPU tests also exercise Forward rendering and run a reduction after moving the installed application to a new directory.
