"""Compile selected hot compatibility routines with a conservative x87 gate."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from eligibility import x87_boundaries

menu = Path(sys.argv[2]).resolve()
target = Path(sys.argv[3]).resolve()
os.chdir(menu)
loader = menu / "extra.py"
text = loader.read_text().split("\nimport re,subprocess", 1)[0].replace(
    "return len(code),json.dumps(edges),','.join(sorted(blockers)),ir",
    "return len(code),json.dumps(edges),','.join(sorted(blockers)),ir,code"
)
scope = {}
exec(compile(text, str(loader), "exec"), scope)
modules = [
    "declare i32 @crt(ptr,ptr,i32)",
    "declare i32 @strings32(ptr,ptr,i32,i32,i32)",
    "declare i32 @dispatch(i32,ptr,ptr)",
    *(f"declare double @llvm.{op}.f64(double)" for op in ("sqrt", "sin", "cos")),
]
root_addresses = set()
signatures = {}
expand = 0
for value in sys.argv[4:]:
    if value.startswith("expand:"):
        expand = int(value.split(":",1)[1])
    elif value.startswith("return1:"):
        signatures[int(value.split(":",1)[1],16)] = (0,1)
    elif value.startswith("abi:"):
        _, address, inputs, outputs = value.split(":")
        signatures[int(address,16)] = (int(inputs),int(outputs))
    else:
        root_addresses.add(int(value,16))
all_addresses = root_addresses | signatures.keys()
records_by_address = {}

def inspect(address):
    if address not in records_by_address:
        result = scope["inspect"](address)
        if len(result) != 5:
            records_by_address[address] = (None, "special CRT entry", {})
        else:
            _, _, reason, ir, records = result
            records_by_address[address] = (ir, reason, records)
    return records_by_address[address]

if expand:
    runtime = (menu / "run.py").read_text()
    # Keep explicit compatibility routes in the host, including forced fallback.
    protected = {int(word,16) for line in runtime.splitlines() if re.search(r"\bif a\s*(?:==|in)",line)
                 for word in re.findall(r"0x[0-9a-fA-F]+",line.split(":",1)[0])}
    level = set(all_addresses)
    for _ in range(expand):
        frontier = set()
        for address in sorted(level):
            _, _, records = inspect(address)
            for i in records.values():
                if i.mnemonic != "call" or i.operands[0].type != 2:
                    continue
                target_address = i.operands[0].imm
                if target_address in all_addresses or target_address in protected:
                    continue
                ir, reason, code = inspect(target_address)
                if ir and not reason and not x87_boundaries(target_address,code,signatures):
                    frontier.add(target_address)
        if not frontier:
            break
        all_addresses.update(frontier)
        level = frontier

def dispatch_external(match):
    address = int(match[1],16)
    if address in all_addresses:
        return match[0]
    return f"call i32 @dispatch(i32 {address}, "

manifest = {}
for address in sorted(all_addresses):
    ir, reason, records = inspect(address)
    if reason or not ir:
        raise RuntimeError(f"{address:#x}: {reason}")
    if address in signatures and any(i.mnemonic=="call" for i in records.values()):
        raise RuntimeError(f"{address:#x}: the declared x87 return helper is not a leaf")
    inputs,outputs=signatures.get(address,(0,0))
    boundary = x87_boundaries(address,records,signatures,return_depth=outputs,input_depth=inputs)
    if boundary:
        raise RuntimeError(f"{address:#x}: {boundary}")
    modules.append(re.sub(r"call i32 @f([0-9a-f]+)\(", dispatch_external, ir))
    if address in root_addresses:
        manifest[hex(address)] = {
            "requires_x87": any(i.mnemonic.startswith("f") or i.mnemonic=="call"
                                for i in records.values())
        }
    print("compiled", hex(address))
ir_path = target.with_suffix(".ll")
index_path = target.with_suffix(".index.c")
ir_path.write_text("\n".join(modules))
index = ["#include <stdint.h>", "#include <stddef.h>",
         "typedef uint32_t U;", "typedef U (*Routine)(void *,U *);"]
for address in sorted(all_addresses):
    index.append(f"extern U f{address:x}(void *,U *);")
index.append("static const struct { U address, depth; Routine fn; } entries[]={")
for address in sorted(all_addresses):
    depth,_ = signatures.get(address,(0,0))
    index.append(f"    {{0x{address:x},{depth},f{address:x}}},")
index.append("""};
Routine find_candidate(U address,U depth) {
    size_t lo=0, hi=sizeof(entries)/sizeof(*entries);
    while (lo<hi) {
        size_t mid=lo+(hi-lo)/2;
        if (entries[mid].address<address) lo=mid+1;
        else hi=mid;
    }
    if (lo==sizeof(entries)/sizeof(*entries) || entries[lo].address!=address || entries[lo].depth!=depth)
        return NULL;
    return entries[lo].fn;
}
""")
index_path.write_text("\n".join(index))
try:
    subprocess.run(["clang","-arch","arm64","-O2","-Wno-override-module","-dynamiclib",
                    str(ir_path),str(index_path),str(menu/"runtime.c"),
                    str(Path(__file__).with_name("bridge_raster.c")),"-o",str(target)],check=True)
    target.with_suffix(".json").write_text(json.dumps(manifest,indent=2)+"\n")
    print("direct dependencies", len(all_addresses)-len(root_addresses)-len(signatures))
finally:
    ir_path.unlink()
    index_path.unlink()
