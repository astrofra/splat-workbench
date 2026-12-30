"""Exercise the desktop recorder, GPU readback, pause, resize and MP4 publication."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


viewer = Path(sys.argv[1]).resolve()
ffmpeg = shutil.which("ffmpeg")
ffprobe = shutil.which("ffprobe")


def record(folder, mode, encoder, success=True):
    result = subprocess.run([str(viewer), "--smoke-record", mode, str(folder)], cwd=folder.parent,
                            capture_output=True, timeout=35, env={**os.environ, "VIEWER_FFMPEG": str(encoder)})
    assert result.returncode == (0 if success else 1), (result.returncode, result.stdout, result.stderr)
    if not success:
        assert not list(folder.iterdir()), folder
        assert b"FFmpeg" in result.stderr, result.stderr
        return
    match = re.search(rb"Recorder: (\d+)x(\d+) ([\d.]+) active seconds", result.stdout)
    assert match, result.stdout
    version = (Path(__file__).resolve().parents[1] / "version.txt").read_bytes().strip()
    assert b"Window: plant.hgs - Splat Workbench " + version in result.stdout.splitlines(), result.stdout
    saved = re.search(rb"Video saved: (.+\.mp4)", result.stdout)
    assert saved and b"Reveal: " + saved[1] in result.stdout, result.stdout
    return int(match[1]), int(match[2]), float(match[3])


def check_video(path, width, height, elapsed):
    report = subprocess.check_output([ffprobe, "-v", "error", "-count_frames", "-show_streams", "-of", "json",
                                      str(path)], timeout=15)
    stream, = json.loads(report)["streams"]
    assert stream["codec_name"] == "h264" and stream["avg_frame_rate"] == "30/1", stream
    assert (stream["width"], stream["height"]) == (width, height), stream
    assert stream["pix_fmt"] == ("yuv444p" if width % 2 or height % 2 else "yuv420p"), stream
    assert stream["color_space"] == "bt709" and stream["color_range"] == "tv", stream
    assert stream["color_transfer"] == "iec61966-2-1", stream
    count = int(stream["nb_read_frames"])
    assert elapsed >= 1.2 and abs(count - elapsed * 30) <= 1.001, (elapsed, count)
    assert abs(float(stream["duration"]) - elapsed) < 1 / 30 + .0001, stream

    raw = subprocess.check_output([ffmpeg, "-v", "error", "-xerror", "-i", str(path), "-vf", "scale=96:72",
                                   "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], timeout=15)
    size = 96 * 72 * 3
    assert len(raw) == count * size
    for i in range(0, len(raw), size):
        frame = raw[i:i + size]
        # The menu/status bars and the nearly white background used only during Pause must be absent.
        border = frame[:96 * 3] + frame[-96 * 3:]
        assert min(border) > 20 and max(border) < 45 and max(frame) > 175, i // size
    assert sum(abs(a - b) for a, b in zip(raw[:size], raw[-size:])) > size, "Stationary camera"


with tempfile.TemporaryDirectory() as work:
    root = Path(work).resolve()
    record(root / "missing", "live", root / "no ffmpeg here", success=False)
    if sys.platform == "darwin":
        record(root / "early exit", "live", "/usr/bin/false", success=False)
    if not ffmpeg or not ffprobe or b" libx264 " not in subprocess.check_output(
            [ffmpeg, "-hide_banner", "-encoders"], timeout=10):
        print("Video verification requires FFmpeg with libx264 and ffprobe.")
        sys.exit(77)
    for mode in ("live", "deferred"):
        folder = root / ("Prise été " + mode)
        folder.mkdir()
        existing = folder / "existing.mp4"
        existing.write_bytes(b"untouched")
        # Use the packaged encoder by default and the host tools only to decode.
        bundled = ((viewer.parent / "tools/ffmpeg.exe").is_file() if os.name == "nt"
                   else (viewer.parent.parent / "Helpers/ffmpeg").is_file())
        info = record(folder, mode, "" if bundled else ffmpeg)
        assert existing.read_bytes() == b"untouched"
        video, = set(folder.iterdir()) - {existing}
        assert video.suffix == ".mp4"
        check_video(video, *info)
