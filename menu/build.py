import sqlite3,re
from native import PORTABLE, build_shared, runtime_library
from pathlib import Path
db=sqlite3.connect('file:../recompiler/recompiler.db?mode=ro',uri=True)
out=['declare i32 @crt(ptr,ptr,i32)','declare i32 @strings32(ptr,ptr,i32,i32,i32)','declare i32 @dispatch(i32,ptr,ptr)']
for va,ir in db.execute('select va,ir from functions where ir is not null'):
    ir=re.sub(r'call i32 @f([0-9a-f]+)\(',lambda g:f'call i32 @dispatch(i32 {int(g[1],16)}, ',ir)
    out.append(ir)
Path('start.ll').write_text('\n'.join(out))
args = ["-O0"] if PORTABLE else ["-arch", "arm64", "-O0"]
exports = ["bind_start", "bind_native_lookup",
           *re.findall(r"define i32 @(f[0-9a-f]+)\(", "\n".join(out))]
build_shared(runtime_library("start"), ["start.ll", "runtime.c", "bridge.c"],
             args=args, exports=exports)
