"""Rebuild the optimized experimental library from the reference IR database."""
import os
from pathlib import Path
import re
import sqlite3
import subprocess
from tempfile import TemporaryDirectory

here = Path(__file__).resolve().parent
repo = here.parent
db = Path(os.environ.get("SWAT3_RECOMPILER_DB", repo / "recompiler" / "recompiler.db"))
menu = Path(os.environ.get("SWAT3_BASELINE_DIR", repo / "menu"))

with TemporaryDirectory(dir=here) as work:
    ir_file = Path(work) / "start.ll"
    library = Path(work) / "start-O2.dylib"
    with sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True) as conn, ir_file.open("w") as out:
        out.write("declare i32 @crt(ptr,ptr,i32)\n"
                  "declare i32 @strings32(ptr,ptr,i32,i32,i32)\n"
                  "declare i32 @dispatch(i32,ptr,ptr)\n")
        for (ir,) in conn.execute("select ir from functions where ir is not null"):
            out.write(re.sub(r"call i32 @f([0-9a-f]+)\(",
                             lambda call: f"call i32 @dispatch(i32 {int(call[1], 16)}, ", ir))
            out.write("\n")
    subprocess.run(["clang", "-Wno-override-module", "-arch", "arm64", "-O2",
                    "-dynamiclib", str(ir_file), str(menu / "runtime.c"),
                    str(menu / "bridge.c"), "-o", str(library)], check=True)
    library.replace(here / library.name)
