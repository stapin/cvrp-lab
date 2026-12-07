"""Build the optional CPython accelerator on macOS/Linux without PyPI."""
import os
from pathlib import Path
import shlex
import subprocess
import sys
import sysconfig

root = Path(__file__).resolve().parents[1]
suffix = sysconfig.get_config_var("EXT_SUFFIX")
if sys.platform not in {"darwin", "linux"}:
    raise SystemExit("Use the Python backend or build the extension with a C++17 compiler.")
compiler = shlex.split(os.environ.get("CXX") or sysconfig.get_config_var("CXX") or "c++")
flags = ["-O3", "-std=c++17", "-shared", "-fPIC"]
if sys.platform == "darwin":
    flags += ["-undefined", "dynamic_lookup"]
subprocess.run(
    compiler + flags + ["-I", sysconfig.get_path("include"),
        str(root / "CVRP/cpp/split_fast.cpp"),
        "-o", str(root / f"CVRP/_split_fast{suffix}")],
    check=True,
)
