"""Names and compiler options shared by the runtime and local builds."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

PORTABLE = os.getenv("SWAT3_PORTABLE") == "1"
if PORTABLE and sys.platform == "win32" and os.getenv("SWAT3_RUNTIME_DLL_DIR"):
    dll_directory = os.add_dll_directory(os.environ["SWAT3_RUNTIME_DLL_DIR"])

SUFFIX = {"darwin": ".dylib", "win32": ".dll"}.get(sys.platform, ".so")


def library(name):
    return name + SUFFIX


def runtime_library(name):
    if PORTABLE and sys.platform == "darwin":
        name = "portable-" + name
    return library(name)


def build_shared(output, sources, *, args=(), exports=()):
    output = Path(output).resolve()
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        staged = Path(temp) / output.name
        command = [os.getenv("SWAT3_CLANG", "clang")]
        if sys.platform == "darwin":
            command += ["-dynamiclib"]
        elif sys.platform == "win32":
            definition = Path(temp) / "exports.def"
            definition.write_text("EXPORTS\n" + "\n".join(sorted(set(exports))) + "\n")
            command += ["-shared", "-Xlinker", f"/DEF:{definition}"]
        else:
            command += ["-shared", "-fPIC"]
        command += ["-Wno-override-module", *map(str, sources), "-o", str(staged), *args]
        subprocess.run(command, check=True)
        staged.replace(output)
