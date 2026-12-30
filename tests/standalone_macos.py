"""Verify the shipped app without Homebrew, a user Python, or any tool overrides."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from bundled_training import check as check_training, make_views


def check_files(contents):
    helpers = contents / "Helpers"
    worker = helpers / "OpenSplat.app/Contents"
    for path in (helpers / "ffmpeg", helpers / "gauss_simplify", worker / "MacOS/opensplat", helpers / "splat-sfm"):
        if not path.is_file() or not os.access(path, os.X_OK):
            raise SystemExit(f"Missing executable {path}. Run ./rebuild.sh for a standalone release.")
    if not any((worker / "Resources" / name).is_file() for name in ("default.metallib", "gsplat_metal.metal")):
        raise SystemExit("OpenSplat is missing its Metal kernels.")
    for lib in ("libc10", "libomp", "libtorch", "libtorch_cpu"):
        if not (worker / "Frameworks" / (lib + ".dylib")).is_file():
            raise SystemExit(f"Missing OpenSplat library {lib}")
    for file in ("COPYING.txt", "VLFeat.txt", "Faiss.txt", "PoseLib.txt", "ceres.txt", "openimageio.txt"):
        if not (contents / "Resources/licenses/COLMAP" / file).is_file():
            raise SystemExit(f"Missing COLMAP license for {file}")
    for name in ("FFmpeg", "x264", "OpenSplat/OpenSplat",
                 "OpenSplat/LibTorch", "OpenSplat/OpenCV", "OpenSplat/OpenMP"):
        if not (contents / "Resources/licenses" / (name + "-LICENSE.txt")).is_file():
            raise SystemExit(f"Missing license for {name}")

    # Inspect load commands, not LC_ID_DYLIB (the library's own install name).
    files = []
    for path in contents.rglob("*"):
        if path.suffix in (".py", ".pyc") or path.name.lower().startswith(("python", "pycolmap", "libpython")):
            raise SystemExit(f"Unexpected Python payload in the application: {path}")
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
    sfm = report["sfm"]
    if (sfm["version"] != "4.2.1" or sfm["registered"] != 7 or sfm["features_device"] != "CPU"
            or sfm["validation_images"] != ["camera4.png"] or report["dataset"]["images"] != 6):
        raise RuntimeError(f"Unexpected native COLMAP reconstruction: {sfm}")
    print("Bundled COLMAP and CPU training passed", sfm["registered"], "registered views")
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
