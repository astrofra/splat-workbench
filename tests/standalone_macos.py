"""Verify the shipped app without Homebrew, a user Python, or any tool overrides."""

import argparse
import json
import os
from pathlib import Path
import random
import re
import struct
import subprocess
import tempfile
import zlib

from bundled_training import check as check_training, chunk


def check_files(contents):
    helpers = contents / "Helpers"
    worker = helpers / "OpenSplat.app/Contents"
    sfm = helpers / "PyCOLMAP.app/Contents"
    for path in (helpers / "ffmpeg", helpers / "gauss_simplify", worker / "MacOS/opensplat", sfm / "MacOS/python3"):
        if not path.is_file() or not os.access(path, os.X_OK):
            raise SystemExit(f"Missing executable {path}. Run ./rebuild.sh for a standalone release.")
    if not any((worker / "Resources" / name).is_file() for name in ("default.metallib", "gsplat_metal.metal")):
        raise SystemExit("OpenSplat is missing its Metal kernels.")
    for lib in ("libc10", "libomp", "libtorch", "libtorch_cpu"):
        if not (worker / "Frameworks" / (lib + ".dylib")).is_file():
            raise SystemExit(f"Missing OpenSplat library {lib}")
    for name in ("FFmpeg", "x264", "NumPy", "Python", "PyCOLMAP", "OpenSplat/OpenSplat",
                 "OpenSplat/LibTorch", "OpenSplat/OpenCV", "OpenSplat/OpenMP"):
        if not (contents / "Resources/licenses" / (name + "-LICENSE.txt")).is_file():
            raise SystemExit(f"Missing license for {name}")

    # Inspect load commands, not LC_ID_DYLIB (the library's own install name).
    files = []
    for path in contents.rglob("*"):
        if path.is_symlink():
            if not path.exists() or not path.resolve().is_relative_to(contents):
                raise SystemExit(f"Broken or external link: {path}")
        elif path.is_file() and (path.suffix in (".dylib", ".so") or path.parent.name in ("MacOS", "Helpers")):
            files.append(path)
    commands = subprocess.check_output(["/usr/bin/otool", "-arch", "arm64", "-l", *files], text=True)
    for command, path in re.findall(
            r"cmd (LC_(?:LOAD(?:_WEAK)?_DYLIB|REEXPORT_DYLIB|RPATH))\n\s+cmdsize \d+\n\s+(?:path|name) (.*?) \(offset",
            commands):
        if not path.startswith(("/usr/lib/", "/System/Library/", "@loader_path", "@rpath/", "@executable_path/")):
            raise SystemExit(f"Unbundled dependency: {command} {path}")


def make_views(folder):
    # Seven views of textured strips at different depths, with known parallax.
    folder.mkdir()
    rng = random.Random(92187)
    header = chunk(b"IHDR", struct.pack(">IIBBBBB", 512, 384, 8, 2, 0, 0, 0))
    rows = [b"".join(bytes([rng.randrange(256)]) * 6 for _ in range(512)) for _ in range(192)]
    for frame in range(7):
        lines = []
        for y in range(384):
            left = 3 * frame * (40, 22, 32, 14)[y // 96]
            lines.append(b"\0" + rows[y // 2][left:left + 3 * 512])
        payload = chunk(b"IDAT", zlib.compress(b"".join(lines))) + chunk(b"IEND", b"")
        (folder / f"camera{frame}.png").write_bytes(b"\x89PNG\r\n\x1a\n" + header + payload)


def exercise(contents, root, gpu):
    viewer = contents / "MacOS/Splat Workbench"
    helpers = contents / "Helpers"
    os.environ.clear()
    os.environ.update(PATH="/usr/bin:/bin:/usr/sbin:/sbin", HOME=str(root), LC_ALL="C")
    os.chdir(root)
    subprocess.run([viewer, "--check-bundled-trainer"], check=True, timeout=75)
    make_views(root / "images")
    job = dict(version=1, mode="train", images="images", output_dir="out",
               sfm=dict(matching="exhaustive", intrinsics=[420, 420, 256, 192], threads=3, validation_stride=5),
               training=dict(iterations=2, device="cpu", sh_degree=1, downscale=2))
    report = json.loads(subprocess.check_output([viewer, "--train", "-"], input=json.dumps(job),
                                               text=True, timeout=120))
    if report["training"]["backend"] != "CPU" or not Path(report["trained_ply"]).is_file():
        raise RuntimeError("The bundled reconstruction and CPU training pipeline failed")
    print("Bundled PyCOLMAP and CPU training passed", report["sfm"]["registered"], "registered views")
    # Exercise the actual encoder even during a headless release check.
    subprocess.run([helpers / "ffmpeg", "-v", "error", "-f", "rawvideo", "-pixel_format", "rgba",
                    "-video_size", "32x32", "-i", "pipe:0", "-vf", "scale,format=yuv420p,setparams=range=limited",
                    "-c:v", "libx264", "-movflags", "+faststart", "check.mp4"],
                   input=bytes(32 * 32 * 4), check=True, timeout=20)
    if gpu:
        # Render from the installed bundle, including after signing and ZIP extraction.
        modes = ("color", "base", "depth", "sh", "size", "points")
        job = dict(input="@houseplant", output_dir="shaders", width=320, height=240,
                   shots=[dict(name=mode, mode=mode) for mode in modes])
        report = json.loads(subprocess.check_output([viewer, "--render", "-"], input=json.dumps(job),
                                                   text=True, timeout=45))
        frames = json.loads(Path(report["manifest"]).read_text(encoding="utf-8"))["frames"]
        for mode in modes:
            if frames[mode][0]["foreground_pixels"] < 100:
                raise RuntimeError(f"No visible capture in {mode} mode")
        print("Verified bundled shaders for", ", ".join(modes))
        check_training(helpers / "OpenSplat.app/Contents/MacOS/opensplat", "MPS")
        for mode in ("live", "deferred"):
            subprocess.run([viewer, "--smoke-record", mode, root / mode], check=True, timeout=45)
            movie, = (root / mode).glob("*.mp4")
            if movie.stat().st_size < 1024:
                raise RuntimeError(f"Empty {mode} recording")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    parser.add_argument("--files-only", action="store_true")
    parser.add_argument("--gpu", action="store_true")
    args = parser.parse_args()
    contents = args.app.resolve() / "Contents"
    check_files(contents)
    if not args.files_only:
        with tempfile.TemporaryDirectory(prefix="Splat vérification ") as work:
            exercise(contents, Path(work).resolve(), args.gpu)
