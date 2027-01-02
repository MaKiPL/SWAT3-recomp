"""Conservative x87 stack checks for optional mixed-mode calls."""
from capstone import CS_GRP_JUMP

PUSH = frozenset(("fld", "fild", "fld1", "fldz", "fsincos"))
POP = frozenset(("fstp", "fistp", "fcomp", "faddp", "fsubp", "fsubrp", "fmulp", "fdivp", "fdivrp"))
STATUS_ONLY = frozenset(("fnstsw", "fldcw", "fnstcw"))


def x87_boundaries(entry, code, signatures=None, return_depth=0, input_depth=0, known_depths=None, jump_targets=None, tail_jump=None):
    """Require an empty FPU stack at entry, external calls and returns."""
    signatures = signatures or {}
    jump_targets = jump_targets or {}
    pending = [(entry, input_depth)]
    visited = set()
    while pending:
        address, depth = pending.pop()
        if (address, depth) in visited:
            continue
        visited.add((address, depth))
        if known_depths is not None:
            if address not in known_depths:
                known_depths[address]=depth
            elif known_depths[address]!=depth:
                known_depths[address]=None
        instruction = code[address]
        opcode = instruction.mnemonic
        if opcode == "ret":
            if depth!=return_depth:
                return f"ret at {address:#x} with x87 depth {depth}"
            continue
        if opcode == "call":
            operand=instruction.operands[0]
            signature=signatures.get(operand.imm,(0,0)) if operand.type==2 else (0,0)
            expected,output=signature[:2]
            maximum=signature[2] if len(signature)==3 else expected
            if not expected<=depth<=maximum:
                return f"call at {address:#x} with x87 depth {depth}, expected {expected}–{maximum}"
            depth+=output-expected
        if opcode.startswith("f") and opcode not in STATUS_ONLY:
            required = 0 if opcode in PUSH and opcode != "fsincos" else 1
            if opcode in ("fcompp", "fcom", "fcomp") and not instruction.operands:
                required = 2
            for operand in instruction.operands:
                if operand.type == 1:
                    reg = instruction.reg_name(operand.reg)
                    if reg.startswith("st("):
                        required = max(required, int(reg[3])+1)
            if depth < required:
                return f"x87 stack input at {address:#x}"
            depth += int(opcode in PUSH) - int(opcode in POP) - 2*int(opcode == "fcompp")
            if depth < 0 or depth > 8:
                return f"x87 stack range at {address:#x}"
        if address==tail_jump:
            if depth or return_depth:
                return f"unresolved x87 ABI at tail jump {address:#x}"
            continue
        if instruction.group(CS_GRP_JUMP):
            destinations = jump_targets.get(address, (instruction.operands[0].imm,))
            pending.extend((target, depth) for target in destinations)
        if opcode != "jmp":
            pending.append((address+instruction.size, depth))
    return None
