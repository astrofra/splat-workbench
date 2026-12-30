"""Exercise the actual command-line executable and its JSON contract."""
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

viewer = Path(sys.argv[1]).resolve()


def run(cwd, *args, data=None, code=0, **env):
    result = subprocess.run([str(viewer), *args], input=data, text=True, encoding="utf-8",
                            capture_output=True, timeout=60, cwd=cwd, env={**os.environ, **env})
    assert result.returncode == code, (result.args, result.returncode, result.stdout, result.stderr)
    report = json.loads(result.stdout)
    assert report["ok"] == (code == 0) and (code == 0 or report["error"]), report
    return report


def reject(cwd, **fields):
    job = {"input": "@houseplant", "output_dir": "invalid", "shots": [{"name": "a"}], **fields}
    run(cwd, "--render-json", json.dumps(job), code=2)
    assert not (cwd / "invalid").exists()


def validate(cwd):
    example = subprocess.check_output([str(viewer), "--render-example"], cwd=cwd, timeout=10)
    assert json.loads(example)["input"] == "@houseplant"
    run(cwd, "--render", "-", data="{", code=2)
    run(cwd, "--render", "absent.json", code=1)
    reject(cwd, width=0)
    reject(cwd, splat_axes="rub")
    reject(cwd, input="example.ply", splat_axes="rdf")
    reject(cwd, input="example.splat", splat_axes="xyz")
    reject(cwd, input="example.splat", splat_axes=1)
    for args in (["--splat-axes", "rub"], ["file.spz", "--splat-axes", "rdf"],
                 ["file.splat", "--splat-axes", "unknown"], ["file.splat", "--splat-axes", "rub", "--splat-axes", "rdf"]):
        assert subprocess.run([str(viewer), *args], cwd=cwd, capture_output=True, timeout=10).returncode == 2
    reject(cwd, fps=2.1)
    reject(cwd, shots=[])
    reject(cwd, shots=[{"name": "../unsafe"}])
    reject(cwd, shots=[{"name": "One"}, {"name": "one"}])
    reject(cwd, shots=[{"name": "test", "mode": "typo"}])
    reject(cwd, shots=[{"name": "test", "camera": {"yaw": 2, "eye": [0, 0, 1]}}])
    reject(cwd, shots=[{"name": "test", "camera": {"distance": 1, "zoom": 1}}])
    reject(cwd, shots=[{"name": "test", "clip": [5, 2]}])
    reject(cwd, shots=[{"name": "test", "type": "sequence", "frames": 5, "camera": [{"frame": 0}]}])
    reject(cwd, width=333, shots=[{"name": "test", "type": "video", "frames": 3}])
    reject(cwd, ffmpeg="untrusted program")
    reject(cwd, camera={"up": [0, 0, 1]})
    reject(cwd, camera={"eye": [0, 0, 0], "target": [0, 0, 1], "fov": 60, "intrinsics": [1, 1, .5, .5]})
    reject(cwd, camera={"eye": [0, 0, 0], "target": [0, 0, 1], "intrinsics": [0, 1, .5, .5]})
    print("JSON validation passed.")


def calibrated_view(cwd):
    # Two tiny splats around one known world position, viewed by an off-axis COLMAP camera.
    fields = "x y z nx ny nz f_dc_0 f_dc_1 f_dc_2 opacity scale_0 scale_1 scale_2 rot_0 rot_1 rot_2 rot_3"
    header = "ply\nformat binary_little_endian 1.0\nelement vertex 2\n"
    header += "".join(f"property float {name}\n" for name in fields.split()) + "end_header\n"
    # PLY is RDF. The calibrated project point is (.5, -.25, +z).
    vertices = b"".join(struct.pack("<17f", .5, .25, -z, 0, 0, 0, 2, 2, 2, 5, -4, -4, -4, 1, 0, 0, 0)
                        for z in (4.99, 5.01))
    (cwd / "projection.ply").write_bytes(header.encode() + vertices)
    camera = {"eye": [0, 0, 0], "target": [0, 0, 5], "up": [0, -1, 0], "flip_x": True,
              "intrinsics": [.8, .9, .3, .65]}
    front = {"eye": [0, 0, 10], "target": [0, 0, 5], "intrinsics": [.8, .9, .5, .5]}
    job = {"input": "projection.ply", "output_dir": "calibrated", "width": 256, "height": 200,
           "background": [0, 0, 0], "clip": [.01, 100], "camera": camera,
           "shots": [{"name": "view"}, {"name": "front", "camera": front},
                     {"name": "reverse", "camera": dict(front, flip_x=False)}]}
    report = run(cwd, "--render", "-", data=json.dumps(job))
    frames = json.loads(Path(report["manifest"]).read_bytes())["frames"]
    frame = frames["view"][0]
    assert frame["flip_x"] and frame["up"] == camera["up"] and len(frame["intrinsics"]) == 4
    left, top, right, bottom = frame["bounds_px"]
    assert abs((left + right) / 2 - 256 * (.3 + .8 * .5 / 5)) < 1
    assert abs((top + bottom) / 2 - 200 * (.65 - .9 * .25 / 5)) < 1
    # From +Z the RDF test point must be on the right and below center.
    for name, sign in (("front", 1), ("reverse", -1)):
        view = frames[name][0]
        assert view["flip_x"] == (sign == 1)
        left, top, right, bottom = view["bounds_px"]
        assert abs((left + right) / 2 - 256 * (.5 + sign * .8 * .5 / 5)) < 1
        assert abs((top + bottom) / 2 - 200 * (.5 + .9 * .25 / 5)) < 1

    # The same asymmetric point in either headerless source frame must project at the same pixel.
    for axes, sign in (("rdf", -1), ("rub", 1)):
        path = cwd / (axes + ".SPLAT")
        path.write_bytes(b"".join(struct.pack("<6f8B", .5, -.25 * sign, z * sign, .02, .02, .02,
                                              255, 255, 255, 255, 255, 128, 128, 128) for z in (4.99, 5.01)))
        job.update(input=path.name, output_dir=axes)
        if axes == "rub":
            job["splat_axes"] = axes
        report = run(cwd, "--render", "-", data=json.dumps(job))
        manifest = json.loads(Path(report["manifest"]).read_bytes())
        assert report["splat_axes"] == manifest["splat_axes"] == axes
        assert report["capture"]["center"] == [.5, -.25, 5]
        assert not report["outputs"][0]["blank_frames"]
        helper = Path(__file__).resolve().parents[1] / "examples/refocus.py"
        detail = subprocess.check_output([sys.executable, str(helper), report["manifest"], "view",
                                          "88", "121", "detail"], cwd=cwd, timeout=10)
        assert json.loads(detail)["splat_axes"] == axes
    assert (cwd / "rdf/view.png").read_bytes() == (cwd / "rub/view.png").read_bytes()
    # Before Workbench 1.1 the viewer treated raw .splat data as already Y-up.
    del manifest["splat_axes"]
    legacy = cwd / "legacy.json"
    legacy.write_text(json.dumps(manifest))
    detail = subprocess.check_output([sys.executable, str(helper), str(legacy), "view",
                                      "88", "121", "detail"], cwd=cwd, timeout=10)
    assert json.loads(detail)["splat_axes"] == "rub"


def snapshots(cwd):
    calibrated_view(cwd)
    folder = cwd / "Scène test"
    folder.mkdir()
    shots = [{"name": mode, "mode": mode} for mode in ("color", "depth", "sh", "size", "base", "points")]
    shots += [{"name": "blank", "camera": {"eye": [0, 0, -5], "target": [0, 0, -6]}},
              {"name": "orbit", "type": "sequence", "frames": 3,
               "camera": [{"frame": 0}, {"frame": 2, "yaw": 90}]}]
    job = {"input": "@houseplant", "output_dir": "Résultat", "width": 321, "height": 197,
           "background": [0.8, 0.12, 0.3], "shots": shots}
    config = folder / "angles.json"
    config.write_text(json.dumps(job))
    report = run(cwd, "--render", str(config.relative_to(cwd)))
    output = folder / job["output_dir"]
    assert Path(report["manifest"]) == output / "manifest.json"
    manifest = json.loads(Path(report["manifest"]).read_text(encoding="utf-8"))
    frames = manifest["frames"]
    assert report["capture"]["splats"] == 113648
    assert len(report["outputs"]) == len(shots)
    original = (output / "color.png").read_bytes()
    assert original[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", original[16:24]) == (321, 197)
    assert frames["blank"][0]["bounds_px"] is None, frames["blank"]
    for mode in ("depth", "sh", "size", "base", "color", "points"):
        assert frames[mode][0]["foreground_pixels"] > 100, frames[mode]
    assert original == (output / "base.png").read_bytes()  # Houseplant is SH0.
    assert len({(output / (s + ".png")).read_bytes() for s in ("color", "depth", "sh", "size")}) == 4
    assert sorted(f.name for f in (output / "orbit").iterdir()) == ["000000.png", "000001.png", "000002.png"]
    assert original == (output / "orbit/000000.png").read_bytes()
    assert original != (output / "orbit/000002.png").read_bytes()
    assert frames["orbit"][0]["eye"][2] > report["capture"]["center"][2]
    assert frames["orbit"][1]["eye"][0] > 0 and abs(frames["orbit"][2]["eye"][2]) < 0.001
    run(cwd, "--render", str(config), code=1)
    assert original == (output / "color.png").read_bytes()

    pose = frames["orbit"][1]
    assert Path(pose["path"]) == output / "orbit/000001.png"
    job.update(output_dir="replay", camera={k: pose[k] for k in ("eye", "target", "fov")},
               clip=pose["clip"], shots=[{"name": "same"}, {"name": "alternate", "mode": "depth"}])
    run(cwd, "--render", "-", data=json.dumps(job))
    assert (cwd / "replay/same.png").read_bytes() == (output / "orbit/000001.png").read_bytes()

    # At yaw 90 the camera looks along -X. Screen right is -Z in a RUB project.
    helper = Path(__file__).resolve().parents[1] / "examples/refocus.py"
    aimed = subprocess.check_output([sys.executable, str(helper), report["manifest"], "orbit",
                                     "178", "89", "detail", "--frame", "2"], cwd=cwd, timeout=10)
    camera = json.loads(aimed)["camera"]
    assert camera["eye"] == frames["orbit"][2]["eye"] and camera["fov"] == 30
    assert camera["flip_x"] and camera["target"][1] > 0 and camera["target"][2] < 0
    detail = run(cwd, "--render", "-", data=aimed.decode("utf-8"))
    assert len(detail["outputs"]) == 4 and all(s["blank_frames"] == 0 for s in detail["outputs"])

    job.update(output_dir="invalid", shots=[{"name": "a", "camera": {"eye": [0, 0, 0], "target": [0, 0, 0]}}])
    run(cwd, "--render-json", json.dumps(job), code=2)
    assert not (cwd / "invalid").exists()
    print("Offscreen capture, diagnostic shaders, sequence, replay and overwrite protection passed.")


def video(cwd):
    job = {"input": "@houseplant", "output_dir": "Production été", "width": 320, "height": 180, "fps": 12,
           "shots": [{"name": "previous"}, {"name": "motion", "type": "video", "frames": 6,
                     "camera": [{"frame": 0, "yaw": -10}, {"frame": 2}, {"frame": 5, "yaw": 15}]}]}
    data = json.dumps(job)
    failures = [str(cwd / "missing-ffmpeg")]
    if Path("/usr/bin/false").exists():
        failures.append("/usr/bin/false")
    for program in failures:
        run(cwd, "--render", "-", data=data, code=1, VIEWER_FFMPEG=program)
        assert not (cwd / job["output_dir"]).exists() and not list(cwd.glob(".splat-workbench-*"))
    ffmpeg, probe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg or not probe or "libx264 " not in subprocess.check_output(
            [ffmpeg, "-hide_banner", "-encoders"], text=True):
        print("Skipping MP4 success check. FFmpeg with libx264 and ffprobe are required.")
        return
    bundled = ((viewer.parent / "tools/ffmpeg.exe").is_file() if os.name == "nt"
               else (viewer.parent.parent / "Helpers/ffmpeg").is_file())
    report = run(cwd, "--render-json", data, VIEWER_FFMPEG="" if bundled else ffmpeg)
    movie = report["outputs"][1]["path"]
    stream = json.loads(subprocess.check_output([probe, "-v", "error", "-show_streams", "-of", "json", movie]))["streams"][0]
    assert stream["codec_name"] == "h264" and stream["pix_fmt"] == "yuv420p"
    assert (stream["width"], stream["height"]) == (320, 180)
    assert stream["avg_frame_rate"] == "12/1" and int(stream["nb_frames"]) == 6 and float(stream["duration"]) == 0.5
    subprocess.run([ffmpeg, "-v", "error", "-xerror", "-i", movie, "-f", "null", "-"], check=True, timeout=30)
    print("FFmpeg failure cleanup and H.264 stream checks passed.")


with tempfile.TemporaryDirectory() as work:
    root = Path(work).resolve()
    validate(root)
    if "--gpu" in sys.argv:
        snapshots(root)
        video(root)
