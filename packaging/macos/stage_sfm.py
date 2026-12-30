"""Build a relocatable, isolated Python helper for raw-image reconstruction."""

import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
import zipfile


def sign(*paths):
    subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", "--timestamp=none", *paths],
                   check=True)


def stage(app, notices, archive, *wheels):
    app.parent.mkdir(parents=True, exist_ok=True)
    notices.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=app.parent) as temp:
        root = Path(temp)
        # CMake verifies the pinned archives before this script runs.
        subprocess.run(["/usr/bin/tar", "-xzf", archive, "-C", root], check=True)
        bundle = root / app.name
        contents = bundle / "Contents"
        frameworks = contents / "Frameworks"
        frameworks.mkdir(parents=True)
        exe = contents / "MacOS/python3"
        exe.parent.mkdir()
        shutil.copy2(root / "python/bin/python3.13", exe)
        (contents / "Info.plist").write_bytes(plistlib.dumps({
            "CFBundleExecutable": exe.name, "CFBundleName": "PyCOLMAP",
            "CFBundleIdentifier": "io.github.astrofra.harfang-splat-viewer.pycolmap",
            "CFBundlePackageType": "APPL", "CFBundleVersion": "4.2.1",
            "CFBundleShortVersionString": "4.2.1", "LSBackgroundOnly": True,
        }))

        # CPython locates its standard library relative to the executable.
        lib = contents / "Resources/lib/python3.13"
        shutil.copytree(root / "python/lib/python3.13", lib, ignore=shutil.ignore_patterns(
            "site-packages", "ensurepip", "idlelib", "tkinter", "_tkinter.*", "__pycache__", "test", "tests"))
        (contents / "lib").symlink_to("Resources/lib")
        packages = lib / "site-packages"
        for wheel in wheels:
            with zipfile.ZipFile(wheel) as package:
                package.extractall(packages)
        shutil.copy2(lib / "LICENSE.txt", notices / "Python-LICENSE.txt")
        shutil.copy2(next(packages.glob("numpy-*.dist-info/LICENSE.txt")), notices / "NumPy-LICENSE.txt")
        shutil.copy2(next(packages.glob("pycolmap-*.dist-info/licenses/COPYING.txt")), notices / "PyCOLMAP-LICENSE.txt")

        # Keep all native code under Frameworks, with relative links at the
        # import paths. The executable itself is statically linked to Python.
        omp = packages / "pycolmap/.dylibs/libomp.dylib"
        omp.rename(frameworks / omp.name)
        subprocess.run(["/usr/bin/install_name_tool", "-id", "@rpath/libomp.dylib", frameworks / omp.name],
                       check=True)
        for module in lib.rglob("*.so"):
            target = frameworks / module.name
            if target.exists():
                raise RuntimeError(f"Duplicate Python extension: {module.name}")
            module.rename(target)
            module.symlink_to(os.path.relpath(target, module.parent))
        core, = frameworks.glob("_core.*.so")
        subprocess.run(["/usr/bin/install_name_tool", "-change", "@loader_path/.dylibs/libomp.dylib",
                        "@executable_path/../Frameworks/libomp.dylib", core], check=True)
        sign(*frameworks.iterdir())
        sign(bundle)
        if app.exists():
            shutil.rmtree(app)
        bundle.rename(app)


if __name__ == "__main__":
    stage(*(Path(arg).resolve() for arg in sys.argv[1:]))
