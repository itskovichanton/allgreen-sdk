"""Put the mybootstrap packages into this distribution at build time.

Those libraries live in public GitHub repositories and are not published on
PyPI. A wheel uploaded to PyPI cannot depend on a git URL, so the build copies
each package into this wheel under ``src/``. ``pip install`` then installs one
project and does not look up ``mybootstrap_*`` on PyPI.
"""

import subprocess
from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface

REPOS = {
    "pycore": "mybootstrap_core_itskovichanton",
    "pyioc": "mybootstrap_ioc_itskovichanton",
    "pymvc": "mybootstrap_mvc_itskovichanton",
    "pymvc-fastapi": "mybootstrap_mvc_fastapi_itskovichanton",
    "pyauth": "mybootstrap_pyauth_itskovichanton",
}


class CustomBuildHook(BuildHookInterface):
    def initialize(self, version, build_data):
        root = Path(self.root)
        vendor = root / ".vendor"
        vendor.mkdir(exist_ok=True)
        include = build_data.setdefault("force_include", {})
        for repo, package in REPOS.items():
            dest = vendor / repo
            if not (dest / "src" / package).is_dir():
                if dest.exists():
                    subprocess.check_call(["git", "-C", str(dest), "pull", "--ff-only"])
                else:
                    subprocess.check_call(
                        [
                            "git",
                            "clone",
                            "--depth",
                            "1",
                            f"https://github.com/itskovichanton/{repo}.git",
                            str(dest),
                        ]
                    )
            src = dest / "src" / package
            if not src.is_dir():
                raise RuntimeError(f"{repo} has no src/{package}")
            include[str(src)] = f"src/{package}"
