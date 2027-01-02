"""Build an isolated native library and coverage report from a Mission N trace."""
import argparse
from collections import Counter, defaultdict, deque
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
import tempfile

import capstone as cs
from capstone import x86_const as x86
import pefile

HERE = Path(__file__).resolve().parent
UNSUPPORTED = re.compile(r"call i32 @f([0-9a-f]+)\(")
SUPPORTED_IMAGE = "038bb1ee8f3554e76ae61452ecec122fb86742bf2a75f9121010f96c693b7737"
# Verified cdecl byte-copy entry points in SUPPORTED_IMAGE.
CRT_COPY_ENTRIES = {0x62b510, 0x62e0c0}
sys.path.insert(0, str(HERE.parent / "perf-register-batch" / "llvm-fp"))
from lift import lift, Skip
sys.path.append(str(HERE.parent / "menu"))
from native import build_shared


ARITHMETIC_FLAGS = ("CF", "PF", "AF", "ZF", "SF", "OF")
FLAG_ACCESS = tuple(
    (sum(getattr(x86, f"X86_EFLAGS_{kind}_{flag}", 0) for kind in ("TEST", "PRIOR")),
     sum(getattr(x86, f"X86_EFLAGS_{kind}_{flag}", 0) for kind in ("MODIFY", "SET", "RESET", "UNDEFINED")))
    for flag in ARITHMETIC_FLAGS
)


def reads_entry_flags(start, code, switches):
    """Find arithmetic flag reads before a local definition or a call."""
    pending = [(start, 0)]
    seen = set()
    while pending:
        pc, defined = pending.pop()
        if (pc, defined) in seen or pc not in code:
            continue
        seen.add((pc, defined))
        instruction = code[pc]
        if not instruction.group(x86.X86_GRP_FPU):
            for index, (reads, writes) in enumerate(FLAG_ACCESS):
                bit = 1 << index
                if instruction.eflags & reads and not defined & bit:
                    return True
                if instruction.eflags & writes:
                    defined |= bit
        if instruction.group(cs.CS_GRP_CALL) or instruction.group(cs.CS_GRP_RET):
            continue
        if instruction.group(cs.CS_GRP_JUMP):
            operand = instruction.operands[0]
            targets = (operand.imm,) if operand.type == x86.X86_OP_IMM else switches.get(pc, ())
            pending.extend((target, defined) for target in targets)
            if instruction.mnemonic == "jmp":
                continue
        pending.append((pc + instruction.size, defined))
    return False


def read_trace(path):
    executed = set()
    edges = {kind: defaultdict(set) for kind in ("call", "jump", "entry")}
    unresolved = None
    with path.open() as stream:
        if stream.readline().strip() != "SWAT3-EIP-TRACE 1":
            raise ValueError("Invalid execution trace header")
        for line in stream:
            kind, *fields = line.split()
            if kind == "eip":
                executed.add(int(fields[0], 16))
            elif kind == "unresolved":
                unresolved = int(fields[0])
            else:
                source, target = (int(field, 16) for field in fields)
                edges[kind][source].add(target)
    if not executed:
        raise ValueError("Execution trace is empty")
    return executed, edges, unresolved


def read_recipe(path):
    recipe = json.loads(path.read_text())
    if recipe["version"] != 1 or recipe["exe_sha256"] != SUPPORTED_IMAGE:
        raise ValueError("Unsupported LLVM build recipe")
    edges = {kind: {int(source, 16): {int(target, 16) for target in targets}
                    for source, targets in recipe[kind].items()}
             for kind in ("call", "jump", "entry")}
    return {int(root, 16) for root in recipe["roots"]}, edges


def write_recipe(path, roots, edges, entries):
    recipe = {"version": 1, "exe_sha256": SUPPORTED_IMAGE,
              "roots": [hex(root) for root in sorted(roots)]}
    hooks = dict(edges["entry"])
    hooks[0] = hooks.get(0, set()) | set(entries)
    recipe.update({kind: {hex(source): [hex(target) for target in sorted(targets)]
                          for source, targets in sorted(sites.items())}
                   for kind, sites in {**edges, "entry": hooks}.items()})
    path.write_text(json.dumps(recipe, separators=(",", ":"), indent=1) + "\n")


class Graph:
    def __init__(self, path, executed, edges, roots=None):
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != SUPPORTED_IMAGE:
            raise ValueError("Unsupported SWAT 3 executable")
        pe = pefile.PE(data=raw)
        self.image = pe.get_memory_mapped_image()
        self.base = pe.OPTIONAL_HEADER.ImageBase
        self.readonly = []
        for section in pe.sections:
            start = self.base + section.VirtualAddress
            stop = start + section.Misc_VirtualSize
            if section.Name.rstrip(b'\0') == b'.text':
                self.lo, self.hi = start, stop
            if section.Characteristics & 0x40000000 and not section.Characteristics & 0x80000000:
                self.readonly.append((start, stop))
        self.decoder = cs.Cs(cs.CS_ARCH_X86, cs.CS_MODE_32)
        self.decoder.detail = True
        self.decoded = {}
        self.executed = {pc for pc in executed if self.in_text(pc)}
        self.edges = edges
        self.entries = {int(address, 16) for address, _ in json.loads(
            (HERE / "functions.json").read_text())}
        if roots is not None:
            if not roots or not all(self.in_text(root) for root in roots):
                raise ValueError("Invalid LLVM build recipe roots")
            self.roots = set(roots)
            self.entries.update(self.roots)
            return
        self.roots = self.entries & self.executed
        self.roots.update(target for targets in edges["call"].values()
                          for target in targets if self.in_text(target))
        self.roots.update(target for target in edges["entry"].get(0, ()) if self.in_text(target))
        for pc in self.executed:
            instruction = self.decode(pc)
            if instruction and instruction.mnemonic == "call":
                operand = instruction.operands[0]
                if operand.type == x86.X86_OP_IMM and self.in_text(operand.imm):
                    self.roots.add(operand.imm)
        self.entries.update(self.roots)

    def in_text(self, pc):
        return self.lo <= pc < self.hi

    def decode(self, pc):
        if pc not in self.decoded:
            offset = pc - self.base
            self.decoded[pc] = next(self.decoder.disasm(self.image[offset:offset+15], pc, 1), None)
        return self.decoded[pc]

    def read_table(self, base, size):
        if not any(lo <= base and base + size <= hi for lo, hi in self.readonly):
            return None
        return self.image[base-self.base:base-self.base+size]

    def switch(self, instruction, by_end):
        """Recognize bounded MSVC indexed jumps and byte-remapped indexed jumps."""
        operand = instruction.operands[0]
        if operand.type != x86.X86_OP_MEM:
            return set()
        mem = operand.mem
        if mem.base or mem.segment or not mem.index or mem.scale != 4:
            return set()
        index = mem.index
        branch = by_end.get(instruction.address)
        remap = None
        if branch and branch.mnemonic in ('mov','movzx'):
            dest, source = branch.operands
            zero = by_end.get(branch.address)
            low_index=instruction.reg_name(index)
            zeroed_low=(dest.size==1 and low_index in ('eax','ebx','ecx','edx') and
                        instruction.reg_name(dest.reg)==low_index[1]+'l' and zero and
                        zero.mnemonic=='xor' and
                        all(op.type==x86.X86_OP_REG and op.reg==index for op in zero.operands))
            zero_extended=branch.mnemonic=='movzx' and dest.size==4 and dest.reg==index
            if not (dest.type==x86.X86_OP_REG and source.type==x86.X86_OP_MEM and source.size==1 and
                    (zeroed_low or zero_extended) and bool(source.mem.base)!=bool(source.mem.index) and
                    not source.mem.segment and source.mem.scale==1):
                return set()
            remap, index = source.mem.disp, source.mem.index or source.mem.base
            branch = by_end.get(zero.address if zeroed_low else branch.address)
        comparison = by_end.get(branch.address) if branch and branch.mnemonic == 'ja' else None
        if not comparison or comparison.mnemonic != 'cmp':
            return set()
        left, right = comparison.operands
        if not (left.type == x86.X86_OP_REG and left.reg == index and left.size == 4
                and right.type == x86.X86_OP_IMM and 0 <= right.imm < 4096):
            return set()
        count = right.imm + 1
        if remap is not None:
            selectors = self.read_table(remap, count)
            if not selectors:
                return set()
            slots = set(selectors)
            count = max(slots) + 1
        else:
            slots = range(count)
        data = self.read_table(mem.disp, count * 4)
        if data is None:
            return set()
        targets = {struct.unpack_from('<I', data, slot * 4)[0] for slot in slots}
        return targets if all(self.in_text(target) for target in targets) else set()

    def walk(self, start):
        code, by_end, switches = {}, {}, {}
        calls, pending, failures, deferred = set(), [start], set(), set()
        tails = set()
        while pending:
            pc = pending.pop()
            while pc not in code:
                if not self.in_text(pc) or (pc != start and pc in self.entries):
                    failures.add("function-boundary")
                    if self.in_text(pc):
                        calls.add(pc)
                    break
                if len(code) >= 10000:
                    return code, calls, switches, tails, failures | {"instruction-limit"}
                instruction = self.decode(pc)
                if instruction is None:
                    failures.add("decode")
                    break
                code[pc] = instruction
                nxt = pc + instruction.size
                by_end[nxt] = instruction
                op = instruction.mnemonic
                if op in ("ret", "retf", "ud2", "int", "int3", "hlt"):
                    if op != "ret":
                        failures.add("opcode:" + op)
                    break
                if instruction.group(cs.CS_GRP_CALL):
                    operand = instruction.operands[0]
                    calls.update((operand.imm,) if operand.type == x86.X86_OP_IMM
                                 else self.edges["call"].get(pc, ()))
                if instruction.group(cs.CS_GRP_JUMP):
                    operand = instruction.operands[0]
                    if operand.type == x86.X86_OP_IMM:
                        target = operand.imm
                        if op == 'jmp' and target != start and target in self.entries:
                            tails.add(pc)
                            calls.add(target)
                        else:
                            pending.append(target)
                    elif op == "jmp":
                        deferred.add(pc)
                    else:
                        failures.add("indirect-branch:" + op)
                    if op == "jmp":
                        break
                pc = nxt
            if not pending and deferred:
                for pc in sorted(deferred):
                    targets = self.switch(code[pc], by_end) | self.edges["jump"].get(pc, set())
                    if not targets:
                        instruction=code[pc]
                        operand=instruction.operands[0]
                        if operand.type==x86.X86_OP_MEM and operand.mem.scale==4:
                            switches[pc]=()
                        elif (operand.type==x86.X86_OP_MEM and operand.mem.base and
                              not operand.mem.index and
                              not any(x86.X86_REG_ESP in item.regs_access()[1]
                                      for item in code.values()
                                      if not item.group(cs.CS_GRP_RET))):
                            tails.add(pc)
                        else:
                            failures.add("indirect-jump-unresolved")
                    elif all(target != start and target in self.entries for target in targets):
                        tails.add(pc)
                        calls.update(targets)
                    elif any(not self.in_text(target) or (target != start and target in self.entries)
                             for target in targets):
                        local={target for target in targets if target==start or
                               (self.in_text(target) and target not in self.entries)}
                        calls.update(target for target in targets-local if self.in_text(target))
                        switches[pc]=tuple(sorted(local))
                        pending.extend(switches[pc])
                    else:
                        switches[pc] = tuple(sorted(targets))
                        pending.extend(switches[pc])
                deferred.clear()
        if not tails and not switches and not any(instruction.mnemonic == 'ret' for instruction in code.values()):
            failures.add("no-return")
        return code, calls, switches, tails, failures


def emit_library(output, ir, entries, graph):
    declarations = [f"extern uint32_t f{address:x}(void *, CPUState *);" for address in entries]
    slots = [f"    [0x{address-graph.lo:x}] = f{address:x}," for address in entries]
    index = "\n".join(['#include "cpu_state.h"', *declarations,
                      f"const uint32_t swat_text_base = {graph.lo};",
                      f"const uint32_t swat_text_size = {graph.hi-graph.lo};",
                      f"GuestFunction const swat_guest_functions[{graph.hi-graph.lo}] = {{",
                      *slots, "};", ""])
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        directory = Path(temp)
        module = directory / "trace.ll"
        table = directory / "index.c"
        library = directory / output.name
        module.write_text(ir)
        table.write_text(index)
        build_shared(library, [module, table, HERE / "flat_dispatch.c", HERE / "runtime.c"],
                     args=["-O2", "-I", str(HERE), *([] if sys.platform == "win32" else ["-lm"])],
                     exports=["bind_guest_fallback", "lookup_guest_function",
                              *(f"f{address:x}" for address in entries)])
        library.replace(output)


def closed_functions(functions, callees, open_indirect):
    callers = defaultdict(set)
    unavailable = set(open_indirect)
    for address in functions:
        for target in callees[address]:
            if target not in functions:
                unavailable.add(address)
            else:
                callers[target].add(address)
    pending = list(unavailable)
    while pending:
        for caller in callers.pop(pending.pop(), ()):
            if caller not in unavailable:
                unavailable.add(caller)
                pending.append(caller)
    return functions.keys() - unavailable


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path)
    parser.add_argument("trace", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--entry", type=lambda value: int(value,0), action="append", default=[])
    parser.add_argument("--recipe", action="store_true", help="read a build recipe in place of a trace")
    parser.add_argument("--write-recipe", type=Path, help="save just the graph hints needed to rebuild")
    args = parser.parse_args()
    if args.recipe:
        roots, edges = read_recipe(args.trace)
        executed, unresolved = set(), None
    else:
        executed, edges, unresolved = read_trace(args.trace)
        roots = None
    graph = Graph(args.exe, executed, edges, roots)
    if not all(graph.in_text(address) for address in args.entry):
        parser.error("--entry must point inside guest text")
    graph.roots.update(args.entry)
    graph.entries.update(args.entry)
    if args.write_recipe:
        write_recipe(args.write_recipe, graph.roots, edges, args.entry)
    functions, rejected, covered = {}, {}, set()
    pending = deque(sorted(graph.roots))
    seen = set()
    rejection_sites = {}
    rejected_mnemonics = Counter()
    requires_eflags = set()
    switch_sites = set()
    partial_switch_sites = set()
    tail_sites = set()
    callees, open_indirect = {}, set()
    while pending:
        start = pending.popleft()
        if start in seen:
            continue
        seen.add(start)
        _, calls, _, _, _ = graph.walk(start)
        discovered = {target for target in calls if graph.in_text(target)}
        graph.entries.update(discovered)
        pending.extend(sorted(discovered - seen))

    # Finalize the entry set before lowering control flow. A newly discovered
    # callee must be treated as an entry by callers already visited above.
    for start in sorted(seen):
        if start in CRT_COPY_ENTRIES:
            functions[start]=(f'define i32 @f{start:x}(ptr %m, ptr %r) {{\n'
                              '  %next = call i32 @guest_memmove(ptr %m, ptr %r)\n'
                              '  %ok = icmp ne i32 %next, 0\n'
                              '  br i1 %ok, label %done, label %fallback\n'
                              'done:\n  ret i32 %next\n'
                              'fallback:\n  %slot = getelementptr i32, ptr %r, i32 4\n'
                              '  %sp = load i32, ptr %slot, align 1\n'
                              f'  %ret = call i32 @dispatch_continuation(i32 {start}, ptr %m, ptr %r, i32 %sp)\n'
                              '  ret i32 %ret\n}')
            callees[start]=set()
            continue
        code, calls, switches, tails, failures = graph.walk(start)
        if not failures:
            try:
                functions[start] = lift(start, code, jump_targets=switches, shared_state=True,
                                        dispatch_jumps=tails, full_flags=True)
            except Skip as error:
                failures.add(str(error))
                if error.address in code:
                    mnemonic = code[error.address].mnemonic
                    rejection_sites[hex(start)] = {"eip": hex(error.address), "mnemonic": mnemonic}
                    rejected_mnemonics[mnemonic] += 1
            else:
                covered.update(code.keys() & graph.executed)
                switch_sites.update(switches)
                partial_switch_sites.update(pc for pc, targets in switches.items() if not targets)
                tail_sites.update(tails)
                callees[start] = calls | {
                    target for pc in tails for target in edges["jump"].get(pc, ())
                }
                if any(instruction.group(cs.CS_GRP_CALL)
                       and instruction.operands[0].type != x86.X86_OP_IMM
                       and not edges["call"].get(pc)
                       for pc, instruction in code.items()):
                    open_indirect.add(start)
        if failures:
            rejected[hex(start)] = sorted(failures)
            if reads_entry_flags(start, code, switches):
                requires_eflags.add(start)

    reasons = Counter(reason for failures in rejected.values() for reason in failures)
    closed = closed_functions(functions, callees, open_indirect)
    # Keep private call sequences that pass flags together on the guest CPU.
    # CPUState carries the ordinary guest call ABI, whose flags are volatile.
    dispatchable = functions
    entry_hooks=sorted((set(args.entry)|edges['entry'].get(0,set())) & functions.keys())
    opcode_histogram = {reason: count for reason, count in reasons.most_common()
                        if reason.startswith(("opcode:", "fp", "flags:", "width:", "segment"))}
    report = {
        "unresolved_indirect_executions": unresolved, "executed_eips": len(executed), "executed_text_eips": len(graph.executed),
        "covered_text_eips": len(covered), "indirect_call_edges": sum(map(len, edges["call"].values())),
        "indirect_jump_edges": sum(map(len, edges["jump"].values())), "lifted_switch_sites": len(switch_sites),
        "partial_switch_sites": len(partial_switch_sites),
        "lifted_tail_sites": len(tail_sites), "trace_roots": len(graph.roots), "reachable_functions": len(seen), "lifted_functions": len(functions),
        "unlifted_functions": len(rejected), "closed_in_discovered_graph": len(closed),
        "blocker_histogram": dict(reasons.most_common()), "opcode_histogram": opcode_histogram,
        "unsupported_mnemonics": dict(rejected_mnemonics.most_common()),
        "lifted_entries": [hex(address) for address in sorted(dispatchable)],
        "closed_entries": [hex(address) for address in sorted(closed)],
        "entry_hooks": [hex(address) for address in entry_hooks],
        "eflags_abi": True,
        "flags_live_in_rejections": [hex(address) for address in sorted(requires_eflags)],
        "rejection_sites": rejection_sites, "rejected": rejected,
    }
    if args.recipe:
        for field in ("unresolved_indirect_executions", "executed_eips", "executed_text_eips",
                      "covered_text_eips"):
            del report[field]
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.with_suffix(".json").write_text(json.dumps(report, indent=2) + "\n")
    for key, value in report.items():
        if isinstance(value, int):
            print(f"{key}: {value}")
    for reason, count in reasons.most_common(15):
        print(f"{count:5}  {reason}")
    if rejected_mnemonics:
        print("First unsupported instruction per failed lift:")
        for mnemonic, count in rejected_mnemonics.most_common(15):
            print(f"{count:5}  {mnemonic}")
    if not dispatchable:
        raise RuntimeError("No functions satisfy the guest call ABI")
    declarations = ["declare i32 @dispatch(i32, ptr, ptr)",
                    "declare i32 @dispatch_continuation(i32, ptr, ptr, i32)",
                    "declare i32 @guest_memmove(ptr, ptr)",
                    "declare i8 @llvm.ctpop.i8(i8)",
                    "declare double @atan2(double, double)",
                    "declare double @log2(double)",
                    "declare double @tan(double)",
                    "declare double @guest_fp_scale(double, double)",
                    "declare double @guest_fp_remainder(double, double, ptr)",
                    "declare double @load_guest_f80(ptr)",
                    "declare i32 @strings32_flags(ptr, ptr, i32, i32, i32)",
                    "declare i32 @strings32(ptr, ptr, i32, i32, i32)"]
    declarations.extend(f"declare double @llvm.{op}.f64(double)" for op in
                        ("sqrt", "sin", "cos", "roundeven", "floor", "ceil", "trunc"))

    def route(match):
        target = int(match[1], 16)
        return match[0] if target in dispatchable else f"call i32 @dispatch(i32 {target}, "

    ir = "\n".join(declarations + [UNSUPPORTED.sub(route, body) for body in dispatchable.values()])
    emit_library(output, ir, sorted(dispatchable), graph)


if __name__ == "__main__":
    main()
