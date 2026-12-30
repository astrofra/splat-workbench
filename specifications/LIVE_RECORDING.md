# Viewport recording with FFmpeg

Splat Workbench records interactive navigation as a silent H.264 MP4. See [Record a walkthrough](GUIDE.md#record-a-walkthrough) for setup and controls. [JSON render jobs](RENDER_JOBS.md) remain available for repeatable offline shots.

## Controls

| Action | macOS | Windows |
| --- | --- | --- |
| Record or stop and save | Cmd+Shift+R | Ctrl+Shift+R |
| Pause or resume | Cmd+Shift+P | Ctrl+Shift+P |

The **Video** menu stays available when the window is too narrow for the recorder bar. Select a mode before starting. The timer shows active recording time. Hover over it to see the movie dimensions and repeated frame count.

- **Real time** sends frames to FFmpeg on a worker thread while you navigate.
- **Deferred** samples the camera view and projection, background and opacity in memory. It sends no frames to FFmpeg during navigation. After **Stop**, the viewer renders the stored sequence with the same capture and display settings. The camera path lasts for the current take only.
- **Pause** freezes the clock. You can move the camera to the start of the next shot. **Resume** continues with the new view. Stopping while paused keeps the footage up to the pause.
- **Stop** fixes the duration and starts finalization. Closing the window also stops and saves. **Cancel** during export discards the current take.

Opening another capture, changing source axes, switching between versions, optimization, training, model export and switching display mode are disabled during a take and its export. Orbit, zoom, pan, Fly, framing and inertia remain available during capture.

## Picture and destination

The movie starts at the current 3D viewport size in physical pixels, including HiDPI scaling. Window resizing and inspector visibility change only the fitted preview. Padding outside that preview, menus, the inspector, the rotation guide, dialogs and the cursor stay outside the movie.

The default location is `Splat Workbench/Recordings` inside the user's Documents folder. On Windows the viewer uses the system Documents known folder, including redirection. **Video → Open Recordings Folder** opens the folder and selects the last saved file on macOS. The **Saved** message shows the full path when it fits. Click the folder icon or the message to reveal the movie. The name combines the capture stem and local date and time. A numeric suffix avoids collisions.

FFmpeg runs as a separate process. Full builds use `Contents/Helpers/ffmpeg` on macOS and `tools/ffmpeg.exe` on Windows. Both include libx264. Set `VIEWER_FFMPEG` to an absolute path to override it. Lightweight builds search `PATH`. The lightweight Mac build also searches `/opt/homebrew/bin` and `/usr/local/bin`. Both capture modes launch the encoder at the start to detect a missing executable immediately. Only the worker writes to its input pipe.

| Setting | Value |
| --- | --- |
| Input | Top-down RGBA8 from the Forward color attachment |
| Output | MP4, H.264 via libx264, 30 fps, CRF 18, veryfast preset, faststart |
| Chroma | 8-bit yuv420p for even dimensions, yuv444p if either dimension is odd |
| Color | Limited range, BT.709 matrix and primaries, sRGB transfer |

Some hardware players cannot decode H.264 4:4:4. Resize the viewport to even pixel dimensions before starting for widest compatibility.

## Rendering and timing

```text
Camera and scene → Forward rendering at the initial viewport size
                   ├─ fitted preview → ImGui → window
                   └─ asynchronous GPU copy → bounded queue → FFmpeg → temporary MP4
```

[The recorder](../src/recorder.cpp) uses a single-sample RGBA8 framebuffer and D32F depth attachment. The viewer calls the Gaussian overload of `hg::SubmitSceneToPipeline` with that framebuffer, a zero-origin rectangle and the recording aspect ratio. It maps gestures to the preview and submits ImGui after the scene and copy views.

The render thread checks GPU capabilities before starting. Four slots share the work of GPU readback, queued writes and retention of the last picture. Each slot contains an RGBA8 staging texture and a tightly packed CPU buffer. The CPU picture budget is four times width × height × 4 bytes, about 31.6 MiB at 1080p. A slot stays alive until `bgfx::readTexture` completes and the encoder releases it, including on cancellation.

A monotonic clock measures active time independently of simulation time. Samples carry a frame index at 30 Hz. The first index is zero. When the live queue is full the renderer skips a sample. The writer repeats the previous image to fill gaps and the tail up to the stop time. Deferred replay waits for a slot before advancing. The final length is the active duration rounded up to a whole frame, with at least one frame.

[The encoder](../src/video.cpp) starts FFmpeg directly with a [rawvideo](https://ffmpeg.org/ffmpeg-formats.html#rawvideo) input [pipe](https://ffmpeg.org/ffmpeg-protocols.html#pipe). The [filters](https://ffmpeg.org/ffmpeg-filters.html#setparams) convert and tag color before [libx264](https://ffmpeg.org/ffmpeg-codecs.html#libx264_002c-libx264rgb) encodes the output. The UI can interrupt a blocked write or finalization. A write taking more than 10 seconds or finalization taking more than 30 seconds triggers an error.

The writer closes the pipe and waits for FFmpeg to exit successfully with a nonempty file. A same-directory atomic rename publishes the completed movie without replacing an existing file. If publication fails, the error shows the location of the completed temporary file. Encoding errors and cancellation clean up the temporary directory.

## Verification

Run the following commands from the repository root on macOS after rebuilding.

```sh
viewer="$PWD/dist/dev/Splat Workbench.app/Contents/MacOS/Splat Workbench"
work="$(mktemp -d)"
"$viewer" --smoke-record live "$work/live"
"$viewer" --smoke-record deferred "$work/deferred"
python3 tests/recording.py "$viewer"
```

With GPU tests and Python enabled, CTest runs [recording](../tests/recording.py). The live test clicks the toolbar buttons when they are visible. The deferred test uses keyboard shortcuts. Both pause, resize the window, resume and stop. They check the window title and click the folder icon in wide and compact layouts, verifying the target without launching a file manager. With FFmpeg, libx264 and ffprobe available, the test probes both movies and decodes every frame. It checks timing, dimensions, motion, color metadata, borders, absence of the pause-only background, existing files and temporary-file cleanup. Failure cases include an unavailable executable and an early encoder exit on macOS.

On macOS arm64 with Metal, the installed viewer produced 37 frames at 1752 × 1358 in each mode. Both MP4 files decoded to the end. A separate test with a stalled encoder triggered the write timeout and left no partial movie.

For manual testing, record a longer SH3 walkthrough with inertia on and off. Check orientation and color against the preview, hide the inspector, switch between orbit and Fly, stop while paused, cancel an export and start a second take. Repeat on Metal and Direct3D 11.
