"""Compile selected hot compatibility routines with a conservative x87 gate."""
from collections import defaultdict
import json
import os
from pathlib import Path
import re
import struct
import sys

from eligibility import x87_boundaries

invocation_dir = Path.cwd()
menu = Path(sys.argv[2]).resolve()
target = Path(sys.argv[3]).resolve()
sys.path.append(str(menu))
from native import PORTABLE, build_shared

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
    *(f"declare double @llvm.{op}.f64(double)" for op in ("sqrt", "sin", "cos", "roundeven", "floor", "ceil", "trunc")),
]
root_addresses = set()
local_addresses = set()
signatures = {}
flexible = set()
expand = 0
use_known_depths = False
recover_destructors = False
use_window_switches = False
recover_tail_thunks = False
optimization = "2"
profiles = []
region_profiles = []
closed_roots = set()
region_min_ticks = 750000
for value in sys.argv[4:]:
    if value=="opt:3":
        optimization="3"
    elif value=="known-depths":
        use_known_depths=True
    elif value=="recover-destructors":
        recover_destructors=True
    elif value=="window-switches":
        use_window_switches=True
    elif value=="tail-thunks":
        recover_tail_thunks=True
    elif value.startswith(("regions:", "regions-local:", "regions-closed:")):
        kind, filename = value.split(":", 1)
        region_profiles.append(((invocation_dir/filename).resolve(), kind))
    elif value.startswith("region-min-ticks:"):
        region_min_ticks = int(value.split(":", 1)[1])
    elif value.startswith("profile:"):
        profiles.append((invocation_dir/Path(value.split(":",1)[1])).resolve())
    elif value.startswith("local:"):
        local_addresses.add(int(value.split(":",1)[1],16))
    elif value.startswith("expand:"):
        expand = int(value.split(":",1)[1])
    elif value.startswith("return1:"):
        signatures[int(value.split(":",1)[1],16)] = (0,1)
    elif value.startswith(("abi:","abi-flex:")):
        kind, address, inputs, outputs = value.split(":")
        address=int(address,16)
        signatures[address]=(int(inputs),int(outputs))
        if kind=="abi-flex":
            flexible.add(address)
    else:
        root_addresses.add(int(value,16))
all_addresses = root_addresses | local_addresses | signatures.keys()
records_by_address = {}
jump_targets = {}
if use_window_switches:
    from window_switches import load_tables
    jump_targets = load_tables(scope["image"], scope["base"], scope["lo"], scope["hi"])
tail_jumps = {}
if recover_tail_thunks:
    base = scope["base"]
    pattern = re.compile(rb"\x8b\x49.\x8b\x01\xff\x60.", re.S)
    # These two wrappers are hot in the native scene-update path. Check the
    # whole instruction sequence before treating the indirect branch as a tail.
    for address in (0x431440, 0x431490):
        if not pattern.fullmatch(scope["image"][address-base:address-base+8]):
            raise ValueError(f"{address:#x}: unexpected virtual method thunk")
        tail_jumps[address]=address+5
        all_addresses.add(address)

def inspect(address):
    if address not in records_by_address:
        result = scope["inspect"](address,jump_targets,tail_jumps)
        if len(result) != 5:
            records_by_address[address] = (None, "special CRT entry", {})
        else:
            _, _, reason, ir, records = result
            records_by_address[address] = (ir, reason, records)
    return records_by_address[address]


if recover_destructors:
    # MSVC scalar deleting destructor: call the object destructor, then call
    # operator delete if the low bit of the argument is set.
    pattern = re.compile(
        rb"\x56\x8b\xf1\xe8(.{4})\xf6\x44\x24\x08\x01\x74\x09\x56"
        rb"\xe8(.{4})\x83\xc4\x04\x8b\xc6\x5e\xc2\x04\x00", re.S
    )
    base = scope["base"]
    text_start, text_end = scope["lo"]-base, scope["hi"]-base
    names = scope["names"]
    recovered = set()
    for match in pattern.finditer(scope["image"], text_start, text_end):
        address = base + match.start()
        destructor = address + 8 + struct.unpack("<i", match[1])[0]
        deallocate = address + 21 + struct.unpack("<i", match[2])[0]
        if deallocate!=0x555aa0 or not scope["lo"]<=destructor<scope["hi"]:
            continue
        if destructor not in names and destructor % 16:
            continue
        recovered.add(address)
        names.setdefault(address, f"deleting_destructor_{address:x}")
        if destructor not in names:
            recovered.add(destructor)
            names[destructor] = f"object_destructor_{destructor:x}"
    for address in sorted(recovered - all_addresses):
        ir, reason, instructions = inspect(address)
        if ir and not reason and not x87_boundaries(address, instructions, signatures, jump_targets=jump_targets, tail_jump=tail_jumps.get(address)):
            all_addresses.add(address)
    print("discovered deleting destructors", len(recovered))


for address in flexible:
    ir, reason, code=inspect(address)
    if not ir or reason or any(i.mnemonic=="call" for i in code.values()):
        raise RuntimeError(f"{address:#x}: flexible signature requires a compiled leaf")
    initial,final=signatures[address]
    maximum=initial-1
    for depth in range(initial,9):
        if x87_boundaries(address,code,input_depth=depth,return_depth=depth+final-initial,jump_targets=jump_targets):
            break
        maximum=depth
    if maximum<initial:
        raise RuntimeError(f"{address:#x}: invalid flexible signature")
    signatures[address]=(initial,final,maximum)

runtime = (menu / "run.py").read_text()
# Keep explicit compatibility routes in the host, including forced fallback.
protected = {int(word,16) for line in runtime.splitlines() if re.search(r"\bif a\s*(?:==|in)",line)
             for word in re.findall(r"0x[0-9a-fA-F]+",line.split(":",1)[0])}
for profile,kind in region_profiles:
    with profile.open() as lines:
        for line in lines:
            if not line.startswith("profile region "):
                continue
            fields=line.split()
            address,ticks=int(fields[2],16),int(fields[3])
            if ticks<region_min_ticks or address in signatures or address in protected or address in root_addresses:
                continue
            if kind=="regions-local" and address in all_addresses:
                continue
            ir, reason, code=inspect(address)
            refusal=reason or (x87_boundaries(address,code,signatures,jump_targets=jump_targets,tail_jump=tail_jumps.get(address)) if ir else "no IR")
            if refusal:
                print("region x86",hex(address),refusal)
            elif kind=="regions" and len(code)>=24:
                print("region root",hex(address),ticks)
                root_addresses.add(address)
                all_addresses.add(address)
            elif kind in ("regions-local", "regions-closed"):
                print("region dependency",hex(address),ticks)
                all_addresses.add(address)
                if kind=="regions-closed" and len(code)>=24:
                    closed_roots.add(address)
for profile in profiles:
    with profile.open() as lines:
        for line in lines:
            if not line.startswith("profile native_dispatch "):
                continue
            _, _, address_word, _, ticks = line.split()
            address = int(address_word,16)
            if int(ticks)<500000 or not scope["lo"]<=address<scope["hi"]:
                continue
            if address in all_addresses or address in protected:
                continue
            ir, reason, code = inspect(address)
            refusal = reason or (x87_boundaries(address,code,signatures,jump_targets=jump_targets,tail_jump=tail_jumps.get(address)) if ir else "no IR")
            if refusal:
                print("host",hex(address),refusal)
            else:
                print("profile dependency",hex(address),ticks)
                all_addresses.add(address)
if expand:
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
                if ir and not reason and not x87_boundaries(target_address,code,signatures,jump_targets=jump_targets,tail_jump=tail_jumps.get(target_address)):
                    frontier.add(target_address)
        if not frontier:
            break
        all_addresses.update(frontier)
        level = frontier

if closed_roots:
    callers = defaultdict(set)
    external = set(tail_jumps)
    for address in all_addresses:
        _, _, records = inspect(address)
        for instruction in records.values():
            if instruction.mnemonic != "call":
                continue
            operand = instruction.operands[0]
            if operand.type != 2 or operand.imm not in all_addresses:
                external.add(address)
            else:
                callers[operand.imm].add(address)

    # Propagate external calls through compiled callers, including recursive groups.
    pending = list(external)
    while pending:
        for caller in callers.pop(pending.pop(), ()):
            if caller not in external:
                external.add(caller)
                pending.append(caller)
    for address in sorted(closed_roots - external):
        print("region closed root", hex(address))
        root_addresses.add(address)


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
    if address in signatures and any(
        instruction.mnemonic=="call"
        and (instruction.operands[0].type!=2 or instruction.operands[0].imm not in all_addresses)
        for instruction in records.values()
    ):
        raise RuntimeError(f"{address:#x}: x87 return helper calls outside the native library")
    inputs,outputs=signatures.get(address,(0,0))[:2]
    known_depths={} if use_known_depths else None
    boundary = x87_boundaries(address, records, signatures, return_depth=outputs,
                              input_depth=inputs, known_depths=known_depths, jump_targets=jump_targets, tail_jump=tail_jumps.get(address))
    if boundary:
        raise RuntimeError(f"{address:#x}: {boundary}")
    if use_known_depths and address not in flexible:
        ir=scope["lift"](address,records,known_depths,jump_targets,tail_jumps.get(address))
    modules.append(re.sub(r"call i32 @f([0-9a-f]+)\(", dispatch_external, ir))
    if address in root_addresses or address in tail_jumps:
        manifest[hex(address)] = {
            "requires_x87": any(i.mnemonic.startswith("f") or i.mnemonic=="call"
                                for i in records.values())
        }
        if address not in root_addresses:
            manifest[hex(address)]["unicorn_hook"] = False
    print("compiled", hex(address))
ir_path = target.with_suffix(".ll")
index_path = target.with_suffix(".index.c")
ir_path.write_text("\n".join(modules))
index = ["#include <stdint.h>", "#include <stddef.h>",
         "typedef uint32_t U;", "typedef U (*Routine)(void *,U *);"]
for address in sorted(all_addresses):
    index.append(f"extern U f{address:x}(void *,U *);")
index.append("static const struct { U address, depth, maximum; Routine fn; } entries[]={")
for address in sorted(all_addresses):
    signature = signatures.get(address,(0,0))
    depth=signature[0]
    maximum=signature[2] if len(signature)==3 else depth
    index.append(f"    {{0x{address:x},{depth},{maximum},f{address:x}}},")
index.append("""};
Routine find_candidate(U address,U depth) {
    size_t lo=0, hi=sizeof(entries)/sizeof(*entries);
    while (lo<hi) {
        size_t mid=lo+(hi-lo)/2;
        if (entries[mid].address<address) lo=mid+1;
        else hi=mid;
    }
    if (lo==sizeof(entries)/sizeof(*entries) || entries[lo].address!=address || (depth<entries[lo].depth || depth>entries[lo].maximum))
        return NULL;
    return entries[lo].fn;
}
""")
if tail_jumps:
    index.append("Routine find_host_candidate(U address) {\n    switch (address) {")
    for address in sorted(tail_jumps.keys() - root_addresses):
        index.append(f"    case 0x{address:x}: return f{address:x};")
    index.append("    default: return NULL;\n    }\n}")
index_path.write_text("\n".join(index))
try:
    exports = [
        "bind_start", "bind_candidate_raster", "candidate_raster_abi",
        "bind_candidate_win32", "bind_candidate_crt", "enable_dispatch_profile",
        "dispatch_profile", *(f"f{address:x}" for address in root_addresses),
    ]
    if tail_jumps:
        exports.extend(["find_host_candidate", *(f"f{address:x}" for address in tail_jumps.keys() - root_addresses)])
    args = [f"-O{optimization}"]
    if not PORTABLE:
        args += ["-arch", "arm64"]
    if sys.platform != "win32":
        args += ["-lm"]
    build_shared(target, [ir_path, index_path, menu / "runtime.c",
                          Path(__file__).with_name("bridge_raster.c")],
                 args=args, exports=exports)
    target.with_suffix(".json").write_text(json.dumps(manifest,indent=2)+"\n")
    print("direct dependencies", len(all_addresses)-len(root_addresses)-len(signatures))
finally:
    ir_path.unlink()
    index_path.unlink()
