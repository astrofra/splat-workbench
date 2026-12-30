"""Exercise the training protocol offline with synthetic projects and images."""

import json
import math
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time

from bundled_training import make_views, scene


exe = str(Path(sys.argv[1]).resolve())
env = dict(os.environ)
env.pop("VIEWER_OPENSPLAT", None)
env.pop("VIEWER_SFM", None)
env["VIEWER_PYTHON"] = "unused-legacy-interpreter"
if os.name == "nt" and "--bundled" in sys.argv:
    # Run the viewer and its workers without development tools on PATH.
    env["PATH"] = str(Path(os.environ["SystemRoot"]) / "System32")


def invoke(*args, expected=0, stdin=None):
    process = subprocess.run([exe, *args], input=stdin, env=env, capture_output=True, timeout=90)
    assert process.returncode == expected, (args, process.returncode, process.stderr[-800:], process.stdout[-800:])
    result = json.loads(process.stdout)
    if "ok" in result:
        assert result["ok"] == (expected == 0) and result["exit_code"] == expected
        if result.get("manifest"):
            assert result == json.loads(Path(result["manifest"]).read_text(encoding="utf-8"))
            events = [json.loads(e) for e in Path(result["events"]).read_bytes().splitlines()]
            assert events[-1]["exit_code"] == expected
    return result


def job(spec, expected=0):
    return invoke("--train", "-", expected=expected, stdin=json.dumps(spec).encode())


def check_layer(bg):
    header, data = Path(bg["layer"]).read_bytes().split(b"end_header\n", 1)
    assert b"element vertex 256\n" in header and len(data) == 256 * 68
    assert bg["count"] == bg["measured"] + bg["extrapolated"] and 0 < bg["coverage"] < 1
    for row in struct.iter_unpack("<17f", data):
        assert all(map(math.isfinite, row))
        x, y, z = bg["center"]
        p = [a - b for a, b in zip(row, (x, -y, -z))]
        assert abs(math.sqrt(sum(x * x for x in p)) - bg["radius"]) < 1e-4
        assert row[10] == row[11] and row[12] < row[10]
        # Check that the narrow Gaussian axis is normal to the sphere.
        w, x, y, z = row[13:]
        axis = (2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x*x + y*y))
        assert abs(sum(a * b for a, b in zip(p, axis)) / bg["radius"] - 1) < 1e-5


def evaluate_splat(root, project):
    model = root / "already-up.splat"
    model.write_bytes(b"".join(struct.pack("<6f8B", x, .25, 5, .15, .1, .05,
                                           255, 128, 64, 255, 255, 128, 128, 128) for x in (-.5, .5)))
    base = dict(mode="evaluate", project=str(project), model=str(model), splat_axes="rub")
    if "--gpu" in sys.argv:
        base["quality"] = {"width": 64, "views": 1}
    result = job(dict(base, output_dir=str(root / "direct"), export_hgs=True))
    assert result["splat_axes"] == "rub" and Path(result["hgs"]).is_file()
    assert json.loads((root / "direct/job.json").read_bytes())["splat_axes"] == "rub"
    if "--gpu" in sys.argv:
        replay = json.loads(Path(result["quality"]["render_job"]).read_bytes())
        assert replay["splat_axes"] == "rub" and result["quality"]["blank_views"] == 0
    for step, settings in (("optimization", {"method": "uniform", "quantized": False}),
                           ("background", {"radius": 30, "count": 256})):
        result = job({**base, "output_dir": str(root / step), step: settings})
        assert result["splat_axes"] == "rub" and result["ply_coordinate_system"] == "RDF"
        row = Path(result["model"]).read_bytes().split(b"end_header\n", 1)[1]
        assert struct.unpack_from("<3f", row) == (-.5, -.25, -5)
        if "--gpu" in sys.argv:
            assert "splat_axes" not in json.loads(Path(result["quality"]["render_job"]).read_bytes())


def reconstruct(root):
    images = root / "Vues de test"
    make_views(images)
    spec = dict(images=str(images), mode="prepare", output_dir=str(root / "calibré"),
                sfm=dict(intrinsics=[420, 420, 256, 192], threads=3, matching="sequential",
                         overlap=6, stride=2, validation_stride=4))
    # Interleave invalid images. Only the seven even-indexed views should be read.
    for i in range(7):
        (images / f"camera{i}a.png").write_bytes(b"skipped")
    report = job(spec)
    stats = report["sfm"]
    assert stats["images"] == stats["registered"] == 7 and stats["unregistered"] == [], stats
    assert stats["version"] == "4.2.1" and stats["features_device"] == "CPU"
    assert stats["points"] > 0 and math.isfinite(stats["reprojection_error_px"])
    assert stats["validation_images"] == ["camera3.png"]
    assert Path(report["sfm_log"]).stat().st_size > 0
    project = Path(report["project"])
    assert (project / "validation/images/camera3.png").is_file()
    assert not (project / "images/camera3.png").exists()
    assert len(list((project / "images").iterdir())) == 6
    assert not list(project.parent.glob(".splat-workbench-*"))
    assert sorted(p.name for p in images.iterdir()) == sorted(
        f"camera{i}{suffix}.png" for i in range(7) for suffix in ("", "a"))
    bad = job(dict(spec, output_dir=str(root / "few"), sfm={"stride": 10}), 1)
    assert "at least three" in bad["error"] and not (root / "few/project").exists()
    # Cancel while COLMAP owns an open database. A partial project must never
    # become visible and the worker must release all SQLite files before exit.
    output = root / "cancelled"
    interrupt = dict(spec, output_dir=str(output), sfm=dict(spec["sfm"], threads=1))
    with subprocess.Popen([exe, "--train-json", json.dumps(interrupt)], env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
        try:
            deadline = time.monotonic() + 30
            while process.poll() is None and time.monotonic() < deadline:
                if list(output.glob(".splat-workbench-*/features.db")):
                    (output / "cancel").touch()
                    break
                time.sleep(.01)
            out, err = process.communicate(timeout=20)
            assert process.returncode == 4 and json.loads(out)["exit_code"] == 4, (out, err)
        finally:
            if process.poll() is None:
                process.kill()
    assert not (output / "project").exists() and not list(output.glob(".splat-workbench-*"))
    if os.name != "nt":
        (images / "outside.png").symlink_to(project / "images/camera1.png")
        bad = job(dict(spec, output_dir=str(root / "escape")), 1)
        assert "outside the sequence" in bad["error"]


def run(root):
    project = root / "création"
    scene(project)
    scene(project / "validation")
    (project / "validation" / "points3D.bin").unlink()
    schema = invoke("--train-schema")
    sample = invoke("--train-example")
    assert schema["properties"]["version"]["const"] == sample["version"] == 1
    assert schema["properties"]["splat_axes"]["enum"] == ["rdf", "rub"]
    assert "validation_stride" in schema["properties"]["sfm"]["properties"]
    inspect = {"mode": "inspect", "project": project.name}
    path = root / "inspect.json"
    path.write_text(json.dumps(inspect, ensure_ascii=False), encoding="utf-8")
    info = invoke("--train", str(path))
    assert info["ply_coordinate_system"] == "RDF"
    assert info["dataset"]["images"] == 2 and info["dataset"]["validation_available"]
    base = {"project": str(project), "output_dir": str(root / "result")}
    invoke("--train-json", "{", expected=2)
    invoke("--train-json", json.dumps(dict(inspect, plugin="unsafe")), expected=2)
    for invalid in [dict(images="also-images"), dict(version=2), dict(training={"downscale": 3}),
                    dict(quality={"views": 129}), dict(background={}), dict(output_dir=str(project / "out")),
                    dict(training={"center": True}, quality={}), dict(mode="evaluate"), dict(splat_axes="rub"),
                    dict(mode="evaluate", model="a.ply", splat_axes="rdf"),
                    dict(mode="evaluate", model="a.splat", splat_axes="bad")]:
        job(dict(base, **invalid), 2)
    assert not (project / "out").exists() and not (root / "result").exists()
    job(dict(base, output_dir=str(project.parent)), 1)
    job(dict(base, background={"radius": 0.1}, output_dir=str(root / "small")), 1)
    evaluate_splat(root, project)
    if "--bundled" not in sys.argv:
        return
    reconstruct(root)
    assert info["trainer"]["available"] and info["trainer"]["bundled"]
    trained = job(dict(base, training={"device": "cpu", "iterations": 2, "sh_degree": 1}))
    assert trained["training"]["backend"] == "CPU" and trained["capture"]["splats"] == 256
    assert Path(trained["trained_ply"]).is_file()
    assert trained["ply_coordinate_system"] == "RDF"
    evaluation = dict(base, mode="evaluate", model=trained["model"], output_dir=str(root / "sphere"),
                      background={"radius": 30, "center": [0, 0, 1], "count": 256}, export_hgs=True,
                      optimization={"method": "uniform", "max_splats": 128, "sh_degree": 0})
    result = job(evaluation)
    assert result["capture"]["splats"] == 384 and result["capture"]["sh_degree"] == 0
    assert Path(result["hgs"]).is_file() and Path(result["optimized_ply"]).is_file()
    assert result["ply_coordinate_system"] == "RDF"
    check_layer(result["background"])
    job(evaluation, 1)
    if "--gpu" in sys.argv:
        qa = job(dict(base, mode="evaluate", model=result["model"], output_dir=str(root / "rejected"),
                      quality={"min_psnr_db": 120, "width": 64, "views": 2}), 3)["quality"]
        assert not qa["passed"] and qa["split"] == "validation" and qa["views"] == 2
        assert 0 < qa["mean_psnr_db"] < 120 and -1 <= qa["mean_ssim"] <= 1
        assert Path(qa["frames"][0]["comparison"]).is_file()
        assert json.loads(Path(qa["render_job"]).read_bytes())["shots"][0]["camera"]["flip_x"]


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp).resolve())
